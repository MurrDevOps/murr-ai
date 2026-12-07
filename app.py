"""Веб-приложение для общения с дообученной моделью.

По умолчанию использует быстрый движок llama.cpp + GGUF (если собран outputs/model-Q4_K_M.gguf),
либо откатывается на Python/transformers (--transformers / --no-adapter / --merged).

Запуск:
    .venv\\Scripts\\python.exe app.py
    .venv\\Scripts\\python.exe app.py --no-adapter
    .venv\\Scripts\\python.exe app.py --port 8080 --no-browser
"""
import argparse
import atexit
import http.client
import json
import os
import socket
import subprocess
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import torch
from transformers import AutoTokenizer, TextIteratorStreamer

import chat as chat_utils
import config
import murr_admin
from mesh_tunnel import CloudflareTunnel, DiscoveryResponder, WsWorkerHub, get_host_direct_urls, publish_tunnel_beacon, MURR_BEACON_TOPIC

ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"
LLAMA_SERVER = ROOT / "tools" / "llama" / "llama-server.exe"
CLOUDFLARED = ROOT / "tools" / "cloudflared.exe"
DEFAULT_GGUF = config.OUTPUT_DIR / "model-Q4_K_M.gguf"

STATE = {
    "backend": "transformers",
    "model": None,
    "tokenizer": None,
    "mode": "lora",
    "llama_proc": None,
    "llama_port": None,
    "tunnel_hub": None,
    "cf_tunnel": None,
    "active_gguf": DEFAULT_GGUF.name,
    "rpc_workers": [],
    "reload_timer": None,
    "vault_only": False,
    "pool_strategy": "Локальный GPU + MoE гибрид (внешние GPU ускоряют слои, ОЗУ пула — резерв >24 ГБ)",
    "lock": threading.Lock(),
}

ADMIN_SEED = murr_admin.load_local_admin_seed([ROOT])
POLICY_FILE = ROOT / "mesh_policy.json"


def get_host_ram_gb() -> float:
    if os.name == "nt":
        import ctypes

        class _MEM(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        m = _MEM()
        m.dwLength = ctypes.sizeof(_MEM)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return round(m.ullTotalPhys / (1024 ** 3), 1)
    return 32.0


def load_or_build_policy() -> dict:
    pol = {
        "active_model": STATE.get("active_gguf") or DEFAULT_GGUF.name,
        "vault_ts_addr": murr_admin.VAULT_DEFAULT_TS_ADDR,
        "owner_pubkey": murr_admin.OWNER_PUBKEY_HEX,
        "allow_floating_host": True,
        "updated_at": int(time.time()),
    }
    if POLICY_FILE.exists():
        try:
            saved = json.loads(POLICY_FILE.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                pol.update(saved)
        except Exception:
            pass
    pol["active_model"] = STATE.get("active_gguf") or pol.get("active_model")
    if ADMIN_SEED:
        pol = murr_admin.sign_payload(ADMIN_SEED, pol)
        try:
            POLICY_FILE.write_text(json.dumps(pol, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
    return pol


def is_admin_request(handler) -> bool:
    hdr_key = (handler.headers.get("X-Murr-Admin-Key") or "").strip()
    if hdr_key and murr_admin.verify_secret_matches_owner(hdr_key):
        return True
    client_ip = handler.client_address[0] if handler.client_address else ""
    is_proxied = bool(
        handler.headers.get("Cf-Connecting-Ip")
        or handler.headers.get("Cf-Ray")
        or handler.headers.get("X-Forwarded-For")
    )
    if client_ip in ("127.0.0.1", "::1") and not is_proxied and ADMIN_SEED is not None:
        return True
    return False

WORKERS_FILE = ROOT / "workers.txt"
CHAT_LOGS_DIR = ROOT / "chat_logs"
USERS_JSON_FILE = CHAT_LOGS_DIR / "users.json"
CHATS_JSON_FILE = CHAT_LOGS_DIR / "chats.json"
CHATS_TXT_FILE = CHAT_LOGS_DIR / "chats.txt"
FEEDBACK_JSONL_FILE = CHAT_LOGS_DIR / "feedback.jsonl"
FEEDBACK_TXT_FILE = CHAT_LOGS_DIR / "feedback.txt"
CHAT_LOG_LOCK = threading.Lock()

APP_VERSION = "1.2.0"
PC_VERSION = "1.2.0"
ANDROID_VERSION = "1.2.0"
ANDROID_VERSION_CODE = 2

RATE_LIMIT_LOCK = threading.Lock()
RATE_BUCKETS: dict[tuple[str, str], list[float]] = {}

MAX_PARALLEL_SLOTS = 4
CHAT_QUEUE_COND = threading.Condition()
CHAT_ACTIVE_COUNT = 0
CHAT_WAITERS: list[int] = []
_CHAT_TICKET_SEQ = 0


def chat_queue_stats() -> dict:
    with CHAT_QUEUE_COND:
        return {
            "active": CHAT_ACTIVE_COUNT,
            "waiting": len(CHAT_WAITERS),
            "max_slots": MAX_PARALLEL_SLOTS,
        }


def _get_client_ip(handler) -> str:
    cf_ip = (handler.headers.get("Cf-Connecting-Ip") or "").strip()
    if cf_ip:
        return cf_ip
    xff = (handler.headers.get("X-Forwarded-For") or "").strip()
    if xff:
        return xff.split(",")[0].strip()
    return handler.client_address[0] if getattr(handler, "client_address", None) else "unknown"


def check_rate_limit(handler, bucket: str, limit: int, window_sec: float = 60.0) -> tuple[bool, int]:
    ip = _get_client_ip(handler)
    now = time.monotonic()
    key = (bucket, ip)
    with RATE_LIMIT_LOCK:
        # Periodic lightweight cleanup if map grows
        if len(RATE_BUCKETS) > 2000:
            stale = [k for k, ts in RATE_BUCKETS.items() if not ts or (now - ts[-1]) > 300.0]
            for k in stale:
                RATE_BUCKETS.pop(k, None)
        arr = [t for t in RATE_BUCKETS.get(key, []) if (now - t) < window_sec]
        if len(arr) >= limit:
            retry_after = max(1, int(window_sec - (now - arr[0])))
            RATE_BUCKETS[key] = arr
            return False, retry_after
        arr.append(now)
        RATE_BUCKETS[key] = arr
        return True, 0


def _hash_password(password: str, salt_hex: str) -> str:
    import hashlib
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 120_000)
    return dk.hex()


def _load_users_unlocked() -> dict:
    if not USERS_JSON_FILE.exists():
        return {}
    try:
        data = json.loads(USERS_JSON_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_users_unlocked(users: dict):
    CHAT_LOGS_DIR.mkdir(parents=True, exist_ok=True)
    USERS_JSON_FILE.write_text(json.dumps(users, ensure_ascii=False, indent=2), encoding="utf-8")


def _validate_username(raw: str) -> tuple[str, str]:
    import re
    u = (raw or "").strip()
    if len(u) < 2 or len(u) > 24:
        return "", "Ник должен быть от 2 до 24 символов"
    if not re.fullmatch(r"[A-Za-zА-Яа-яЁё0-9_.\-]+", u):
        return "", "В нике можно использовать только буквы, цифры, _, - и ."
    return u, ""


def auth_register(username_raw: str, password_raw: str) -> tuple[bool, dict]:
    import secrets
    username, err = _validate_username(username_raw)
    if err:
        return False, {"ok": False, "error": err}
    pwd = (password_raw or "").strip()
    if len(pwd) < 4:
        return False, {"ok": False, "error": "Пароль должен быть не короче 4 символов"}
    key = username.lower()
    with CHAT_LOG_LOCK:
        users = _load_users_unlocked()
        if key in users:
            return False, {"ok": False, "error": "Этот ник уже занят. Выберите другой или войдите."}
        salt = secrets.token_hex(16)
        token = secrets.token_hex(24)
        users[key] = {
            "username": username,
            "salt": salt,
            "password_hash": _hash_password(pwd, salt),
            "token": token,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        _save_users_unlocked(users)
    return True, {"ok": True, "username": username, "token": token}


def auth_login(username_raw: str, password_raw: str) -> tuple[bool, dict]:
    import hmac
    username = (username_raw or "").strip()
    pwd = (password_raw or "").strip()
    if not username or not pwd:
        return False, {"ok": False, "error": "Введите ник и пароль"}
    key = username.lower()
    with CHAT_LOG_LOCK:
        users = _load_users_unlocked()
        rec = users.get(key)
        if not rec:
            return False, {"ok": False, "error": "Пользователь с таким ником не найден"}
        calc = _hash_password(pwd, rec.get("salt", ""))
        if not hmac.compare_digest(calc, rec.get("password_hash", "")):
            return False, {"ok": False, "error": "Неверный пароль"}
        return True, {"ok": True, "username": rec["username"], "token": rec["token"]}


def auth_user_by_token(token: str) -> str:
    t = (token or "").strip()
    if not t:
        return ""
    with CHAT_LOG_LOCK:
        users = _load_users_unlocked()
        for rec in users.values():
            if rec.get("token") == t:
                return str(rec.get("username") or "")
    return ""


def auth_from_request(handler) -> str:
    tok = (handler.headers.get("X-Murr-Auth") or "").strip()
    return auth_user_by_token(tok) if tok else ""


def _format_ts(ms_or_sec) -> str:
    try:
        v = float(ms_or_sec)
        if v > 1e11:
            v /= 1000.0
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(v))
    except Exception:
        return time.strftime("%Y-%m-%d %H:%M:%S")


def _normalize_chat_obj(c: dict) -> dict | None:
    if not isinstance(c, dict):
        return None
    cid = str(c.get("id") or "").strip()
    msgs_raw = c.get("messages")
    if not cid or not isinstance(msgs_raw, list) or not msgs_raw:
        return None
    msgs = []
    for m in msgs_raw:
        if not isinstance(m, dict):
            continue
        role = str(m.get("role") or "user").strip()
        content = str(m.get("content") or "")
        item = {"role": role, "content": content}
        if m.get("meta"):
            item["meta"] = str(m.get("meta"))
        msgs.append(item)
    if not msgs:
        return None
    title = str(c.get("title") or "").strip()
    if not title:
        first_u = next((m["content"] for m in msgs if m["role"] == "user" and m["content"].strip()), "Чат")
        title = first_u.strip()[:48]
    updated_at = c.get("updatedAt") or int(time.time() * 1000)
    try:
        updated_at = int(updated_at)
    except Exception:
        updated_at = int(time.time() * 1000)
    owner = str(c.get("owner") or c.get("username") or "").strip()[:32]
    return {
        "id": cid,
        "title": title,
        "updatedAt": updated_at,
        "owner": owner,
        "source": str(c.get("source") or ""),
        "messages": msgs,
    }


def _write_chats_unlocked(chats: list[dict]):
    CHAT_LOGS_DIR.mkdir(parents=True, exist_ok=True)
    chats.sort(key=lambda x: x.get("updatedAt", 0), reverse=True)
    chats = chats[:500]
    CHATS_JSON_FILE.write_text(json.dumps(chats, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = []
    by_user: dict[str, list[str]] = {}
    for c in chats:
        owner = (c.get("owner") or "гость").strip()
        src = f" [{c['source']}]" if c.get("source") else ""
        hdr = f"=== @{owner} · {c.get('title', 'Чат')} ({c.get('id')}) · {_format_ts(c.get('updatedAt'))}{src} ==="
        block = [hdr]
        for m in c.get("messages", []):
            who = f"@{owner}" if m.get("role") == "user" else "murr AI"
            meta = f" ({m['meta']})" if m.get("meta") else ""
            block.append(f"[{who}{meta}]: {m.get('content', '')}")
        block.append("")
        lines.extend(block)
        safe_u = "".join(ch for ch in owner if ch.isalnum() or ch in ("_", "-", ".")) or "guest"
        by_user.setdefault(safe_u, []).extend(block)
    CHATS_TXT_FILE.write_text("\n".join(lines), encoding="utf-8")
    for safe_u, u_lines in by_user.items():
        try:
            (CHAT_LOGS_DIR / f"chats_{safe_u}.txt").write_text("\n".join(u_lines), encoding="utf-8")
        except Exception:
            pass
    return chats


def load_pc_chats(owner: str = "") -> list[dict]:
    with CHAT_LOG_LOCK:
        if not CHATS_JSON_FILE.exists():
            return []
        try:
            data = json.loads(CHATS_JSON_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                if owner:
                    o_low = owner.strip().lower()
                    return [c for c in data if isinstance(c, dict) and (c.get("owner") or "").strip().lower() == o_low]
                return data
        except Exception:
            pass
        return []


def upsert_pc_chats(incoming: list[dict], owner: str = "") -> list[dict]:
    with CHAT_LOG_LOCK:
        existing = []
        if CHATS_JSON_FILE.exists():
            try:
                raw = json.loads(CHATS_JSON_FILE.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    existing = raw
            except Exception:
                existing = []
        by_id = {c["id"]: c for c in existing if isinstance(c, dict) and c.get("id")}
        for raw_c in incoming:
            if owner and isinstance(raw_c, dict):
                raw_c = {**raw_c, "owner": owner}
            norm = _normalize_chat_obj(raw_c)
            if not norm:
                continue
            prev = by_id.get(norm["id"])
            if not prev or norm["updatedAt"] >= prev.get("updatedAt", 0) or len(norm["messages"]) >= len(prev.get("messages", [])):
                by_id[norm["id"]] = norm
        return _write_chats_unlocked(list(by_id.values()))


def delete_pc_chat(chat_id: str, owner: str = "") -> list[dict]:
    with CHAT_LOG_LOCK:
        if not CHATS_JSON_FILE.exists():
            return []
        try:
            existing = json.loads(CHATS_JSON_FILE.read_text(encoding="utf-8"))
        except Exception:
            existing = []
        o_low = owner.strip().lower()
        filtered = []
        for c in existing:
            if not isinstance(c, dict):
                continue
            if c.get("id") == chat_id and (not o_low or (c.get("owner") or "").strip().lower() == o_low):
                continue
            filtered.append(c)
        return _write_chats_unlocked(filtered)


def save_feedback_entry(payload: dict, username: str = ""):
    with CHAT_LOG_LOCK:
        CHAT_LOGS_DIR.mkdir(parents=True, exist_ok=True)
        uname = (username or str(payload.get("username") or "")).strip()[:32]
        entry = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "username": uname or "гость",
            "source": str(payload.get("source") or "unknown").strip()[:32],
            "category": str(payload.get("category") or "Отзыв").strip()[:48],
            "contact": str(payload.get("contact") or "").strip()[:120],
            "message": str(payload.get("message") or "").strip()[:4000],
        }
        with open(FEEDBACK_JSONL_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        contact_s = f" | Контакт: {entry['contact']}" if entry["contact"] else ""
        txt_block = (
            f"[{entry['timestamp']}] (@{entry['username']} · {entry['source']}) [{entry['category']}]{contact_s}\n"
            f"{entry['message']}\n"
            f"{'-' * 60}\n"
        )
        with open(FEEDBACK_TXT_FILE, "a", encoding="utf-8") as f:
            f.write(txt_block)


def load_admin_overview() -> dict:
    with CHAT_LOG_LOCK:
        users_raw = _load_users_unlocked()
        chats_raw = []
        if CHATS_JSON_FILE.exists():
            try:
                parsed = json.loads(CHATS_JSON_FILE.read_text(encoding="utf-8"))
                if isinstance(parsed, list):
                    chats_raw = parsed
            except Exception:
                pass
        chat_counts: dict[str, int] = {}
        for c in chats_raw:
            if isinstance(c, dict):
                o = (c.get("owner") or "гость").strip().lower()
                chat_counts[o] = chat_counts.get(o, 0) + 1
        users_list = []
        for k, rec in users_raw.items():
            if not isinstance(rec, dict):
                continue
            uname = str(rec.get("username") or k)
            users_list.append({
                "username": uname,
                "created_at": str(rec.get("created_at") or ""),
                "chat_count": chat_counts.get(uname.lower(), 0),
            })
        users_list.sort(key=lambda x: x.get("created_at", ""), reverse=True)

        fb_list = []
        if FEEDBACK_JSONL_FILE.exists():
            try:
                for ln in FEEDBACK_JSONL_FILE.read_text(encoding="utf-8").splitlines():
                    ln = ln.strip()
                    if not ln:
                        continue
                    try:
                        fb_list.append(json.loads(ln))
                    except Exception:
                        pass
            except Exception:
                pass
        fb_list.reverse()
        return {
            "users": users_list,
            "feedback": fb_list[:200],
            "stats": {
                "users_count": len(users_list),
                "chats_count": len(chats_raw),
                "feedback_count": len(fb_list),
            },
        }


def admin_delete_user(username: str) -> bool:
    key = (username or "").strip().lower()
    if not key:
        return False
    with CHAT_LOG_LOCK:
        users = _load_users_unlocked()
        if key not in users:
            return False
        users.pop(key, None)
        _save_users_unlocked(users)
        return True


def read_workers():
    if not WORKERS_FILE.exists():
        return []
    return [
        ln.strip()
        for ln in WORKERS_FILE.read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]


def write_workers(workers):
    header = (
        "# Список RPC-воркеров (телефоны с Mesh Worker APK или другие ПК с ggml-rpc-server).\n"
        "# Указывайте по одному адресу на строку в формате IP:ПОРТ, например:\n"
        "# 100.80.10.20:50052\n"
    )
    body = "\n".join(w.strip() for w in workers if w.strip())
    WORKERS_FILE.write_text(header + (body + "\n" if body else ""), encoding="utf-8")


def check_worker_online(addr: str) -> bool:
    try:
        host, port_s = addr.rsplit(":", 1)
        with socket.create_connection((host.strip(), int(port_s)), timeout=0.8):
            return True
    except Exception:
        return False


MODEL_DIRS = [config.OUTPUT_DIR, Path("E:/murr-ai-models"), Path("D:/murr-ai-models")]


def list_gguf_models():
    names = set()
    for d in MODEL_DIRS:
        if d.exists():
            for p in d.glob("*.gguf"):
                names.add(p.name)
    return sorted(names)


def resolve_gguf_path(name: str) -> Path:
    for d in MODEL_DIRS:
        cand = d / name
        if cand.exists():
            return cand
    return config.OUTPUT_DIR / name


def get_combined_workers():
    """Объединяет ручные воркеры (workers.txt) и авто-подключённые через туннель."""
    result = []
    seen = set()
    hub = STATE.get("tunnel_hub")
    if hub:
        for w in hub.list_workers():
            seen.add(w["addr"])
            result.append(w)
    for addr in read_workers():
        if addr in seen:
            continue
        seen.add(addr)
        result.append({
            "id": "",
            "name": "Ручной",
            "addr": addr,
            "mode": "manual",
            "ram_mb": 0,
            "threads": 0,
            "online": check_worker_online(addr),
        })
    return result


def get_pool_stats(workers: list[dict]) -> dict:
    """Считает суммарный пул памяти (VRAM + ОЗУ) главного ПК и всех онлайн-воркеров."""
    host_vram_mb = 0
    host_gpu = "CPU"
    if torch.cuda.is_available():
        try:
            props = torch.cuda.get_device_properties(0)
            host_vram_mb = int(props.total_memory // (1024 * 1024))
            host_gpu = props.name
        except Exception:
            pass

    host_ram_mb = int(get_host_ram_gb() * 1024)
    vram_mb = 0 if STATE.get("vault_only") else host_vram_mb
    ram_mb = 0 if STATE.get("vault_only") else int(host_ram_mb * 0.75)
    online_count = 1  # host PC
    admin_nodes = 1 if ADMIN_SEED else 0
    standby_hosts = 0
    fast_vram_workers = 0
    for w in workers:
        if not w.get("online"):
            continue
        online_count += 1
        if w.get("is_admin"):
            admin_nodes += 1
        if w.get("can_host"):
            standby_hosts += 1
        mem = int(w.get("ram_mb") or 0)
        mtype = (w.get("mem_type") or "ram").lower()
        if mtype == "vram":
            vram_mb += mem
            if float(w.get("rtt_ms", 15.0)) <= 35.0:
                fast_vram_workers += 1
        else:
            ram_mb += mem

    return {
        "vram_mb": vram_mb,
        "ram_mb": ram_mb,
        "total_mb": vram_mb + ram_mb,
        "nodes_online": online_count,
        "admin_nodes": admin_nodes,
        "standby_hosts": standby_hosts,
        "fast_vram_workers": fast_vram_workers,
        "strategy": STATE.get("pool_strategy", ""),
        "host_gpu": "Хранилище (0% GPU)" if STATE.get("vault_only") else host_gpu,
        "host_vram_mb": 0 if STATE.get("vault_only") else host_vram_mb,
    }


def compute_tensor_split(workers_meta: list[dict]) -> str:
    """Строит --tensor-split (ПК VRAM + выделенная RAM каждого воркера)."""
    if not workers_meta or not any(w.get("ram_mb", 0) > 0 for w in workers_meta):
        return ""
    pc_vram_mb = 4500
    if torch.cuda.is_available():
        try:
            total_mb = torch.cuda.get_device_properties(0).total_memory // (1024 * 1024)
            pc_vram_mb = max(1024, int(total_mb * 0.75))
        except Exception:
            pass
    parts = [str(pc_vram_mb)]
    for w in workers_meta:
        parts.append(str(max(256, int(w.get("ram_mb") or 2048))))
    return ",".join(parts)


def model_fits_locally(gguf_path: Path) -> bool:
    """Проверяет, помещается ли модель целиком на этом ПК (VRAM + 75% ОЗУ)."""
    if not gguf_path.exists():
        return True
    size_gb = gguf_path.stat().st_size / (1024 ** 3)
    return size_gb <= (get_host_ram_gb() * 0.75)


def select_pool_workers(gguf_path: Path, workers_meta: list[dict]) -> tuple[list[dict], int, str]:
    """Умный 3-уровневый планировщик пула памяти:
    1) Быстрые GPU-узлы (VRAM по LAN / Tailscale P2P, пинг <= 35 мс) подключаются ВСЕГДА и забирают слои MoE с медленного CPU на видеокарты!
    2) ОЗУ телефонов и удалённых CPU подключается автоматически, когда модель превышает локальную память хоста (>75% ОЗУ).
    3) Если модель помещается локально и внешних GPU нет — работает локальный GPU + Speculative N-gram без сетевых задержек Wi-Fi.
    """
    online = [w for w in workers_meta if w.get("online", True)]
    fast_vram = [w for w in online if (w.get("mem_type") or "ram").lower() == "vram" and float(w.get("rtt_ms", 15.0)) <= 35.0]
    extra_vram_mb = sum(int(w.get("ram_mb") or 0) for w in fast_vram)
    fits = model_fits_locally(gguf_path)

    if not fits and online:
        extra_layers = extra_vram_mb // 380
        cpu_moe = max(0, 38 - extra_layers)
        return online, cpu_moe, f"Объединённый пул VRAM+ОЗУ ({len(online)} узл.)"
    if fast_vram:
        extra_layers = max(1, extra_vram_mb // 380)
        cpu_moe = max(0, 38 - extra_layers)
        return fast_vram, cpu_moe, f"Ускорение GPU-пулом (+{round(extra_vram_mb / 1024, 1)} ГБ VRAM, −{extra_layers} CPU-слоёв)"
    return [], 38, "Локальный GPU + MoE гибрид (внешние GPU ускоряют слои, ОЗУ пула — резерв >24 ГБ)"


def restart_llama_engine(gguf_name: str, workers_meta: list[dict], port: int):
    """Бесшовный (blue-green) перезапуск llama-server без простоя чата."""
    if STATE.get("vault_only"):
        return
    gguf_path = resolve_gguf_path(gguf_name)
    if not gguf_path.exists():
        raise FileNotFoundError(f"Модель не найдена: {gguf_path}")
    chosen_workers, cpu_moe_layers, strategy_label = select_pool_workers(gguf_path, workers_meta)
    STATE["pool_strategy"] = strategy_label
    rpc_str = ",".join(w["addr"] for w in chosen_workers)
    tensor_split = compute_tensor_split(chosen_workers)

    with STATE["lock"]:
        cur_port = STATE.get("llama_port") or port
        base_port = STATE.get("base_llama_port") or port
        next_port = (base_port + 2) if cur_port == base_port else base_port
        old_proc = STATE.get("llama_proc")
        old_alive = old_proc is not None and old_proc.poll() is None

        try:
            new_proc, new_port = start_llama_server(gguf_path, next_port, rpc_str, tensor_split, cpu_moe_layers=cpu_moe_layers)
            STATE["llama_proc"] = new_proc
            STATE["llama_port"] = new_port
            STATE["active_gguf"] = gguf_name
            STATE["rpc_workers"] = [w["addr"] for w in chosen_workers]
            if old_alive and old_proc is not new_proc:
                def _stop_old(p=old_proc):
                    time.sleep(1.0)
                    if p.poll() is None:
                        p.terminate()
                        try:
                            p.wait(timeout=5)
                        except Exception:
                            p.kill()
                threading.Thread(target=_stop_old, daemon=True).start()
        except Exception as e:
            print(f"[Меш] Новый движок с RPC не поднялся ({e}).")
            if old_alive:
                print("[Меш] Старый движок продолжает работать без простоя.")
                return
            print("[Меш] Старого движка нет — поднимаю локальный GPU...")
            proc, llama_port = start_llama_server(gguf_path, base_port, "", "", cpu_moe_layers=38)
            STATE["llama_proc"] = proc
            STATE["llama_port"] = llama_port
            STATE["active_gguf"] = gguf_name
            STATE["rpc_workers"] = []


def schedule_mesh_reload():
    """Перезапускает llama-server при изменении GPU-пула VRAM или если крупная модель требует ОЗУ воркеров."""
    if STATE["backend"] != "llama" or STATE.get("vault_only"):
        return
    gguf_path = resolve_gguf_path(STATE.get("active_gguf") or DEFAULT_GGUF.name)
    workers = get_combined_workers()
    chosen, _, strategy_label = select_pool_workers(gguf_path, workers)
    STATE["pool_strategy"] = strategy_label
    desired_addrs = sorted(w["addr"] for w in chosen)
    current_addrs = sorted(STATE.get("rpc_workers") or [])
    if desired_addrs == current_addrs:
        return
    old_timer = STATE.get("reload_timer")
    if old_timer:
        old_timer.cancel()

    def _do():
        try:
            w_now = get_combined_workers()
            print(f"[Меш] Обновление активного GPU/RAM пула: {[w['addr'] for w in w_now if w['online']]}")
            restart_llama_engine(STATE["active_gguf"], w_now, STATE["llama_port"] or 7861)
        except Exception as e:
            print(f"[Меш] Ошибка перезапуска движка: {e}")

    t = threading.Timer(1.5, _do)
    t.daemon = True
    STATE["reload_timer"] = t
    t.start()


def compute_dynamic_slots(workers: list[dict] | None = None) -> int:
    """Автоматически масштабирует число одновременных ответов (-np) от объёма пула памяти и GPU-узлов."""
    try:
        pool = get_pool_stats(workers if workers is not None else get_combined_workers())
        total_gb = (pool.get("total_mb") or 0) / 1024.0
        extra_gpus = sum(
            1 for w in (workers if workers is not None else get_combined_workers())
            if w.get("online") and w.get("mem_type") == "vram"
        )
    except Exception:
        total_gb = 0.0
        extra_gpus = 0
    if total_gb >= 80.0 or extra_gpus >= 3:
        return 12
    if total_gb >= 56.0 or extra_gpus >= 2:
        return 8
    if total_gb >= 38.0 or extra_gpus >= 1:
        return 6
    return 4


def start_llama_server(gguf_path: Path, port: int, rpc_workers: str = "", tensor_split: str = "", cpu_moe_layers: int = 38):
    """Запускает llama-server.exe с оптимальными флагами скорости и авто-масштабированием слотов от пула памяти."""
    global MAX_PARALLEL_SLOTS
    size_gb = gguf_path.stat().st_size / (1024 ** 3) if gguf_path.exists() else 0.0
    is_large_moe = ("a3b" in gguf_path.name.lower() or "moe" in gguf_path.name.lower()) and size_gb > 5.0
    phys_cores = max(4, (os.cpu_count() or 12) // 2)
    gen_threads = max(4, phys_cores - 2) if is_large_moe else phys_cores
    slots = compute_dynamic_slots()
    MAX_PARALLEL_SLOTS = slots
    ctx_total = slots * 8192

    cmd = [
        str(LLAMA_SERVER),
        "-m", str(gguf_path),
        "--host", "127.0.0.1",
        "--port", str(port),
        "-ngl", "99",
        "-c", str(ctx_total),
        "-fa", "on",
        "-ctk", "q8_0",
        "-ctv", "q8_0",
        "--reasoning-budget", "0",
        "-t", str(gen_threads),
        "-tb", str(phys_cores),
        "-b", "1024",
        "-ub", "512",
        "-np", str(slots),
        "--cont-batching",
    ]
    if not is_large_moe:
        cmd.extend(["--spec-type", "ngram-simple"])
    if is_large_moe and cpu_moe_layers > 0:
        cmd.extend(["--n-cpu-moe", str(cpu_moe_layers)])
    if rpc_workers:
        cmd.extend(["--rpc", rpc_workers])
    if tensor_split and rpc_workers:
        cmd.extend(["--tensor-split", tensor_split])
    log_file = open(ROOT / "tools" / "llama" / "server.log", "wb")
    proc = subprocess.Popen(cmd, stdout=log_file, stderr=log_file)
    atexit.register(lambda: proc.poll() is None and proc.terminate())

    max_checks = 480 if (rpc_workers or size_gb > 5.0) else 60
    last_err = None
    for _ in range(max_checks):
        if proc.poll() is not None:
            raise RuntimeError(f"llama-server завершился с кодом {proc.returncode}")
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
            conn.request("GET", "/health")
            resp = conn.getresponse()
            resp.read()
            conn.close()
            if resp.status == 200:
                return proc, port
            last_err = f"HTTP {resp.status}"
        except Exception as e:
            last_err = repr(e)
        time.sleep(0.5)
    proc.terminate()
    raise RuntimeError(f"Не удалось дождаться запуска llama-server: {last_err}")


def ensure_llama_alive():
    """Если llama-server упал (например, отвалился удалённый RPC-воркер), мгновенно поднимает локальный GPU."""
    if STATE.get("backend") != "llama" or STATE.get("vault_only"):
        return
    proc = STATE.get("llama_proc")
    if proc is not None and proc.poll() is None:
        return
    with STATE["lock"]:
        if STATE.get("vault_only"):
            return
        proc = STATE.get("llama_proc")
        if proc is not None and proc.poll() is None:
            return
        gguf_path = resolve_gguf_path(STATE.get("active_gguf") or DEFAULT_GGUF.name)
        base_port = STATE.get("base_llama_port") or 7861
        print("[Watchdog] llama-server остановился — автоматически поднимаю локальный GPU без проблемного RPC...")
        new_proc, new_port = start_llama_server(gguf_path, base_port, "", "")
        STATE["llama_proc"] = new_proc
        STATE["llama_port"] = new_port
        STATE["rpc_workers"] = []


def set_vault_only_mode(enable: bool):
    """Переключает админ-ПК между режимом Хост+Хранилище и режимом Только Хранилище (0% нагрузки на GPU)."""
    with STATE["lock"]:
        STATE["vault_only"] = bool(enable)
        proc = STATE.get("llama_proc")
        if enable:
            STATE["pool_strategy"] = "Хранилище и Админ-контроль (0% GPU · генерация передана сети)"
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=4)
                except Exception:
                    proc.kill()
            STATE["llama_proc"] = None
            STATE["rpc_workers"] = []
    if not enable and STATE.get("backend") == "llama":
        restart_llama_engine(STATE.get("active_gguf") or DEFAULT_GGUF.name, get_combined_workers(), STATE.get("llama_port") or 7861)
        cf = STATE.get("cf_tunnel")
        if cf and cf.url:
            threading.Thread(
                target=publish_tunnel_beacon,
                kwargs={"public_url": cf.url, "http_port": STATE.get("http_port", 7860), "role": "admin_host", "admin_seed": ADMIN_SEED, "policy": load_or_build_policy()},
                daemon=True,
            ).start()


def find_floating_host_url() -> str:
    """Ищет активный дежурный хост в сети, если главный ПК переведён в режим Только Хранилище (0% GPU)."""
    my_urls = set(get_host_direct_urls(STATE.get("http_port", 7860)))
    cf = STATE.get("cf_tunnel")
    if cf and cf.url:
        my_urls.add(cf.url)
    # 1. Среди подключённых ПК-воркеров с can_host + ts_target
    for w in get_combined_workers():
        ts_t = (w.get("ts_target") or "").strip()
        if w.get("online") and w.get("can_host") and ts_t:
            u = f"http://{ts_t}" if not ts_t.startswith("http") else ts_t
            if u not in my_urls:
                try:
                    with urllib.request.urlopen(f"{u}/api/mesh", timeout=2.5) as r:
                        d = json.loads(r.read().decode("utf-8", errors="replace"))
                        if not d.get("vault_only"):
                            return u
                except Exception:
                    pass
    # 2. Из облачного маяка ntfy.sh
    try:
        import urllib.request as _ur
        req = _ur.Request(f"https://ntfy.sh/{MURR_BEACON_TOPIC}/json?poll=1&since=all", headers={"User-Agent": "murr-vault/1.0"})
        with _ur.urlopen(req, timeout=3.5) as resp:
            lines = [ln.strip() for ln in resp.read().decode("utf-8", errors="replace").splitlines() if ln.strip()]
        for ln in reversed(lines[-15:]):
            evt = json.loads(ln)
            if evt.get("event") != "message":
                continue
            msg = json.loads(evt.get("message") or "{}")
            if msg.get("role") == "vault_only":
                continue
            cands = []
            if msg.get("tsnet_target"):
                cands.append(f"http://{msg['tsnet_target']}")
            cands.extend(msg.get("direct_urls") or [])
            if msg.get("public_url"):
                cands.append(msg["public_url"])
            for cu in cands:
                if not cu or cu in my_urls:
                    continue
                try:
                    with _ur.urlopen(f"{cu}/api/mesh", timeout=2.5) as r2:
                        d2 = json.loads(r2.read().decode("utf-8", errors="replace"))
                        if not d2.get("vault_only"):
                            return cu
                except Exception:
                    pass
    except Exception:
        pass
    return ""


def start_llama_watchdog():
    def _loop():
        while True:
            time.sleep(3.0)
            try:
                if STATE.get("backend") == "llama" and not STATE.get("vault_only"):
                    proc = STATE.get("llama_proc")
                    if proc is not None and proc.poll() is not None:
                        ensure_llama_alive()
            except Exception as e:
                print(f"[Watchdog] Ошибка автовосстановления: {e}")

    t = threading.Thread(target=_loop, daemon=True)
    t.start()


def stream_from_llama(messages, system_prompt, max_new_tokens, temperature, top_p):
    """Стримит ответ из llama-server через /v1/chat/completions (с автовосстановлением при падении RPC)."""
    full_messages = []
    if system_prompt:
        full_messages.append({"role": "system", "content": system_prompt})
    full_messages.extend(messages[-12:])

    body = json.dumps({
        "messages": full_messages,
        "max_tokens": max_new_tokens,
        "temperature": max(temperature, 0.01),
        "top_p": top_p,
        "repeat_penalty": 1.1,
        "stream": True,
        "chat_template_kwargs": {"enable_thinking": config.ENABLE_THINKING},
    }, ensure_ascii=False).encode("utf-8")

    ensure_llama_alive()
    conn = None
    resp = None
    for attempt in range(2):
        try:
            conn = http.client.HTTPConnection("127.0.0.1", STATE["llama_port"], timeout=300)
            conn.request("POST", "/v1/chat/completions", body=body, headers={"Content-Type": "application/json"})
            resp = conn.getresponse()
            break
        except (ConnectionRefusedError, OSError, http.client.HTTPException):
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass
            if attempt == 0:
                STATE["llama_proc"] = None
                ensure_llama_alive()
            else:
                raise
    try:
        if resp.status == 503:
            resp.read()
            raise RuntimeError("Модель сейчас загружается на устройства меш-сети, повторите через несколько секунд.")
        if resp.status != 200:
            err_body = resp.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"llama-server HTTP {resp.status}: {err_body[:200]}")
        while True:
            raw_line = resp.readline()
            if not raw_line:
                break
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line.startswith("data: "):
                continue
            payload = line[6:]
            if payload == "[DONE]":
                break
            chunk = json.loads(payload)
            delta = chunk.get("choices", [{}])[0].get("delta", {})
            token = delta.get("content")
            if token:
                yield token
    finally:
        conn.close()


def generate_stream(messages, system_prompt, max_new_tokens, temperature, top_p):
    """Генерирует ответ по токенам через активный бэкенд."""
    if STATE["backend"] == "llama":
        yield from stream_from_llama(messages, system_prompt, max_new_tokens, temperature, top_p)
        return

    tokenizer = STATE["tokenizer"]
    model = STATE["model"]

    full_messages = []
    if system_prompt:
        full_messages.append({"role": "system", "content": system_prompt})
    full_messages.extend(messages)
    history = chat_utils.trim_history(full_messages, 13)

    prompt = tokenizer.apply_chat_template(
        history,
        tokenize=True,
        add_generation_prompt=True,
        enable_thinking=config.ENABLE_THINKING,
        return_dict=True,
        return_tensors="pt",
    ).to(model.device)

    streamer = TextIteratorStreamer(tokenizer, skip_prompt=True, skip_special_tokens=True)
    gen_kwargs = dict(
        **prompt,
        streamer=streamer,
        max_new_tokens=max_new_tokens,
        do_sample=temperature > 0.05,
        temperature=max(temperature, 0.01),
        top_p=top_p,
        repetition_penalty=1.1,
        pad_token_id=tokenizer.pad_token_id,
    )

    def run_gen():
        with STATE["lock"], torch.no_grad():
            model.generate(**gen_kwargs)

    thread = Thread(target=run_gen, daemon=True)
    thread.start()
    for chunk in streamer:
        if chunk:
            yield chunk
    thread.join()


class ChatHandler(BaseHTTPRequestHandler):
    """HTTP-обработчик статики и API чата."""

    def log_message(self, format, *args):
        pass

    def _send_json(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/ws/worker"):
            hub = STATE.get("tunnel_hub")
            if hub:
                hub.handle_upgrade(self)
            else:
                self._send_json(503, {"error": "Hub not ready"})
            return

        if self.path in ("/", "/index.html"):
            html = (WEB_DIR / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return

        if self.path == "/MeshWorker.apk":
            apk = ROOT / "MeshWorker.apk"
            if not apk.exists():
                self._send_json(404, {"error": "APK not found"})
                return
            data = apk.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.android.package-archive")
            self.send_header("Content-Disposition", 'attachment; filename="MeshWorker.apk"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if self.path == "/murr-AI.exe":
            exe = ROOT / "murr-AI.exe"
            if not exe.exists():
                self._send_json(404, {"error": "EXE not found"})
                return
            size = exe.stat().st_size
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", 'attachment; filename="murr-AI.exe"')
            self.send_header("Content-Length", str(size))
            self.end_headers()
            with open(exe, "rb") as f:
                while True:
                    chunk = f.read(1024 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
            return

        if self.path == "/api/info":
            gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU"
            self._send_json(200, {
                "model": config.BASE_MODEL,
                "mode": STATE["mode"],
                "default_system": config.SYSTEM_PROMPT,
                "device": gpu,
                "version": APP_VERSION,
            })
            return

        if self.path == "/api/version":
            exe_p = ROOT / "murr-AI.exe"
            apk_p = ROOT / "MeshWorker.apk"
            self._send_json(200, {
                "version": APP_VERSION,
                "pc_version": PC_VERSION,
                "android_version": ANDROID_VERSION,
                "android_version_code": ANDROID_VERSION_CODE,
                "exe_url": "/murr-AI.exe",
                "apk_url": "/MeshWorker.apk",
                "exe_size": exe_p.stat().st_size if exe_p.exists() else 0,
                "apk_size": apk_p.stat().st_size if apk_p.exists() else 0,
            })
            return

        if self.path == "/api/admin/overview":
            if not is_admin_request(self):
                self._send_json(403, {"error": "Доступ запрещён: нужен ключ администратора сети"})
                return
            self._send_json(200, load_admin_overview())
            return

        if self.path == "/api/auth/me":
            uname = auth_from_request(self)
            if uname:
                self._send_json(200, {"ok": True, "username": uname})
            else:
                self._send_json(401, {"ok": False, "error": "Не авторизован"})
            return

        if self.path == "/api/chats":
            uname = auth_from_request(self)
            self._send_json(200, {"chats": load_pc_chats(owner=uname) if uname else []})
            return

        if self.path == "/api/mesh":
            cf = STATE.get("cf_tunnel")
            workers = get_combined_workers()
            peers_file = ROOT / "peers.txt"
            peers = []
            if cf and cf.url:
                peers.append(cf.url)
            if peers_file.exists():
                for line in peers_file.read_text(encoding="utf-8").splitlines():
                    u = line.strip()
                    if u and not u.startswith("#") and u not in peers:
                        peers.append(u)
            self._send_json(200, {
                "backend": STATE["backend"],
                "active_model": STATE["active_gguf"],
                "models": list_gguf_models(),
                "public_url": cf.url if cf else "",
                "direct_urls": get_host_direct_urls(STATE.get("http_port", 7860)),
                "workers": workers,
                "pool": get_pool_stats(workers),
                "queue": chat_queue_stats(),
                "peers": peers,
                "host_name": os.environ.get("COMPUTERNAME") or socket.gethostname(),
                "host_is_admin": bool(ADMIN_SEED),
                "is_admin_viewer": is_admin_request(self),
                "vault_only": bool(STATE.get("vault_only")),
                "owner_pubkey": murr_admin.OWNER_PUBKEY_HEX,
                "policy": load_or_build_policy(),
            })
            return

        self._send_json(404, {"error": "Not found"})

    def do_POST(self):
        if self.path == "/api/auth/register":
            allowed, wait_s = check_rate_limit(self, "auth_register", limit=10, window_sec=60.0)
            if not allowed:
                self._send_json(429, {"ok": False, "error": f"Слишком много попыток регистрации. Подождите {wait_s} сек."})
                return
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception:
                payload = {}
            ok, res = auth_register(payload.get("username", ""), payload.get("password", ""))
            self._send_json(200 if ok else 400, res)
            return

        if self.path == "/api/auth/login":
            allowed, wait_s = check_rate_limit(self, "auth_login", limit=15, window_sec=60.0)
            if not allowed:
                self._send_json(429, {"ok": False, "error": f"Слишком много попыток входа. Подождите {wait_s} сек."})
                return
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception:
                payload = {}
            ok, res = auth_login(payload.get("username", ""), payload.get("password", ""))
            self._send_json(200 if ok else 401, res)
            return

        if self.path == "/api/admin/users/delete":
            if not is_admin_request(self):
                self._send_json(403, {"error": "Доступ запрещён: нужен ключ администратора сети"})
                return
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception:
                payload = {}
            target_user = str(payload.get("username") or "").strip()
            deleted = admin_delete_user(target_user)
            self._send_json(200, {"ok": deleted, "overview": load_admin_overview()})
            return

        if self.path == "/api/admin/verify":
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception:
                payload = {}
            key = str(payload.get("admin_key") or "").strip()
            ok = murr_admin.verify_secret_matches_owner(key)
            self._send_json(200, {"ok": ok})
            return

        if self.path == "/api/admin/kick":
            if not is_admin_request(self):
                self._send_json(403, {"error": "Доступ запрещён: нужен ключ администратора сети"})
                return
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            target = str(payload.get("target") or "").strip()
            ban = bool(payload.get("ban", False))
            hub = STATE.get("tunnel_hub")
            kicked = hub.kick_worker(target, ban_name=ban) if (hub and target) else False
            self._send_json(200, {"ok": kicked, "workers": get_combined_workers()})
            return

        if self.path == "/api/admin/mode":
            if not is_admin_request(self):
                self._send_json(403, {"error": "Доступ запрещён: нужен ключ администратора сети"})
                return
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            enable_vault = bool(payload.get("vault_only", False))
            set_vault_only_mode(enable_vault)
            self._send_json(200, {"ok": True, "vault_only": STATE["vault_only"], "pool": get_pool_stats(get_combined_workers())})
            return

        if self.path == "/api/vault/sync":
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"error": f"Bad JSON: {e}"})
                return
            chats_in = payload.get("chats") if isinstance(payload.get("chats"), list) else []
            fb_in = payload.get("feedback") if isinstance(payload.get("feedback"), list) else []
            saved_chats = upsert_pc_chats(chats_in) if chats_in else load_pc_chats()
            for fb in fb_in:
                if isinstance(fb, dict) and fb.get("message"):
                    save_feedback_entry(fb)
            self._send_json(200, {"ok": True, "chats_total": len(saved_chats), "feedback_synced": len(fb_in)})
            return

        if self.path == "/api/mesh":
            if not is_admin_request(self):
                self._send_json(403, {"error": "Управление сетью доступно только Админ-ПК"})
                return
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"error": f"Bad JSON: {e}"})
                return
            hub_addrs = {w["addr"] for w in (STATE["tunnel_hub"].list_workers() if STATE["tunnel_hub"] else [])}
            manual_workers = [w.strip() for w in payload.get("workers", []) if w.strip() and w.strip() not in hub_addrs]
            model_name = payload.get("model") or STATE["active_gguf"]
            write_workers(manual_workers)
            combined = get_combined_workers()
            if STATE["backend"] == "llama":
                try:
                    restart_llama_engine(model_name, combined, STATE["llama_port"] or 7861)
                except Exception as e:
                    self._send_json(500, {"error": str(e)})
                    return
            self._send_json(200, {
                "ok": True,
                "active_model": STATE["active_gguf"],
                "workers": combined,
            })
            return

        if self.path == "/api/chats":
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"error": f"Bad JSON: {e}"})
                return
            uname = auth_from_request(self)
            incoming = []
            if isinstance(payload.get("chat"), dict):
                incoming.append(payload["chat"])
            if isinstance(payload.get("chats"), list):
                incoming.extend(payload["chats"])
            saved = upsert_pc_chats(incoming, owner=uname)
            self._send_json(200, {"ok": True, "count": len(saved)})
            return

        if self.path == "/api/chats/delete":
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"error": f"Bad JSON: {e}"})
                return
            uname = auth_from_request(self)
            cid = str(payload.get("id") or "").strip()
            saved = delete_pc_chat(cid, owner=uname) if cid else load_pc_chats(owner=uname)
            self._send_json(200, {"ok": True, "count": len(saved)})
            return

        if self.path == "/api/feedback":
            allowed, wait_s = check_rate_limit(self, "feedback", limit=8, window_sec=60.0)
            if not allowed:
                self._send_json(429, {"ok": False, "error": f"Слишком много отзывов подряд. Подождите {wait_s} сек."})
                return
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"error": f"Bad JSON: {e}"})
                return
            msg = str(payload.get("message") or "").strip()
            if not msg:
                self._send_json(400, {"error": "Пустое сообщение"})
                return
            uname = auth_from_request(self)
            save_feedback_entry(payload, username=uname)
            self._send_json(200, {"ok": True})
            return

        if self.path != "/api/chat":
            self._send_json(404, {"error": "Not found"})
            return

        allowed, wait_s = check_rate_limit(self, "chat", limit=30, window_sec=60.0)
        if not allowed:
            self._send_json(429, {"ok": False, "error": f"Превышен лимит запросов к чату. Подождите {wait_s} сек."})
            return

        length = int(self.headers.get("Content-Length", 0))
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception as e:
            self._send_json(400, {"error": f"Bad JSON: {e}"})
            return

        messages = payload.get("messages", [])
        raw_sys = payload.get("system_prompt")
        if raw_sys is None:
            raw_sys = payload.get("system")
        system_prompt = (raw_sys if raw_sys is not None else config.SYSTEM_PROMPT).strip()
        max_new_tokens = int(payload.get("max_new_tokens", 384))
        temperature = float(payload.get("temperature", 0.8))
        top_p = float(payload.get("top_p", 0.9))

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()

        if STATE.get("vault_only"):
            alt_host = find_floating_host_url()
            if not alt_host:
                err = json.dumps({"error": "Главный ПК сейчас в режиме Хранилища (0% GPU), дежурный хост сети ещё не подключился."}, ensure_ascii=False)
                self.wfile.write(f"data: {err}\n\n".encode("utf-8"))
                self.wfile.flush()
                return
            try:
                import urllib.request as _ur
                req = _ur.Request(
                    f"{alt_host}/api/chat",
                    data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                    headers={"Content-Type": "application/json; charset=utf-8"},
                    method="POST",
                )
                with _ur.urlopen(req, timeout=120) as resp:
                    while True:
                        ln = resp.readline()
                        if not ln:
                            break
                        self.wfile.write(ln)
                        self.wfile.flush()
            except Exception as e:
                err = json.dumps({"error": f"Ошибка связи с дежурным хостом ({alt_host}): {e}"}, ensure_ascii=False)
                self.wfile.write(f"data: {err}\n\n".encode("utf-8"))
                self.wfile.flush()
            return

        global CHAT_ACTIVE_COUNT, _CHAT_TICKET_SEQ
        # Если локальные слоты уже заняты, пробуем перелить запрос на свободный ПК-хост в сети
        if CHAT_ACTIVE_COUNT >= MAX_PARALLEL_SLOTS:
            alt_host = find_floating_host_url()
            if alt_host:
                try:
                    import urllib.request as _ur
                    req = _ur.Request(
                        f"{alt_host}/api/chat",
                        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                        headers={"Content-Type": "application/json; charset=utf-8"},
                        method="POST",
                    )
                    with _ur.urlopen(req, timeout=300) as resp:
                        while True:
                            ln = resp.readline()
                            if not ln:
                                break
                            self.wfile.write(ln)
                            self.wfile.flush()
                    return
                except Exception:
                    pass

        ticket = None
        acquired = False
        try:
            with CHAT_QUEUE_COND:
                _CHAT_TICKET_SEQ += 1
                ticket = _CHAT_TICKET_SEQ
                CHAT_WAITERS.append(ticket)
                last_pos = -1
                while True:
                    pos = CHAT_WAITERS.index(ticket)
                    if pos == 0 and CHAT_ACTIVE_COUNT < MAX_PARALLEL_SLOTS:
                        CHAT_WAITERS.pop(0)
                        CHAT_ACTIVE_COUNT += 1
                        acquired = True
                        CHAT_QUEUE_COND.notify_all()
                        break
                    queue_pos = pos + 1
                    active_now = CHAT_ACTIVE_COUNT
                    # Release lock while sending SSE queue update / keepalive
                    CHAT_QUEUE_COND.release()
                    try:
                        if queue_pos != last_pos:
                            q_evt = json.dumps({"queue": queue_pos, "active": active_now, "max_slots": MAX_PARALLEL_SLOTS}, ensure_ascii=False)
                            self.wfile.write(f"data: {q_evt}\n\n".encode("utf-8"))
                            self.wfile.flush()
                            last_pos = queue_pos
                        else:
                            self.wfile.write(b": keepalive\n\n")
                            self.wfile.flush()
                    finally:
                        CHAT_QUEUE_COND.acquire()
                    CHAT_QUEUE_COND.wait(timeout=3.0)

            t0 = time.perf_counter()
            tokens = 0
            for token in generate_stream(messages, system_prompt, max_new_tokens, temperature, top_p):
                tokens += 1
                line = f"data: {json.dumps({'token': token}, ensure_ascii=False)}\n\n".encode("utf-8")
                self.wfile.write(line)
                self.wfile.flush()
            elapsed = max(time.perf_counter() - t0, 1e-6)
            tps = tokens / elapsed
            done_payload = json.dumps({
                "done": True,
                "tokens": tokens,
                "elapsed": round(elapsed, 2),
                "tps": round(tps, 1),
            })
            self.wfile.write(f"data: {done_payload}\n\n".encode("utf-8"))
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            err = f"data: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\n".encode("utf-8")
            try:
                self.wfile.write(err)
                self.wfile.flush()
            except Exception:
                pass
        finally:
            with CHAT_QUEUE_COND:
                if ticket is not None and ticket in CHAT_WAITERS:
                    CHAT_WAITERS.remove(ticket)
                if acquired:
                    CHAT_ACTIVE_COUNT = max(0, CHAT_ACTIVE_COUNT - 1)
                CHAT_QUEUE_COND.notify_all()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=7860)
    parser.add_argument("--adapter", default=str(config.OUTPUT_DIR / "lora"))
    parser.add_argument("--no-adapter", action="store_true")
    parser.add_argument("--merged", default=None)
    parser.add_argument("--transformers", action="store_true", help="принудительно использовать transformers вместо GGUF")
    parser.add_argument("--rpc", default="", help="список RPC-воркеров через запятую (ip:port,ip2:port)")
    parser.add_argument("--no-tunnel", action="store_true", help="не поднимать Cloudflare Tunnel")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--vault-only", action="store_true", help="режим Только Хранилище и Админ-контроль (0%% нагрузки на GPU)")
    args = parser.parse_args()
    STATE["http_port"] = args.port
    STATE["vault_only"] = bool(args.vault_only)

    rpc_list = [w.strip() for w in args.rpc.split(",") if w.strip()] if args.rpc.strip() else read_workers()
    rpc_workers = ",".join(rpc_list)

    preferred_gguf = resolve_gguf_path("Qwen3-30B-A3B-Q4_K_M.gguf")
    start_gguf = preferred_gguf if preferred_gguf.exists() else DEFAULT_GGUF

    use_gguf = (
        not args.no_adapter
        and not args.merged
        and not args.transformers
        and LLAMA_SERVER.exists()
        and start_gguf.exists()
    )

    if use_gguf:
        STATE["backend"] = "llama"
        STATE["base_llama_port"] = args.port + 1
        STATE["llama_port"] = args.port + 1
        STATE["active_gguf"] = start_gguf.name
        STATE["mode"] = "gguf"
        if args.vault_only:
            STATE["pool_strategy"] = "Хранилище и Админ-контроль (0% GPU · генерация передана сети)"
            print("Запущен режим Хранилища и Админ-контроля (0% нагрузки на GPU). Генерация передана дежурным хостам сети.")
        else:
            msg = f"Запуск быстрого движка llama.cpp ({start_gguf.name})..."
            if rpc_workers:
                msg += f" + RPC: {rpc_workers}"
            print(msg)
            proc, llama_port = start_llama_server(start_gguf, args.port + 1, rpc_workers)
            STATE["llama_proc"] = proc
            STATE["llama_port"] = llama_port
            STATE["rpc_workers"] = rpc_list
        start_llama_watchdog()
    else:
        print("Загрузка модели в видеопамять (transformers)...")
        STATE["tokenizer"] = AutoTokenizer.from_pretrained(args.merged or config.BASE_MODEL)
        if args.merged:
            STATE["model"] = chat_utils.load_model(args.merged)
            STATE["mode"] = "merged"
        elif args.no_adapter:
            STATE["model"] = chat_utils.load_model(config.BASE_MODEL, None)
            STATE["mode"] = "base"
        else:
            STATE["model"] = chat_utils.load_model(config.BASE_MODEL, Path(args.adapter))
            STATE["mode"] = "lora"

    hub = WsWorkerHub(on_change=schedule_mesh_reload)
    STATE["tunnel_hub"] = hub

    if not args.no_tunnel and CLOUDFLARED.exists():
        cf = CloudflareTunnel(
            CLOUDFLARED,
            args.port,
            admin_seed=ADMIN_SEED,
            get_role_fn=lambda: "vault_only" if STATE.get("vault_only") else ("admin_host" if ADMIN_SEED else "host"),
        )
        cf.start()
        STATE["cf_tunnel"] = cf
        atexit.register(cf.stop)

    disc = DiscoveryResponder(
        udp_port=args.port + 4,
        get_info_fn=lambda: {
            "http_port": args.port,
            "public_url": STATE["cf_tunnel"].url if STATE.get("cf_tunnel") else "",
            "model": STATE.get("active_gguf", ""),
        },
    )
    disc.start()
    atexit.register(disc.stop)

    browser_host = "127.0.0.1" if args.host == "0.0.0.0" else args.host
    url = f"http://{browser_host}:{args.port}"
    print(f"Готово! Веб-чат запущен на {url} (WebSocket-туннель воркеров: /ws/worker; Ctrl+C для выхода)")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    server = ThreadingHTTPServer((args.host, args.port), ChatHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nОстановка сервера...")
        server.server_close()
        if STATE["llama_proc"] and STATE["llama_proc"].poll() is None:
            STATE["llama_proc"].terminate()


if __name__ == "__main__":
    main()
