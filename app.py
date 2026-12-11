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
import re
import secrets
import shutil
import socket
import subprocess
import sys

os.environ.setdefault("FOR_DISABLE_CONSOLE_CTRL_HANDLER", "1")
if os.name == "nt" and (sys.stdout is None or sys.stderr is None):
    _det_log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chat_logs")
    os.makedirs(_det_log_dir, exist_ok=True)
    _det_log = open(os.path.join(_det_log_dir, "murr_detached.log"), "a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = _det_log
    if sys.stderr is None:
        sys.stderr = _det_log
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

try:
    import torch
    from transformers import AutoTokenizer, TextIteratorStreamer
    import chat as chat_utils
except Exception:
    torch = None
    AutoTokenizer = None
    TextIteratorStreamer = None
    chat_utils = None

import config
import murr_admin
from mesh_tunnel import CloudflareTunnel, DiscoveryResponder, WsWorkerHub, get_host_direct_urls, publish_tunnel_beacon, MURR_BEACON_TOPIC

ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"
_WIN_SUBPROC_KWARGS = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}


def _resolve_bin(local_win: Path, local_unix: Path, fallback_name: str) -> Path:
    cand = local_win if os.name == "nt" else local_unix
    if cand.exists():
        return cand
    found = shutil.which(fallback_name)
    return Path(found) if found else cand


LLAMA_SERVER = _resolve_bin(
    ROOT / "tools" / "llama" / "llama-server.exe",
    ROOT / "tools" / "llama" / "llama-server",
    "llama-server",
)
CLOUDFLARED = _resolve_bin(
    ROOT / "tools" / "cloudflared.exe",
    ROOT / "tools" / "cloudflared",
    "cloudflared",
)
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
    else:
        try:
            for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    return round(kb / (1024 ** 2), 1)
        except Exception:
            pass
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
API_KEYS_JSON_FILE = CHAT_LOGS_DIR / "api_keys.json"
CHAT_LOG_LOCK = threading.Lock()

APP_VERSION = "1.4.0"
PC_VERSION = "1.4.0"
ANDROID_VERSION = "1.4.0"
ANDROID_VERSION_CODE = 4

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
            "id": str(payload.get("id") or f"fb_{secrets.token_hex(6)}"),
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


def _read_feedback_entries_unlocked() -> list[dict]:
    entries = []
    if not FEEDBACK_JSONL_FILE.exists():
        return entries
    try:
        for idx, ln in enumerate(FEEDBACK_JSONL_FILE.read_text(encoding="utf-8").splitlines()):
            ln = ln.strip()
            if not ln:
                continue
            try:
                obj = json.loads(ln)
                if isinstance(obj, dict):
                    if not obj.get("id"):
                        obj["id"] = f"fb_{idx}"
                    entries.append(obj)
            except Exception:
                pass
    except Exception:
        pass
    return entries


def _write_feedback_entries_unlocked(entries: list[dict]):
    CHAT_LOGS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = FEEDBACK_JSONL_FILE.with_suffix(".jsonl.tmp")
    lines = [json.dumps(e, ensure_ascii=False) for e in entries]
    tmp.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    tmp.replace(FEEDBACK_JSONL_FILE)


def reply_to_feedback(fb_id: str, reply_text: str) -> bool:
    fid = (fb_id or "").strip()
    txt = (reply_text or "").strip()[:4000]
    if not fid or not txt:
        return False
    with CHAT_LOG_LOCK:
        entries = _read_feedback_entries_unlocked()
        found = None
        for e in entries:
            if str(e.get("id")) == fid:
                e["admin_reply"] = txt
                e["admin_reply_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                e["reply_seen"] = False
                found = e
                break
        if not found:
            return False
        _write_feedback_entries_unlocked(entries)
        try:
            with open(FEEDBACK_TXT_FILE, "a", encoding="utf-8") as f:
                f.write(f"[ОТВЕТ АДМИНА {found['admin_reply_at']} -> @{found.get('username','гость')} ({fid})]\n{txt}\n{'-' * 60}\n")
        except Exception:
            pass
        return True


def load_user_feedback(username: str, mark_seen: bool = False) -> tuple[list[dict], int]:
    uname = (username or "").strip().lower()
    if not uname:
        return [], 0
    with CHAT_LOG_LOCK:
        entries = _read_feedback_entries_unlocked()
        mine = []
        unread = 0
        changed = False
        for e in entries:
            if str(e.get("username") or "").strip().lower() == uname:
                if e.get("admin_reply") and not e.get("reply_seen"):
                    if mark_seen:
                        e["reply_seen"] = True
                        changed = True
                    else:
                        unread += 1
                mine.append(e)
        if changed:
            _write_feedback_entries_unlocked(entries)
        mine.reverse()
        return mine[:50], unread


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

        fb_list = _read_feedback_entries_unlocked()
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


def _load_api_keys_unlocked() -> list[dict]:
    if not API_KEYS_JSON_FILE.exists():
        return []
    try:
        data = json.loads(API_KEYS_JSON_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_api_keys_unlocked(keys: list[dict]):
    CHAT_LOGS_DIR.mkdir(parents=True, exist_ok=True)
    API_KEYS_JSON_FILE.write_text(json.dumps(keys, ensure_ascii=False, indent=2), encoding="utf-8")


def list_user_api_keys(owner: str) -> list[dict]:
    o_low = (owner or "").strip().lower()
    if not o_low:
        return []
    with CHAT_LOG_LOCK:
        return [k for k in _load_api_keys_unlocked() if (k.get("owner") or "").strip().lower() == o_low]


def create_user_api_key(owner: str, label: str = "Мой API-ключ", rpm_limit: int = 20) -> tuple[bool, dict]:
    import secrets
    owner_clean = (owner or "").strip()
    if not owner_clean:
        return False, {"ok": False, "error": "Не авторизован"}
    lbl = (label or "Мой API-ключ").strip()[:48] or "Мой API-ключ"
    with CHAT_LOG_LOCK:
        keys = _load_api_keys_unlocked()
        mine = [k for k in keys if (k.get("owner") or "").strip().lower() == owner_clean.lower()]
        if len(mine) >= 5:
            return False, {"ok": False, "error": "Максимум 5 API-ключей на аккаунт. Удалите неиспользуемый."}
        rec = {
            "id": "k_" + secrets.token_hex(6),
            "key": "murr_sk_" + secrets.token_hex(16),
            "owner": owner_clean,
            "label": lbl,
            "rpm_limit": max(5, min(120, int(rpm_limit))),
            "requests_count": 0,
            "tokens_used": 0,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        keys.insert(0, rec)
        _save_api_keys_unlocked(keys)
        return True, {"ok": True, "api_key": rec}


def delete_user_api_key(owner: str, key_id: str, is_admin: bool = False) -> bool:
    kid = (key_id or "").strip()
    o_low = (owner or "").strip().lower()
    if not kid:
        return False
    with CHAT_LOG_LOCK:
        keys = _load_api_keys_unlocked()
        new_keys = []
        removed = False
        for k in keys:
            match_id = (k.get("id") == kid or k.get("key") == kid)
            match_owner = is_admin or ((k.get("owner") or "").strip().lower() == o_low)
            if match_id and match_owner:
                removed = True
                continue
            new_keys.append(k)
        if removed:
            _save_api_keys_unlocked(new_keys)
        return removed


def verify_api_key_from_request(handler) -> dict | None:
    auth = (handler.headers.get("Authorization") or "").strip()
    raw_key = ""
    if auth.lower().startswith("bearer "):
        raw_key = auth[7:].strip()
    if not raw_key:
        raw_key = (handler.headers.get("X-API-Key") or "").strip()
    if not raw_key or not raw_key.startswith("murr_sk_"):
        return None
    with CHAT_LOG_LOCK:
        for k in _load_api_keys_unlocked():
            if k.get("key") == raw_key:
                return dict(k)
    return None


def record_api_key_usage(raw_key: str, tokens: int):
    if not raw_key:
        return
    with CHAT_LOG_LOCK:
        keys = _load_api_keys_unlocked()
        changed = False
        for k in keys:
            if k.get("key") == raw_key:
                k["requests_count"] = int(k.get("requests_count") or 0) + 1
                k["tokens_used"] = int(k.get("tokens_used") or 0) + max(0, int(tokens))
                k["last_used_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                changed = True
                break
        if changed:
            _save_api_keys_unlocked(keys)


def check_key_rate_limit(raw_key: str, limit: int = 20, window_sec: float = 60.0) -> tuple[bool, int]:
    now = time.monotonic()
    bkey = ("openai_api", raw_key)
    with RATE_LIMIT_LOCK:
        arr = [t for t in RATE_BUCKETS.get(bkey, []) if (now - t) < window_sec]
        if len(arr) >= limit:
            wait_s = max(1, int(window_sec - (now - arr[0])))
            RATE_BUCKETS[bkey] = arr
            return False, wait_s
        arr.append(now)
        RATE_BUCKETS[bkey] = arr
        return True, 0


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


MODEL_DIRS = [
    p for p in [
        Path(os.environ["MURR_MODELS_DIR"]) if os.environ.get("MURR_MODELS_DIR") else None,
        ROOT / "models",
        config.OUTPUT_DIR,
        Path("E:/murr-ai-models") if os.name == "nt" else None,
        Path("D:/murr-ai-models") if os.name == "nt" else None,
    ] if p is not None
]


def list_gguf_models():
    names = set()
    for d in MODEL_DIRS:
        if d.exists():
            for p in d.glob("*.gguf"):
                if "mmproj" in p.name.lower() or "imatrix" in p.name.lower():
                    continue
                names.add(p.name)
    return sorted(names)


def find_mmproj_for_model(gguf_path: Path) -> Path | None:
    """Находит совместимый mmproj-файл зрения для мультимодальных моделей (Qwen4-35B-A3B)."""
    if "qwen4" not in gguf_path.name.lower():
        return None
    for d in MODEL_DIRS:
        if not d.exists():
            continue
        for pat in ("*qwen4*mmproj*.gguf", "*mmproj*.gguf"):
            matches = sorted(d.glob(pat))
            if matches:
                return matches[0]
    return None


def run_web_search(query: str, max_results: int = 5) -> list[dict]:
    """Бесплатный веб-поиск через ddgs (с фолбэком на Wikipedia API)."""
    q = (query or "").strip()
    if not q:
        return []
    results = []
    try:
        from ddgs import DDGS
        with DDGS() as ddgs:
            for r in ddgs.text(q, max_results=max_results):
                title = str(r.get("title") or "").strip()
                url = str(r.get("href") or r.get("url") or "").strip()
                if url and not url.startswith(("http://", "https://")):
                    url = ""
                body = str(r.get("body") or r.get("snippet") or "").strip()
                if title or body:
                    results.append({"title": title or url, "url": url, "snippet": body[:350]})
    except Exception:
        pass
    if not results:
        try:
            import re as _re
            import urllib.parse as _up
            import urllib.request as _ur
            api_u = f"https://ru.wikipedia.org/w/api.php?action=query&list=search&srsearch={_up.quote(q)}&utf8=&format=json&srlimit={max_results}"
            req = _ur.Request(api_u, headers={"User-Agent": "murr-ai/1.3"})
            with _ur.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            for item in (data.get("query") or {}).get("search", [])[:max_results]:
                t = item.get("title", "")
                sn = _re.sub(r"<[^>]+>", "", item.get("snippet", ""))
                results.append({
                    "title": t,
                    "url": f"https://ru.wikipedia.org/wiki/{_up.quote(t.replace(' ', '_'))}",
                    "snippet": sn[:350],
                })
        except Exception:
            pass
    return results[:max_results]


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


def _get_host_gpu_info() -> tuple[str, int]:
    """Возвращает (название GPU, суммарный VRAM всех GPU в МБ) через torch или nvidia-smi."""
    if torch is not None and torch.cuda.is_available():
        try:
            cnt = torch.cuda.device_count()
            if cnt > 0:
                first_name = torch.cuda.get_device_properties(0).name
                total_mb = sum(
                    int(torch.cuda.get_device_properties(i).total_memory // (1024 * 1024))
                    for i in range(cnt)
                )
                label = f"{cnt}x {first_name}" if cnt > 1 else first_name
                return label, total_mb
        except Exception:
            pass
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            timeout=3,
            stderr=subprocess.DEVNULL,
            **_WIN_SUBPROC_KWARGS,
        ).decode("utf-8", errors="replace").strip().splitlines()
        names = []
        total_mb = 0
        for line in out:
            if "," in line:
                gname, gmem = line.split(",", 1)
                names.append(gname.strip())
                total_mb += int(float(gmem.strip()))
        if names:
            label = f"{len(names)}x {names[0]}" if len(names) > 1 else names[0]
            return label, total_mb
    except Exception:
        pass
    return "CPU", 0


def get_pool_stats(workers: list[dict]) -> dict:
    """Считает точный суммарный пул памяти (VRAM + ОЗУ) главного узла и всех уникальных онлайн-воркеров."""
    host_gpu, host_vram_mb = _get_host_gpu_info()
    host_ram_mb = int(round(get_host_ram_gb() * 1024))
    my_hostname = (os.environ.get("COMPUTERNAME") or socket.gethostname() or "").strip().lower()

    vram_mb = 0 if STATE.get("vault_only") else host_vram_mb
    ram_mb = 0 if STATE.get("vault_only") else host_ram_mb
    online_count = 1  # host node
    ext_workers = 0
    admin_nodes = 1 if ADMIN_SEED else 0
    standby_hosts = 0
    fast_vram_workers = 0
    seen_keys = set()
    for w in workers:
        if not w.get("online"):
            continue
        w_name = str(w.get("name") or "").strip()
        w_host = str(w.get("hostname") or "").strip().lower()
        dedup_key = (w_name.lower() or str(w.get("addr") or "").lower())
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        # Не задваиваем этот же ПК, если на главном хосте одновременно открыто ПК-приложение
        is_same_host = bool(my_hostname and (
            w_host == my_hostname
            or (w_name and w_name.lower().startswith(my_hostname + " ("))
        ))
        if is_same_host:
            continue

        online_count += 1
        ext_workers += 1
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
        "workers_online": ext_workers,
        "admin_nodes": admin_nodes,
        "standby_hosts": standby_hosts,
        "fast_vram_workers": fast_vram_workers,
        "strategy": STATE.get("pool_strategy", ""),
        "host_gpu": "Хранилище (0% GPU)" if STATE.get("vault_only") else host_gpu,
        "host_vram_mb": 0 if STATE.get("vault_only") else host_vram_mb,
        "host_ram_mb": 0 if STATE.get("vault_only") else host_ram_mb,
    }


def compute_tensor_split(workers_meta: list[dict]) -> str:
    """Строит --tensor-split (ПК VRAM + выделенная RAM каждого воркера)."""
    if not workers_meta or not any(w.get("ram_mb", 0) > 0 for w in workers_meta):
        return ""
    pc_vram_mb = 4500
    _, total_mb = _get_host_gpu_info()
    if total_mb > 0:
        pc_vram_mb = max(1024, int(total_mb * 0.75))
    parts = [str(pc_vram_mb)]
    for w in workers_meta:
        parts.append(str(max(256, int(w.get("ram_mb") or 2048))))
    return ",".join(parts)


def model_fits_locally(gguf_path: Path) -> bool:
    """Проверяет, помещается ли модель целиком на этом узле (VRAM + ОЗУ с учётом mmap)."""
    if not gguf_path.exists():
        return True
    size_gb = gguf_path.stat().st_size / (1024 ** 3)
    _, host_vram_mb = _get_host_gpu_info()
    vram_gb = host_vram_mb / 1024.0
    ram_gb = get_host_ram_gb()
    return size_gb <= max(ram_gb * 0.90, vram_gb * 0.92 + ram_gb * 0.80)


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


def _query_free_vram_mb() -> int:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            timeout=3,
            stderr=subprocess.DEVNULL,
            **_WIN_SUBPROC_KWARGS,
        ).decode("utf-8", errors="replace").strip().splitlines()
        total = sum(int(float(line.strip())) for line in out if line.strip())
        if total > 0:
            return total
    except Exception:
        pass
    return 0


def start_llama_server(gguf_path: Path, port: int, rpc_workers: str = "", tensor_split: str = "", cpu_moe_layers: int = 38):
    """Запускает llama-server с оптимальными флагами скорости и ограничением по % свободных ресурсов (VRAM/RAM/CPU)."""
    global MAX_PARALLEL_SLOTS
    res_pct = max(30, min(100, int(STATE.get("resource_pct", 70))))
    size_gb = gguf_path.stat().st_size / (1024 ** 3) if gguf_path.exists() else 0.0
    is_large_moe = ("a3b" in gguf_path.name.lower() or "moe" in gguf_path.name.lower()) and size_gb > 5.0
    phys_cores = max(4, (os.cpu_count() or 12) // 2)
    if res_pct < 100:
        gen_threads = max(2, int(round(phys_cores * (res_pct / 100.0))))
        batch_threads = max(gen_threads, min(phys_cores, int(round(phys_cores * min(1.0, (res_pct + 10) / 100.0)))))
    else:
        gen_threads = max(4, phys_cores - 2) if is_large_moe else phys_cores
        batch_threads = phys_cores

    slots = compute_dynamic_slots()
    free_vram_mb = _query_free_vram_mb()
    if not rpc_workers and free_vram_mb > 0 and (
        (res_pct <= 75 and free_vram_mb <= 7000)
        or (is_large_moe and free_vram_mb <= 34000)
    ):
        slots = min(slots, 2)
        ctx_per_slot = 24576 if free_vram_mb >= 26000 else 12288
    else:
        ctx_per_slot = 24576 if free_vram_mb >= 26000 else 12288
    MAX_PARALLEL_SLOTS = slots
    ctx_total = slots * ctx_per_slot

    # Ограничиваем расход VRAM до res_pct% от суммарной свободной видеопамяти (GTX 6GB, T4 16GB, 2xT4 30GB, L4/A100)
    is_qwen4 = "qwen4" in gguf_path.name.lower()
    mmproj_path = find_mmproj_for_model(gguf_path)
    STATE["vision_enabled"] = bool(mmproj_path)
    total_moe_layers = 40 if is_qwen4 else 48
    if free_vram_mb <= 0 and not rpc_workers:
        cpu_moe_layers = 0
    elif is_large_moe and free_vram_mb > 0 and not rpc_workers:
        safe_frac = min(0.92, res_pct / 100.0)
        target_vram_mb = int(free_vram_mb * safe_frac)
        mm_overhead = 950 if mmproj_path else 0
        kv_overhead_mb = ((2400 if is_qwen4 else 1850) if ctx_total <= 49152 else (3400 if is_qwen4 else 2800)) + mm_overhead
        # Не-MoE веса (attention, embeddings, lm_head ~18% файла) всегда остаются в VRAM
        non_moe_mb = int(size_gb * 1024.0 * 0.18)
        # Оценка веса одного MoE-слоя (для Qwen3 IQ2_M ~176МБ, Qwen4 IQ2_XXS ~445МБ, IQ3_M ~550МБ, Q4_K_M ~720МБ)
        est_layer_mb = max(150, int((size_gb * 1024.0 * 0.82) / max(1, total_moe_layers)))
        if free_vram_mb <= 7000 and is_qwen4:
            est_layer_mb = max(est_layer_mb, 400)
        avail_for_moe = max(0, target_vram_mb - kv_overhead_mb - non_moe_mb)
        gpu_moe_layers = max(0, int(avail_for_moe // est_layer_mb))
        cpu_moe_layers = min(total_moe_layers, max(0, total_moe_layers - gpu_moe_layers))

    ngl_val = "0" if (free_vram_mb <= 0 and not rpc_workers) else "99"
    batch_sz = "2048" if free_vram_mb >= 12000 else "1024"
    ubatch_sz = "1024" if free_vram_mb >= 12000 else "512"
    cmd = [
        str(LLAMA_SERVER),
        "-m", str(gguf_path),
        "--host", "127.0.0.1",
        "--port", str(port),
        "-ngl", ngl_val,
        "-c", str(ctx_total),
        "-fa", "on",
        "-ctk", "q8_0",
        "-ctv", "q8_0",
        "--jinja",
        "--reasoning-format", "deepseek",
        "--cache-reuse", "256",
        "-t", str(gen_threads),
        "-tb", str(batch_threads),
        "-b", batch_sz,
        "-ub", ubatch_sz,
        "-np", str(slots),
        "--cont-batching",
    ]
    if mmproj_path:
        cmd.extend(["--mmproj", str(mmproj_path)])
    if not is_large_moe:
        cmd.extend(["--spec-type", "ngram-simple"])
    if is_large_moe and cpu_moe_layers > 0:
        cmd.extend(["--n-cpu-moe", str(cpu_moe_layers)])
    if rpc_workers:
        cmd.extend(["--rpc", rpc_workers])
    if tensor_split and rpc_workers:
        cmd.extend(["--tensor-split", tensor_split])
    log_dir = ROOT / "tools" / "llama"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = open(log_dir / "server.log", "wb")
    proc_env = os.environ.copy()
    if os.name != "nt":
        lib_dir = str(LLAMA_SERVER.parent)
        cur_ld = proc_env.get("LD_LIBRARY_PATH", "")
        proc_env["LD_LIBRARY_PATH"] = f"{lib_dir}:{cur_ld}" if cur_ld else lib_dir
    proc = subprocess.Popen(
        cmd,
        stdout=log_file,
        stderr=log_file,
        env=proc_env,
        **_WIN_SUBPROC_KWARGS,
    )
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


WEB_SEARCH_TOOL = [{
    "type": "function",
    "function": {
        "name": "web_search",
        "description": (
            "Поиск актуальной информации в интернете. Вызывай ТОЛЬКО если нужны свежие новости, "
            "курсы валют, погода, недавние события, актуальные цены/факты или пользователь прямо просит найти/погуглить. "
            "НЕ вызывай для обычного общения, написания кода, перевода, математики или общих знаний."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Короткий точный поисковый запрос"}
            },
            "required": ["query"],
        },
    },
}]


def _llama_sse_request(req_body: dict):
    """Открывает потоковый запрос к llama-server /v1/chat/completions с автовосстановлением."""
    body = json.dumps(req_body, ensure_ascii=False).encode("utf-8")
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
    return conn, resp


_THINK_CASUAL_RE = re.compile(
    r"^\s*(привет|хай|ку|здравствуй|здарова|добрый\s+\w+|доброе\s+утро|как\s+дела|чё\s+как|че\s+как|"
    r"что\s+нового|что\s+делаешь|ты\s+тут|кто\s+ты|ок|окей|ладно|понял|спасибо|спс|благодарю|пока|"
    r"спокойной\s+ночи|тест|test|hi|hello|hey|ok|thanks|thx)[\s!?.😊😁👍❤️]*$",
    re.IGNORECASE,
)

_THINK_COMPLEX_RE = re.compile(
    r"(```|traceback|exception|error:|syntaxerror|typeerror|\bdef\s+\w+|\bclass\s+\w+|\bselect\s+.+\bfrom\b|"
    r"[=^√∫∑]|>=|<=|!=|"
    r"напиши\s+(код|скрипт|функци|программ|алгоритм|бот|парсер|сайт|приложен)|"
    r"исправ|дебаг|отлад|ошибк|баг|почему\s+не\s+работает|рефактор|оптимизир|"
    r"реши|задач|уравнен|посчитай|вычисл|докаж|формул|интеграл|производн|матриц|вероятност|"
    r"логик|загадк|головоломк|сравни|проанализир|анализ|архитектур|спроектир|пошагов|"
    r"стратеги|объясни\s+подробно|как\s+устроен|в\s+ч[её]м\s+разница|подумай|разбери|рассуждай|"
    r"python|kotlin|javascript|typescript|c\+\+|rust|golang|sql|docker|linux|cuda|pytorch)",
    re.IGNORECASE,
)


def _should_enable_thinking(messages: list, think_mode: str = "auto") -> bool:
    """Решает, включать ли режим размышлений (<think>): on / off / auto."""
    mode = (think_mode or "auto").strip().lower()
    if mode in ("on", "true", "1", "always"):
        return True
    if mode in ("off", "false", "0", "never"):
        return False
    if not messages:
        return False
    last_text = ""
    for m in reversed(messages):
        if isinstance(m, dict) and m.get("role") == "user":
            c = m.get("content", "")
            if isinstance(c, list):
                last_text = " ".join(
                    str(p.get("text") or "") for p in c if isinstance(p, dict) and p.get("type") == "text"
                ).strip()
            else:
                last_text = str(c or "").strip()
            break
    # Отрезаем служебный хвост вложенных файлов
    clean = last_text.split("📎 Файл:")[0].strip()
    if not clean:
        return False
    if _THINK_CASUAL_RE.match(clean):
        return False
    if _THINK_COMPLEX_RE.search(clean):
        return True
    if len(clean) >= 160 or clean.count("\n") >= 2 or clean.count("?") >= 2:
        return True
    # Если прикреплён файл (код/документ) и текст не пустой — полезно подумать
    if "📎 Файл:" in last_text and len(last_text) > 250:
        return True
    return False


def _stream_sse_response(resp, event_cb=None, collect_tools: bool = False):
    """Читает SSE-поток llama-server, разделяя reasoning_content / <think> и финальные токены ответа."""
    tool_calls_acc = {}
    think_started = False
    think_done = False
    think_t0 = 0.0
    in_inline_think = False
    inline_buf = ""

    def emit_think(chunk_txt: str):
        nonlocal think_started, think_t0
        if not chunk_txt:
            return
        if not think_started:
            think_started = True
            think_t0 = time.perf_counter()
            if event_cb:
                event_cb({"thinking_start": True})
        if event_cb:
            event_cb({"thinking": chunk_txt})

    def finish_think():
        nonlocal think_done
        if think_started and not think_done:
            think_done = True
            sec = round(max(0.1, time.perf_counter() - think_t0), 1)
            if event_cb:
                event_cb({"thinking_done": True, "thinking_sec": sec})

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
        if collect_tools:
            tcs = delta.get("tool_calls")
            if isinstance(tcs, list):
                for tc in tcs:
                    idx = int(tc.get("index", 0))
                    entry = tool_calls_acc.setdefault(idx, {
                        "id": tc.get("id") or f"call_{idx}",
                        "type": "function",
                        "function": {"name": "", "arguments": ""},
                    })
                    if tc.get("id"):
                        entry["id"] = tc["id"]
                    fn = tc.get("function") or {}
                    if fn.get("name"):
                        entry["function"]["name"] += str(fn["name"])
                    if fn.get("arguments"):
                        entry["function"]["arguments"] += str(fn["arguments"])
        rtok = delta.get("reasoning_content")
        if rtok:
            emit_think(str(rtok))
        token = delta.get("content")
        if token:
            s = str(token)
            # Фолбэк-парсер на случай, если модель выдала сырые <think>...</think> прямо в content
            if in_inline_think or "<think>" in s or (inline_buf and not think_done):
                inline_buf += s
                while inline_buf:
                    if not in_inline_think:
                        pos = inline_buf.find("<think>")
                        if pos >= 0:
                            before = inline_buf[:pos]
                            if before:
                                finish_think()
                                yield ("token", before)
                            inline_buf = inline_buf[pos + 7:]
                            in_inline_think = True
                        else:
                            finish_think()
                            yield ("token", inline_buf)
                            inline_buf = ""
                    else:
                        end_pos = inline_buf.find("</think>")
                        if end_pos >= 0:
                            emit_think(inline_buf[:end_pos])
                            finish_think()
                            inline_buf = inline_buf[end_pos + 8:].lstrip("\n")
                            in_inline_think = False
                        else:
                            # Держим последние 8 символов в буфере, чтобы не разорвать </think>
                            if len(inline_buf) > 8:
                                emit_think(inline_buf[:-8])
                                inline_buf = inline_buf[-8:]
                            break
            else:
                finish_think()
                yield ("token", s)

    if inline_buf:
        if in_inline_think:
            emit_think(inline_buf)
        else:
            finish_think()
            yield ("token", inline_buf)
    finish_think()
    if collect_tools and tool_calls_acc:
        yield ("tools", tool_calls_acc)


def stream_from_llama(messages, system_prompt, max_new_tokens, temperature, top_p, event_cb=None, allow_auto_search=False, think_mode="auto"):
    """Стримит ответ из llama-server через /v1/chat/completions (авто-поиск + умные размышления)."""
    full_messages = []
    has_image = any(
        isinstance(m.get("content"), list) and any(isinstance(p, dict) and p.get("type") == "image_url" for p in m["content"])
        for m in messages[-12:]
        if isinstance(m, dict)
    )
    use_tools = bool(allow_auto_search and not has_image)
    want_think = _should_enable_thinking(messages, think_mode)
    sys_final = system_prompt or ""
    if use_tools:
        hint = f"[Сегодня {time.strftime('%Y-%m-%d')}. У тебя есть инструмент web_search: используй его ТОЛЬКО когда нужны свежие данные из интернета или пользователь просит найти/погуглить. Для обычных вопросов и кода отвечай сразу сам.]"
        sys_final = (sys_final + "\n\n" + hint).strip() if sys_final else hint
    if sys_final:
        full_messages.append({"role": "system", "content": sys_final})
    full_messages.extend(messages[-12:])

    eff_max_tokens = max(max_new_tokens, 2048) if want_think else (max(max_new_tokens, 256) if use_tools else max_new_tokens)
    req_body = {
        "messages": full_messages,
        "max_tokens": eff_max_tokens,
        "temperature": max(temperature, 0.01),
        "top_p": top_p,
        "min_p": 0.05,
        "repeat_penalty": 1.08,
        "stream": True,
        "chat_template_kwargs": {"enable_thinking": want_think},
        "reasoning_budget": 1536 if want_think else 0,
    }
    if use_tools:
        req_body["tools"] = WEB_SEARCH_TOOL
        req_body["tool_choice"] = "auto"

    conn, resp = _llama_sse_request(req_body)
    tool_calls_acc = {}
    try:
        if resp.status == 503:
            resp.read()
            raise RuntimeError("Модель сейчас загружается на устройства меш-сети, повторите через несколько секунд.")
        if resp.status != 200:
            err_body = resp.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"llama-server HTTP {resp.status}: {err_body[:200]}")
        for kind, val in _stream_sse_response(resp, event_cb=event_cb, collect_tools=True):
            if kind == "token":
                yield val
            elif kind == "tools":
                tool_calls_acc = val
    finally:
        conn.close()

    if not tool_calls_acc:
        return

    # Модель сама решила вызвать web_search! Выполняем поиск и формируем чистый финальный проход без повторных tool_calls
    calls_list = [tool_calls_acc[k] for k in sorted(tool_calls_acc.keys())]
    search_blocks = []
    for tc in calls_list:
        fn_name = tc["function"]["name"].strip()
        raw_args = tc["function"]["arguments"].strip()
        query = ""
        try:
            parsed = json.loads(raw_args) if raw_args else {}
            query = str(parsed.get("query") or "").strip()
        except Exception:
            query = raw_args.strip('"{} ')
        if fn_name == "web_search" and query:
            if event_cb:
                event_cb({"status": f"🔍 Ищу в интернете: {query}"})
            sources = run_web_search(query, max_results=5)
            if sources and event_cb:
                event_cb({"sources": [{"title": s["title"], "url": s["url"]} for s in sources]})
            if sources:
                search_blocks.append(
                    f"Свежие результаты поиска ({time.strftime('%Y-%m-%d')}) по запросу «{query}»:\n"
                    + "\n".join(f"{i}. {s['title']} ({s['url']})\n   {s['snippet']}" for i, s in enumerate(sources, 1))
                )
            else:
                search_blocks.append(f"По запросу «{query}» ничего не найдено.")

    final_sys = (system_prompt or "").strip()
    if search_blocks:
        extra_ctx = (
            "\n\n".join(search_blocks)
            + "\n\nДай сразу готовый, понятный ответ пользователю на чистом русском языке, опираясь на эти данные. "
            + "Никаких тегов <tool_call> и повторных поисков не пиши."
        )
        final_sys = (final_sys + "\n\n" + extra_ctx).strip() if final_sys else extra_ctx

    final_messages = []
    if final_sys:
        final_messages.append({"role": "system", "content": final_sys})
    final_messages.extend(messages[-12:])

    req_body2 = {
        "messages": final_messages,
        "max_tokens": max(max_new_tokens, 2048) if want_think else max_new_tokens,
        "temperature": max(temperature, 0.01),
        "top_p": top_p,
        "min_p": 0.05,
        "repeat_penalty": 1.08,
        "stream": True,
        "chat_template_kwargs": {"enable_thinking": want_think},
        "reasoning_budget": 1024 if want_think else 0,
    }
    conn2, resp2 = _llama_sse_request(req_body2)
    try:
        if resp2.status != 200:
            err_body = resp2.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"llama-server HTTP {resp2.status}: {err_body[:200]}")
        for kind, val in _stream_sse_response(resp2, event_cb=event_cb, collect_tools=False):
            if kind == "token":
                yield val
    finally:
        conn2.close()


def generate_stream(messages, system_prompt, max_new_tokens, temperature, top_p, event_cb=None, allow_auto_search=False, think_mode="auto"):
    """Генерирует ответ по токенам через активный бэкенд."""
    if STATE["backend"] == "llama":
        yield from stream_from_llama(
            messages, system_prompt, max_new_tokens, temperature, top_p,
            event_cb=event_cb, allow_auto_search=allow_auto_search, think_mode=think_mode,
        )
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

    def _send_json(self, status, data, cors: bool = False):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if cors or self.path.startswith("/v1/"):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type, X-API-Key")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type, X-API-Key, X-Murr-Auth, X-Murr-Admin-Key")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()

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
                self.send_response(302)
                self.send_header("Location", "https://github.com/MurrDevOps/murr-ai/releases/latest/download/MeshWorker.apk")
                self.end_headers()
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
                self.send_response(302)
                self.send_header("Location", "https://github.com/MurrDevOps/murr-ai/releases/latest/download/murr-AI.exe")
                self.end_headers()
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
            gpu, _ = _get_host_gpu_info()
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

        if self.path == "/api/keys":
            uname = auth_from_request(self)
            if not uname:
                self._send_json(401, {"ok": False, "error": "Войдите в аккаунт для управления API-ключами"})
                return
            self._send_json(200, {"ok": True, "keys": list_user_api_keys(uname)})
            return

        if self.path in ("/v1/models", "/v1/models/"):
            key_rec = verify_api_key_from_request(self)
            if not key_rec and not is_admin_request(self):
                self._send_json(401, {"error": {"message": "Invalid or missing API key. Pass Authorization: Bearer murr_sk_...", "type": "invalid_request_error", "code": "invalid_api_key"}})
                return
            now_ts = int(time.time())
            active_m = STATE.get("active_gguf") or "Qwen3-30B-A3B-Q4_K_M.gguf"
            models_data = [
                {"id": "murr-ai", "object": "model", "created": now_ts, "owned_by": "murr-ai"},
                {"id": active_m, "object": "model", "created": now_ts, "owned_by": "murr-ai"},
            ]
            self._send_json(200, {"object": "list", "data": models_data})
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

        if self.path.startswith("/api/feedback/my"):
            uname = auth_from_request(self)
            if not uname:
                self._send_json(200, {"items": [], "unread_replies": 0})
                return
            mark_seen = "mark_seen=1" in self.path
            items, unread = load_user_feedback(uname, mark_seen=mark_seen)
            self._send_json(200, {"items": items, "unread_replies": unread})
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

        if self.path == "/api/admin/feedback/reply":
            if not is_admin_request(self):
                self._send_json(403, {"error": "Доступ запрещён: нужен ключ администратора сети"})
                return
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception:
                payload = {}
            fb_id = str(payload.get("id") or "").strip()
            reply_txt = str(payload.get("reply") or "").strip()
            ok = reply_to_feedback(fb_id, reply_txt)
            self._send_json(200 if ok else 400, {"ok": ok, "overview": load_admin_overview()})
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

        if self.path == "/api/keys/create":
            uname = auth_from_request(self)
            if not uname:
                self._send_json(401, {"ok": False, "error": "Войдите в аккаунт для создания API-ключа"})
                return
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8")) if length > 0 else {}
            except Exception:
                payload = {}
            ok, res = create_user_api_key(uname, label=str(payload.get("label") or "Мой API-ключ"))
            self._send_json(200 if ok else 400, res)
            return

        if self.path == "/api/keys/delete":
            uname = auth_from_request(self)
            is_adm = is_admin_request(self)
            if not uname and not is_adm:
                self._send_json(401, {"ok": False, "error": "Не авторизован"})
                return
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8")) if length > 0 else {}
            except Exception:
                payload = {}
            kid = str(payload.get("id") or payload.get("key") or "").strip()
            deleted = delete_user_api_key(uname, kid, is_admin=is_adm)
            self._send_json(200, {"ok": deleted, "keys": list_user_api_keys(uname) if uname else []})
            return

        if self.path in ("/v1/chat/completions", "/v1/chat/completions/"):
            self._handle_openai_chat_completions()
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
        temperature = float(payload.get("temperature", 0.6))
        top_p = float(payload.get("top_p", 0.9))
        use_web_search = bool(payload.get("web_search", False))
        raw_think = payload.get("think_mode")
        if raw_think is None and "thinking" in payload:
            raw_think = "on" if payload.get("thinking") else "off"
        think_mode = str(raw_think or "auto").strip().lower()

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()

        if use_web_search and messages:
            last_content = messages[-1].get("content", "")
            if isinstance(last_content, list):
                q_text = " ".join(str(p.get("text") or "") for p in last_content if isinstance(p, dict) and p.get("type") == "text").strip()
            else:
                q_text = str(last_content or "").strip()
            # Отрезаем прикреплённые файлы от поискового запроса
            q_text = q_text.split("📎 Файл:")[0].strip()[:220]
            if q_text:
                st_evt = json.dumps({"status": "🔍 Ищу в интернете..."}, ensure_ascii=False)
                self.wfile.write(f"data: {st_evt}\n\n".encode("utf-8"))
                self.wfile.flush()
                sources = run_web_search(q_text, max_results=5)
                if sources:
                    src_evt = json.dumps({"sources": [{"title": s["title"], "url": s["url"]} for s in sources]}, ensure_ascii=False)
                    self.wfile.write(f"data: {src_evt}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    ctx_lines = [f"[Сегодняшняя дата: {time.strftime('%Y-%m-%d')}. Свежие результаты поиска из интернета по запросу «{q_text}»:]"]
                    for idx, s in enumerate(sources, 1):
                        ctx_lines.append(f"{idx}. {s['title']} ({s['url']})\n   {s['snippet']}")
                    ctx_lines.append("Опирайся на эти актуальные данные при ответе. Отвечай на чистом русском языке, без случайных английских вставок.")
                    system_prompt = (system_prompt + "\n\n" if system_prompt else "") + "\n".join(ctx_lines)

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
            def _emit_sse(obj):
                self.wfile.write(f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.flush()
            for token in generate_stream(
                messages, system_prompt, max_new_tokens, temperature, top_p,
                event_cb=_emit_sse, allow_auto_search=(not use_web_search), think_mode=think_mode,
            ):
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

    def _handle_openai_chat_completions(self):
        import secrets
        key_rec = verify_api_key_from_request(self)
        if not key_rec:
            self._send_json(401, {
                "error": {
                    "message": "Invalid or missing API key. Create one in murr AI Settings and pass Authorization: Bearer murr_sk_...",
                    "type": "invalid_request_error",
                    "code": "invalid_api_key",
                }
            })
            return

        raw_key = key_rec["key"]
        rpm = int(key_rec.get("rpm_limit") or 20)
        ok_rl, wait_s = check_key_rate_limit(raw_key, limit=rpm, window_sec=60.0)
        if not ok_rl:
            self._send_json(429, {
                "error": {
                    "message": f"Rate limit exceeded ({rpm} req/min). Retry after {wait_s}s.",
                    "type": "rate_limit_error",
                    "code": "rate_limit_exceeded",
                }
            })
            return

        length = int(self.headers.get("Content-Length", 0))
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception as e:
            self._send_json(400, {"error": {"message": f"Invalid JSON: {e}", "type": "invalid_request_error"}})
            return

        raw_messages = payload.get("messages")
        if not isinstance(raw_messages, list) or not raw_messages:
            self._send_json(400, {"error": {"message": "'messages' must be a non-empty list", "type": "invalid_request_error"}})
            return

        sys_parts = []
        chat_msgs = []
        for m in raw_messages:
            if not isinstance(m, dict):
                continue
            role = str(m.get("role") or "user").strip()
            content = m.get("content", "")
            if isinstance(content, list):
                content = "\n".join(str(p.get("text") or "") for p in content if isinstance(p, dict) and p.get("type") == "text")
            content = str(content or "")
            if role == "system":
                if content.strip():
                    sys_parts.append(content.strip())
            else:
                chat_msgs.append({"role": role, "content": content})

        system_prompt = "\n\n".join(sys_parts) if sys_parts else config.SYSTEM_PROMPT.strip()
        max_tokens = int(payload.get("max_completion_tokens") or payload.get("max_tokens") or 1024)
        max_tokens = max(1, min(4096, max_tokens))
        temperature = float(payload.get("temperature", 0.7))
        top_p = float(payload.get("top_p", 0.9))
        want_stream = bool(payload.get("stream", False))
        req_model = str(payload.get("model") or "murr-ai")
        cmpl_id = "chatcmpl-" + secrets.token_hex(12)
        created_ts = int(time.time())

        if STATE.get("vault_only"):
            self._send_json(503, {"error": {"message": "Primary host is in Vault-Only (0% GPU) mode.", "type": "server_error"}})
            return

        global CHAT_ACTIVE_COUNT, _CHAT_TICKET_SEQ
        ticket = None
        acquired = False
        try:
            with CHAT_QUEUE_COND:
                _CHAT_TICKET_SEQ += 1
                ticket = _CHAT_TICKET_SEQ
                CHAT_WAITERS.append(ticket)
                while True:
                    pos = CHAT_WAITERS.index(ticket)
                    if pos == 0 and CHAT_ACTIVE_COUNT < MAX_PARALLEL_SLOTS:
                        CHAT_WAITERS.pop(0)
                        CHAT_ACTIVE_COUNT += 1
                        acquired = True
                        CHAT_QUEUE_COND.notify_all()
                        break
                    CHAT_QUEUE_COND.wait(timeout=2.0)

            if STATE.get("backend") == "llama":
                ensure_llama_alive()
                # Прямой проброс нативного OpenAI-запроса в llama-server (полная поддержка tools / tool_calls / OpenCode / Cursor)
                fwd_payload = dict(payload)
                for drop_k in ("max_completion_tokens", "store", "service_tier", "prompt_cache_key", "metadata", "reasoning"):
                    fwd_payload.pop(drop_k, None)
                fwd_payload["max_tokens"] = max_tokens
                fwd_payload["stream"] = want_stream
                fwd_payload["cache_prompt"] = True
                fwd_payload.setdefault("temperature", temperature)
                fwd_payload.setdefault("top_p", top_p)
                # Для агентских IDE (OpenCode/Cursor/Cline) отключаем длинные скрытые размышления по умолчанию,
                # если клиент сам не попросил reasoning_effort / enable_thinking — иначе каждый tool_call тормозит в 5-10 раз
                if "reasoning_effort" not in fwd_payload and "chat_template_kwargs" not in fwd_payload and "reasoning_budget" not in fwd_payload:
                    fwd_payload["chat_template_kwargs"] = {"enable_thinking": False}
                    fwd_payload["reasoning_budget"] = 0
                fwd_bytes = json.dumps(fwd_payload, ensure_ascii=False).encode("utf-8")
                api_t0 = time.perf_counter()
                print(f"[API] /v1/chat/completions model={req_model} msgs={len(raw_messages)} bytes={len(fwd_bytes)} stream={want_stream}", flush=True)

                conn = http.client.HTTPConnection("127.0.0.1", STATE["llama_port"], timeout=300)
                try:
                    conn.request(
                        "POST",
                        "/v1/chat/completions",
                        body=fwd_bytes,
                        headers={"Content-Type": "application/json"},
                    )
                    resp = conn.getresponse()
                    if resp.status != 200:
                        err_raw = resp.read().decode("utf-8", errors="replace")
                        print(f"[API] Upstream HTTP {resp.status}: {err_raw[:300]}", flush=True)
                        try:
                            err_obj = json.loads(err_raw)
                        except Exception:
                            err_obj = {"error": {"message": err_raw or f"Upstream HTTP {resp.status}", "type": "server_error"}}
                        self._send_json(resp.status, err_obj)
                        return

                    if want_stream:
                        self.send_response(200)
                        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                        self.send_header("Cache-Control", "no-cache")
                        self.send_header("X-Accel-Buffering", "no")
                        self.send_header("Access-Control-Allow-Origin", "*")
                        self.end_headers()
                        # Сразу отправляем keepalive-комментарий, чтобы Cloudflare/OpenCode не рвали соединение на долгом prefill
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                        if conn.sock is not None:
                            conn.sock.settimeout(8.0)
                        tokens = 0
                        usage_tokens = 0
                        while True:
                            try:
                                raw_line = resp.readline()
                            except socket.timeout:
                                # Промпт ещё обрабатывается на GPU — держим туннель Cloudflare живым
                                self.wfile.write(b": keepalive\n\n")
                                self.wfile.flush()
                                continue
                            if not raw_line:
                                break
                            self.wfile.write(raw_line)
                            self.wfile.flush()
                            line_s = raw_line.decode("utf-8", errors="ignore").strip()
                            if line_s.startswith("data:") and line_s[5:].strip() != "[DONE]":
                                try:
                                    ev = json.loads(line_s[5:].strip())
                                    if isinstance(ev.get("usage"), dict) and ev["usage"].get("completion_tokens"):
                                        usage_tokens = int(ev["usage"]["completion_tokens"])
                                    else:
                                        ch = (ev.get("choices") or [{}])[0]
                                        dlt = ch.get("delta") or {}
                                        if dlt.get("content") or dlt.get("tool_calls"):
                                            tokens += 1
                                except Exception:
                                    pass
                        used_t = usage_tokens or max(1, tokens)
                        print(f"[API] Done HTTP 200 ({time.perf_counter() - api_t0:.1f}s, {used_t} tok)", flush=True)
                        record_api_key_usage(raw_key, used_t)
                    else:
                        raw_body = resp.read()
                        try:
                            out_obj = json.loads(raw_body.decode("utf-8", errors="replace"))
                            out_obj["model"] = req_model
                            u_tok = int((out_obj.get("usage") or {}).get("completion_tokens") or 0)
                            record_api_key_usage(raw_key, u_tok or 1)
                            self._send_json(200, out_obj)
                        except Exception:
                            self.send_response(200)
                            self.send_header("Content-Type", "application/json; charset=utf-8")
                            self.send_header("Access-Control-Allow-Origin", "*")
                            self.send_header("Content-Length", str(len(raw_body)))
                            self.end_headers()
                            self.wfile.write(raw_body)
                            record_api_key_usage(raw_key, 1)
                    return
                finally:
                    try:
                        conn.close()
                    except Exception:
                        pass

            if want_stream:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                tokens = 0
                first_chunk = {
                    "id": cmpl_id,
                    "object": "chat.completion.chunk",
                    "created": created_ts,
                    "model": req_model,
                    "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": None}],
                }
                self.wfile.write(f"data: {json.dumps(first_chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.flush()
                for tok in generate_stream(chat_msgs, system_prompt, max_tokens, temperature, top_p):
                    tokens += 1
                    chunk = {
                        "id": cmpl_id,
                        "object": "chat.completion.chunk",
                        "created": created_ts,
                        "model": req_model,
                        "choices": [{"index": 0, "delta": {"content": tok}, "finish_reason": None}],
                    }
                    self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
                    self.wfile.flush()
                end_chunk = {
                    "id": cmpl_id,
                    "object": "chat.completion.chunk",
                    "created": created_ts,
                    "model": req_model,
                    "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                }
                self.wfile.write(f"data: {json.dumps(end_chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
                record_api_key_usage(raw_key, tokens)
            else:
                parts = []
                tokens = 0
                for tok in generate_stream(chat_msgs, system_prompt, max_tokens, temperature, top_p):
                    tokens += 1
                    parts.append(tok)
                full_text = "".join(parts)
                prompt_est = max(1, sum(len(m.get("content", "")) for m in chat_msgs) // 4)
                record_api_key_usage(raw_key, tokens)
                self._send_json(200, {
                    "id": cmpl_id,
                    "object": "chat.completion",
                    "created": created_ts,
                    "model": req_model,
                    "choices": [{
                        "index": 0,
                        "message": {"role": "assistant", "content": full_text},
                        "finish_reason": "stop",
                    }],
                    "usage": {
                        "prompt_tokens": prompt_est,
                        "completion_tokens": tokens,
                        "total_tokens": prompt_est + tokens,
                    },
                })
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            if not want_stream:
                self._send_json(500, {"error": {"message": str(e), "type": "server_error"}})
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
    parser.add_argument("--resource-pct", type=int, default=70, help="лимит использования свободных VRAM/CPU в процентах (по умолчанию 70%%)")
    parser.add_argument("--model", default="", help="путь или имя GGUF-модели для запуска")
    args = parser.parse_args()
    STATE["http_port"] = args.port
    STATE["vault_only"] = bool(args.vault_only)
    STATE["resource_pct"] = max(30, min(100, int(args.resource_pct)))

    rpc_list = [w.strip() for w in args.rpc.split(",") if w.strip()] if args.rpc.strip() else read_workers()
    rpc_workers = ",".join(rpc_list)

    preferred_order = [
        "Qwen4-35B-A3B-Uncensored-Abliterated.i1-Q4_K_M.gguf",
        "Qwen4-35B-A3B-Uncensored-Abliterated.i1-IQ3_M.gguf",
        "Qwen4-35B-A3B-Uncensored-Abliterated.i1-IQ2_XXS.gguf",
        "Qwen3-30B-A3B-Q4_K_M.gguf",
        "Qwen3-30B-A3B-UD-IQ2_M.gguf",
        "Qwen3-8B-Q4_K_M.gguf",
    ]
    start_gguf = DEFAULT_GGUF
    if args.model.strip():
        m_arg = Path(args.model.strip())
        start_gguf = m_arg if m_arg.exists() else resolve_gguf_path(args.model.strip())
    else:
        found_pref = False
        for cand_name in preferred_order:
            cand_path = resolve_gguf_path(cand_name)
            if cand_path.exists():
                start_gguf = cand_path
                found_pref = True
                break
        if not found_pref and not start_gguf.exists():
            avail = list_gguf_models()
            if avail:
                start_gguf = resolve_gguf_path(avail[0])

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
