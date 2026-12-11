"""murr AI — ПК-приложение (воркер VRAM/CPU + чат) на базе pywebview + ggml-rpc-server."""
import base64
import ctypes
import hashlib
import http.server
import json
import os
import platform
import queue
import re
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from pathlib import Path

import murr_admin
from mesh_tunnel import WsWorkerHub, get_host_direct_urls, publish_tunnel_beacon

IS_FROZEN = getattr(sys, "frozen", False)
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
APP_DIR = Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR if IS_FROZEN else APP_DIR.parent
DATA_DIR = (Path(os.environ.get("APPDATA", str(Path.home()))) / "murr-ai") if IS_FROZEN else APP_DIR
DATA_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_PATH = DATA_DIR / "config.json"
UI_HTML_PATH = RESOURCE_DIR / "ui.html"
RPC_PORT = 50052
DISCOVER_PORT = 7864
TSNET_VAULT_PORT = 7868
TSNET_LOCAL_PORT = 7869
TSNET_TARGET = "100.99.35.110:7860"


def _load_tsnet_auth_key() -> str:
    env_k = (os.environ.get("MURR_TSNET_KEY") or "").strip()
    if env_k:
        return env_k
    for p in (RESOURCE_DIR / "tsnet_key.dat", APP_DIR / "tsnet_key.dat", PROJECT_DIR / "tsnet_key.dat"):
        if p.exists():
            try:
                k = p.read_text(encoding="utf-8").strip()
                if k:
                    return k
            except Exception:
                pass
    for env_file in (PROJECT_DIR / ".env", APP_DIR / ".env"):
        if env_file.exists():
            try:
                for line in env_file.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if line.startswith("MURR_TSNET_KEY="):
                        k = line.split("=", 1)[1].strip().strip('"').strip("'")
                        if k:
                            return k
            except Exception:
                pass
    return ""


TSNET_AUTH_KEY = _load_tsnet_auth_key()
MURR_BEACON_TOPIC = "murr_ai_beacon_9f4c2e71b8d3a605"
TRY_CF_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
APP_VERSION = "1.4.0"
AUTOSTART_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_REG_NAME = "murrAI"


def _parse_ver_tuple(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", str(v or "0"))
    return tuple(int(x) for x in nums[:4]) if nums else (0,)


def get_autostart_enabled() -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, winreg.KEY_READ) as k:
            val, _ = winreg.QueryValueEx(k, AUTOSTART_REG_NAME)
            return bool(str(val).strip())
    except Exception:
        return False


def set_autostart_enabled(enable: bool) -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, winreg.KEY_SET_VALUE) as k:
            if enable:
                cmd = f'"{sys.executable}"' if IS_FROZEN else f'"{sys.executable}" "{Path(__file__).resolve()}"'
                winreg.SetValueEx(k, AUTOSTART_REG_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(k, AUTOSTART_REG_NAME)
                except FileNotFoundError:
                    pass
        return True
    except Exception:
        return False


def get_local_admin_key_str(cfg: dict | None = None) -> str:
    if cfg and cfg.get("admin_key"):
        if murr_admin.verify_secret_matches_owner(str(cfg["admin_key"])):
            return str(cfg["admin_key"]).strip()
    seed = murr_admin.load_local_admin_seed([DATA_DIR, APP_DIR, PROJECT_DIR])
    return murr_admin.format_secret_key(seed) if seed else ""


def get_local_admin_seed(cfg: dict | None = None) -> bytes | None:
    if cfg and cfg.get("admin_key"):
        if murr_admin.verify_secret_matches_owner(str(cfg["admin_key"])):
            return murr_admin.parse_secret_key(str(cfg["admin_key"]))
    return murr_admin.load_local_admin_seed([DATA_DIR, APP_DIR, PROJECT_DIR])


def find_llama_server_binary() -> Path | None:
    candidates = [
        PROJECT_DIR / "tools" / "llama" / "llama-server.exe",
        RESOURCE_DIR / "llama" / "llama-server.exe",
        APP_DIR / "llama" / "llama-server.exe",
        DATA_DIR / "llama" / "llama-server.exe",
    ]
    for p in candidates:
        if p.exists():
            return p
    return None


def find_local_ggufs() -> list[Path]:
    dirs = [
        DATA_DIR / "models",
        APP_DIR / "models",
        PROJECT_DIR / "outputs",
        Path("E:/murr-ai-models"),
        Path("D:/murr-ai-models"),
    ]
    found: dict[str, Path] = {}
    for d in dirs:
        if d.exists():
            for p in sorted(d.glob("*.gguf")):
                found.setdefault(p.name, p)
    return list(found.values())


def find_tsnet_binary() -> Path | None:
    candidates = [
        RESOURCE_DIR / "llama" / "tsnet-bridge.exe",
        APP_DIR / "llama" / "tsnet-bridge.exe",
        APP_DIR / "tsnet-bridge.exe",
        PROJECT_DIR / "pc-worker" / "bundle_llama" / "tsnet-bridge.exe",
    ]
    for p in candidates:
        if p.exists():
            return p
    return None


class TsnetBridgeManager:
    """Управляет встроенным P2P-мостом Tailscale (tsnet-bridge.exe) без отдельной установки Tailscale."""

    def __init__(self):
        self.proc: subprocess.Popen | None = None
        self.ready = False
        self.local_url = f"http://127.0.0.1:{TSNET_LOCAL_PORT}"
        self._lock = threading.Lock()

    def start(self, target: str = TSNET_TARGET, log_fn=None) -> bool:
        with self._lock:
            if self.proc and self.proc.poll() is None:
                return True
            bin_path = find_tsnet_binary()
            if not bin_path or not TSNET_AUTH_KEY:
                return False
            state_dir = DATA_DIR / "tsnet"
            state_dir.mkdir(parents=True, exist_ok=True)
            cmd = [
                str(bin_path),
                "--listen", f"127.0.0.1:{TSNET_LOCAL_PORT}",
                "--target", target,
                "--vault-listen", f"127.0.0.1:{TSNET_VAULT_PORT}",
                "--vault-target", TSNET_TARGET,
                "--serve-local", "127.0.0.1:7860",
                "--authkey", TSNET_AUTH_KEY,
                "--state", str(state_dir),
            ]
            try:
                self.proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=CREATE_NO_WINDOW,
                )
            except Exception as e:
                if log_fn:
                    log_fn(f"[tsnet] Ошибка запуска: {e}")
                return False

            def _watch(p: subprocess.Popen):
                if not p.stdout:
                    return
                for line in p.stdout:
                    s = line.strip()
                    if not s:
                        continue
                    if s.startswith("TSNET_READY"):
                        self.ready = True
                        if log_fn:
                            log_fn(f"[Tailscale P2P] Встроенный туннель готов ({target})")
                    elif "ERR" in s and log_fn:
                        log_fn(f"[Tailscale P2P] {s}")

            threading.Thread(target=_watch, args=(self.proc,), daemon=True).start()
            return True

    def wait_ready(self, timeout: float = 15.0) -> bool:
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.ready:
                return True
            if self.proc and self.proc.poll() is not None:
                return False
            time.sleep(0.25)
        return self.ready

    def my_ts_ip(self) -> str:
        f = DATA_DIR / "tsnet" / "my_ts_ip.txt"
        if f.exists():
            try:
                return f.read_text(encoding="utf-8").strip()
            except Exception:
                pass
        return ""

    def set_dynamic_targets(self, targets: list[str]):
        clean = [t.strip() for t in targets if t and t.strip()]
        if not clean:
            return
        state_dir = DATA_DIR / "tsnet"
        state_dir.mkdir(parents=True, exist_ok=True)
        try:
            (state_dir / "target.txt").write_text(",".join(dict.fromkeys(clean)) + "\n", encoding="utf-8")
        except Exception:
            pass

    def stop(self):
        with self._lock:
            self.ready = False
            if self.proc and self.proc.poll() is None:
                try:
                    self.proc.terminate()
                    self.proc.wait(timeout=2)
                except Exception:
                    try:
                        self.proc.kill()
                    except Exception:
                        pass
            self.proc = None


tsnet_mgr = TsnetBridgeManager()


def find_rpc_binary() -> Path | None:
    candidates = [
        PROJECT_DIR / "tools" / "llama" / "ggml-rpc-server.exe",
        DATA_DIR / "llama" / "ggml-rpc-server.exe",
        APP_DIR / "llama" / "ggml-rpc-server.exe",
        APP_DIR / "ggml-rpc-server.exe",
        RESOURCE_DIR / "llama" / "ggml-rpc-server.exe",
    ]
    for p in candidates:
        if p.exists():
            return p
    return None


def normalize_base_url(raw: str) -> str:
    s = (raw or "").strip().rstrip("/")
    if not s:
        return "http://127.0.0.1:7860"
    if s.startswith("http://") or s.startswith("https://"):
        return s
    if "trycloudflare.com" in s or ("." in s and ":" not in s and not s[0].isdigit() and not s.startswith("localhost")):
        return f"https://{s}"
    if ":" in s:
        return f"http://{s}"
    return f"http://{s}:7860"


def get_system_ram_mb() -> tuple[int, int]:
    if os.name == "nt":
        class MEMORYSTATUSEX(ctypes.Structure):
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
        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            return int(stat.ullTotalPhys // (1024 * 1024)), int(stat.ullAvailPhys // (1024 * 1024))
    return 8192, 4096


def query_nvidia_gpus() -> list[dict]:
    gpus = []
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=index,name,memory.total,memory.free,memory.used,utilization.gpu,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
            timeout=3,
            text=True,
        )
        for line in out.strip().splitlines():
            parts = [x.strip() for x in line.split(",")]
            if len(parts) >= 7:
                gpus.append({
                    "id": f"CUDA{parts[0]}",
                    "index": int(parts[0]),
                    "name": parts[1],
                    "vram_total_mb": int(float(parts[2])),
                    "vram_free_mb": int(float(parts[3])),
                    "vram_used_mb": int(float(parts[4])),
                    "util_pct": int(float(parts[5])) if parts[5].replace(".", "", 1).isdigit() else 0,
                    "temp_c": int(float(parts[6])) if parts[6].replace(".", "", 1).isdigit() else 0,
                })
    except Exception:
        pass
    return gpus


def has_cuda_backend(rpc_bin: Path | None = None) -> bool:
    b = rpc_bin or find_rpc_binary()
    return bool(b and (b.parent / "ggml-cuda.dll").exists())


def has_vulkan_backend(rpc_bin: Path | None = None) -> bool:
    b = rpc_bin or find_rpc_binary()
    return bool(b and (b.parent / "ggml-vulkan.dll").exists())


_VULKAN_CACHE: list[dict] | None = None


def query_vulkan_gpus(rpc_bin: Path | None = None) -> list[dict]:
    """Определяет любые GPU (NVIDIA, AMD Radeon, Intel) через ggml-vulkan.dll."""
    global _VULKAN_CACHE
    if _VULKAN_CACHE is not None:
        return _VULKAN_CACHE
    b = rpc_bin or find_rpc_binary()
    gpus: list[dict] = []
    if not b or not (b.parent / "ggml-vulkan.dll").exists():
        _VULKAN_CACHE = gpus
        return gpus
    try:
        out = subprocess.check_output(
            [str(b), "--help"],
            cwd=str(b.parent),
            stderr=subprocess.STDOUT,
            creationflags=CREATE_NO_WINDOW,
            timeout=5,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        # Example: ggml_vulkan: 0 = NVIDIA GeForce GTX 1660 SUPER (...) | uma: 0 | ... | 6143 MiB ...
        for line in out.splitlines():
            m = re.search(r"ggml_vulkan:\s*(\d+)\s*=\s*([^|(]+?)(?:\s*\([^)]*\))?\s*\|", line)
            if m:
                idx = int(m.group(1))
                name = m.group(2).strip()
                mem_m = re.search(r"(\d+)\s*MiB", line)
                total_mb = int(mem_m.group(1)) if mem_m else 4096
                gpus.append({
                    "id": f"Vulkan{idx}",
                    "index": idx,
                    "name": f"{name} (Vulkan)",
                    "vram_total_mb": total_mb,
                    "vram_free_mb": int(total_mb * 0.8),
                    "vram_used_mb": int(total_mb * 0.2),
                    "util_pct": 0,
                    "temp_c": 0,
                })
    except Exception:
        pass
    _VULKAN_CACHE = gpus
    return gpus


def get_hardware_info() -> dict:
    total_ram, avail_ram = get_system_ram_mb()
    cores = os.cpu_count() or 4
    rpc_bin = find_rpc_binary()
    cuda_ok = has_cuda_backend(rpc_bin)
    vulkan_ok = has_vulkan_backend(rpc_bin)
    nv_gpus = query_nvidia_gpus()
    vk_gpus = query_vulkan_gpus(rpc_bin) if vulkan_ok else []

    # Если есть CUDA DLL — приоритет CUDA0, иначе универсальный Vulkan0 (NVIDIA/AMD/Intel)
    if cuda_ok and nv_gpus:
        gpus = nv_gpus
    elif vk_gpus:
        # Обогащаем Vulkan-данные живой телеметрией nvidia-smi, если это NVIDIA
        if nv_gpus:
            for g in vk_gpus:
                if g["index"] < len(nv_gpus):
                    ng = nv_gpus[g["index"]]
                    g["vram_total_mb"] = ng["vram_total_mb"]
                    g["vram_free_mb"] = ng["vram_free_mb"]
                    g["vram_used_mb"] = ng["vram_used_mb"]
                    g["util_pct"] = ng["util_pct"]
                    g["temp_c"] = ng["temp_c"]
        gpus = vk_gpus
    else:
        gpus = nv_gpus

    return {
        "hostname": platform.node() or "PC",
        "cpu_cores": cores,
        "ram_total_mb": total_ram,
        "ram_avail_mb": avail_ram,
        "gpus": gpus,
        "rpc_binary_found": rpc_bin is not None,
        "cuda_backend_ready": cuda_ok,
        "vulkan_backend_ready": vulkan_ok,
    }


def load_config() -> dict:
    hw = get_hardware_info()
    gpu_ready = bool(hw["gpus"] and (hw["cuda_backend_ready"] or hw["vulkan_backend_ready"]))
    default_device = hw["gpus"][0]["id"] if gpu_ready else "CPU"
    default_mem = (
        max(512, int(hw["gpus"][0]["vram_total_mb"] * 0.70 // 256) * 256)
        if gpu_ready
        else max(512, int(hw["ram_total_mb"] * 0.45 // 256) * 256)
    )
    defaults = {
        "server_url": "http://127.0.0.1:7860",
        "backup_hosts": [],
        "registry_url": "",
        "system_prompt": "",
        "become_worker": True,
        "device": default_device,
        "alloc_mem_mb": default_mem,
        "alloc_threads": max(1, hw["cpu_cores"] // 2),
        "use_cache": True,
        "theme": "dark",
    }
    if CONFIG_PATH.exists():
        try:
            saved = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            defaults.update(saved)
        except Exception:
            pass
    defaults["become_worker"] = True
    return defaults


def save_config(cfg: dict):
    try:
        CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def check_connection(raw_addr: str, timeout: float = 5.0) -> dict:
    base = normalize_base_url(raw_addr)
    try:
        req = urllib.request.Request(f"{base}/api/mesh", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            pub = (data.get("public_url") or "").strip()
            workers = len(data.get("workers") or [])
            model = data.get("active_model") or "модель"
            return {
                "ok": True,
                "message": f"Связь есть ({model}, воркеров: {workers})",
                "public_url": pub,
                "base_url": base,
            }
    except Exception as e:
        return {"ok": False, "message": f"Нет ответа от {base}: {e}", "public_url": ""}


def _is_container_bridge_url(url: str) -> bool:
    return bool(re.match(r"^http://172\.(1[6-9]|2\d|3[01])\.", url))


def _fetch_beacon_info() -> tuple[list[str], list[str], bool]:
    """Читает свежие адреса хостов из облачного маяка строго от самого нового к старому.
    Возвращает (ordered_urls, ts_targets, newest_is_cloud_cf)."""
    ordered_urls: list[str] = []
    ts_targets: list[str] = []
    newest_is_cloud_cf = False
    first_valid_seen = False
    try:
        req = urllib.request.Request(
            f"https://ntfy.sh/{MURR_BEACON_TOPIC}/json?poll=1&since=all",
            headers={"User-Agent": "murr-AI/1.4"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            lines = [ln.strip() for ln in resp.read().decode("utf-8", errors="replace").splitlines() if ln.strip()]
        for ln in reversed(lines):
            try:
                evt = json.loads(ln)
                if evt.get("event") != "message":
                    continue
                msg_raw = evt.get("message") or ""
                entry_cf = ""
                entry_ts = ""
                entry_direct: list[str] = []
                try:
                    payload = json.loads(msg_raw)
                    if payload.get("role") == "vault_only":
                        continue
                    entry_ts = str(payload.get("tsnet_target") or "").strip()
                    pub = str(payload.get("public_url") or "").strip()
                    if pub.startswith(("http://", "https://")):
                        entry_cf = pub
                    for du in (payload.get("direct_urls") or []):
                        dus = str(du).strip()
                        if dus.startswith("http://") and not _is_container_bridge_url(dus):
                            entry_direct.append(dus)
                except Exception:
                    pass
                if not entry_cf:
                    m = TRY_CF_RE.search(msg_raw)
                    if m:
                        entry_cf = m.group(0)
                if not first_valid_seen and (entry_cf or entry_ts or entry_direct):
                    first_valid_seen = True
                    newest_is_cloud_cf = bool(entry_cf and not entry_ts)
                if entry_ts and entry_ts not in ts_targets:
                    ts_targets.append(entry_ts)
                if entry_cf and entry_cf not in ordered_urls:
                    ordered_urls.append(entry_cf)
                for dus in entry_direct:
                    if dus not in ordered_urls:
                        ordered_urls.append(dus)
            except Exception:
                continue
    except Exception:
        pass
    if ts_targets:
        tsnet_mgr.set_dynamic_targets(ts_targets[:4])
    return ordered_urls[:8], ts_targets[:4], newest_is_cloud_cf


def fetch_beacon_urls() -> list[str]:
    return _fetch_beacon_info()[0]


def get_lan_broadcast_addrs() -> list[str]:
    """Собирает broadcast-адреса всех локальных IPv4-адаптеров ПК (обходит проблему маршрутизации 255.255.255.255 в Windows)."""
    bcasts = ["255.255.255.255"]
    ips = set()
    try:
        _, _, host_ips = socket.gethostbyname_ex(socket.gethostname())
        ips.update(host_ips)
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    for ip in ips:
        parts = ip.split(".")
        if len(parts) == 4 and not ip.startswith("127."):
            cand = f"{parts[0]}.{parts[1]}.{parts[2]}.255"
            if cand not in bcasts:
                bcasts.insert(0, cand)
    return bcasts


def discover_tunnel(current_addr: str = "") -> dict:
    # 1. Глобальный облачный маяк (строго от самого нового к старому: живой Kaggle Cloudflare подтянется первым за <1 сек!)
    beacon_urls, ts_targets, newest_is_cloud_cf = _fetch_beacon_info()

    if newest_is_cloud_cf:
        for bu in beacon_urls:
            if bu.startswith("https://"):
                chk = check_connection(bu, timeout=5.0)
                if chk["ok"]:
                    return {
                        "ok": True,
                        "message": "Найден активный облачный туннель murr AI (Cloudflare)",
                        "public_url": chk.get("public_url") or bu,
                    }

    # 2. Быстрая проверка локального главного хоста на этом же ПК (игнорируем собственный/дежурный floating_host)
    if not floating_host_mgr.active:
        try:
            with urllib.request.urlopen("http://127.0.0.1:7860/api/mesh", timeout=1.2) as r_loc:
                loc_data = json.loads(r_loc.read().decode("utf-8", errors="replace"))
            if not loc_data.get("floating_host"):
                pub = (loc_data.get("public_url") or "").strip()
                if pub and pub.startswith("https://") and check_connection(pub, timeout=3.0)["ok"]:
                    chosen_loc = pub
                else:
                    chosen_loc = "http://127.0.0.1:7860"
                return {
                    "ok": True,
                    "message": "Найден локальный хост murr AI",
                    "public_url": chosen_loc,
                }
        except Exception:
            pass

    # 3. Если самый свежий узел в маяке — домашний ПК с Tailscale, пробуем встроенный Tailscale P2P
    if ts_targets and not newest_is_cloud_cf:
        if tsnet_mgr.start(log_fn=worker_mgr.log):
            if tsnet_mgr.wait_ready(timeout=6.0):
                chk_ts = check_connection(tsnet_mgr.local_url, timeout=3.0)
                if chk_ts["ok"]:
                    return {
                        "ok": True,
                        "message": "Подключено через встроенный Tailscale P2P (минимальный пинг)",
                        "public_url": tsnet_mgr.local_url,
                    }

    # 4. Проверяем остальных кандидатов из облачного маяка строго по свежести
    for bu in beacon_urls:
        is_direct = bu.startswith("http://")
        chk = check_connection(bu, timeout=1.5 if is_direct else 5.0)
        if chk["ok"]:
            chosen = bu if is_direct else (chk.get("public_url") or bu)
            mode_lbl = "прямой P2P-канал" if is_direct else "облачный маяк Cloudflare"
            return {
                "ok": True,
                "message": f"Найден активный узел murr AI ({mode_lbl})",
                "public_url": chosen,
            }

    # 4.5. Фолбэк на встроенный Tailscale P2P, если Cloudflare-адреса из маяка не ответили
    if ts_targets and newest_is_cloud_cf:
        if tsnet_mgr.start(log_fn=worker_mgr.log):
            if tsnet_mgr.wait_ready(timeout=6.0):
                chk_ts = check_connection(tsnet_mgr.local_url, timeout=3.0)
                if chk_ts["ok"]:
                    return {
                        "ok": True,
                        "message": "Подключено через встроенный Tailscale P2P (минимальный пинг)",
                        "public_url": tsnet_mgr.local_url,
                    }

    # 3. UDP-поиск по ВСЕМ сетевым адаптерам локальной сети (порт 7864)
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(1.5)
        for bcast in get_lan_broadcast_addrs():
            try:
                sock.sendto(b"MESH_DISCOVER", (bcast, DISCOVER_PORT))
            except Exception:
                pass
        data, addr = sock.recvfrom(2048)
        sock.close()
        info = json.loads(data.decode("utf-8", errors="replace"))
        pub = (info.get("public_url") or "").strip()
        port = info.get("http_port") or info.get("port") or 7860
        found_url = pub or f"http://{addr[0]}:{port}"
        chk = check_connection(found_url, timeout=3.0)
        if chk["ok"]:
            return {
                "ok": True,
                "message": f"Найден хост в локальной сети ({addr[0]})",
                "public_url": chk.get("public_url") or found_url,
            }
    except Exception:
        pass

    # 4. Проверка текущего введённого адреса, если он живой
    if current_addr.strip():
        res = check_connection(current_addr, timeout=4.0)
        if res["ok"]:
            return {
                "ok": True,
                "message": res["message"],
                "public_url": res.get("public_url") or res.get("base_url") or current_addr.strip(),
            }

    return {"ok": False, "message": "Активный хост сейчас не в сети. Проверьте, запущен ли главный узел.", "public_url": ""}


def resolve_live_host(cfg: dict, exclude_url: str = "") -> str | None:
    """Подвижный хост: если главный ПК недоступен, ищет живой узел по реестру, резервным хостам и LAN."""
    excl = normalize_base_url(exclude_url) if exclude_url else ""
    candidates = []
    reg_url = (cfg.get("registry_url") or "").strip()
    if reg_url:
        try:
            with urllib.request.urlopen(reg_url, timeout=4) as r:
                j = json.loads(r.read().decode("utf-8", errors="replace"))
                ah = (j.get("active_host") or j.get("url") or "").strip()
                if ah:
                    candidates.append(ah)
                for p in (j.get("peers") or []):
                    if p and p not in candidates:
                        candidates.append(str(p).strip())
        except Exception:
            pass
    for h in (cfg.get("backup_hosts") or []):
        hs = str(h).strip()
        if hs and hs not in candidates:
            candidates.append(hs)
    for c in candidates:
        if excl and normalize_base_url(c) == excl:
            continue
        res = check_connection(c)
        if res["ok"]:
            return res.get("public_url") or res.get("base_url") or c
    disc = discover_tunnel("")
    if disc["ok"] and disc.get("public_url"):
        if not excl or normalize_base_url(disc["public_url"]) != excl:
            return disc["public_url"]
    # Last resort: re-check excluded host in case it just came back up
    if excl:
        res = check_connection(excl)
        if res["ok"]:
            return res.get("public_url") or res.get("base_url") or excl
    return None


# --- RFC 6455 WebSocket client helpers (client frames MUST be masked) ---

def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError("WebSocket closed")
        buf.extend(chunk)
    return bytes(buf)


def ws_client_send(sock: socket.socket, opcode: int, payload: bytes, lock: threading.Lock):
    length = len(payload)
    mask_key = os.urandom(4)
    header = bytearray([0x80 | (opcode & 0x0F)])
    if length < 126:
        header.append(0x80 | length)
    elif length < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", length))
    header.extend(mask_key)
    masked = bytearray(payload)
    for i in range(length):
        masked[i] ^= mask_key[i & 3]
    with lock:
        sock.sendall(bytes(header) + bytes(masked))


def ws_client_recv(sock: socket.socket) -> tuple[int, bytes]:
    msg_opcode = None
    chunks = bytearray()
    while True:
        b1, b2 = _recv_exact(sock, 2)
        fin = (b1 & 0x80) != 0
        opcode = b1 & 0x0F
        masked = (b2 & 0x80) != 0
        length = b2 & 0x7F
        if length == 126:
            length = struct.unpack("!H", _recv_exact(sock, 2))[0]
        elif length == 127:
            length = struct.unpack("!Q", _recv_exact(sock, 8))[0]
        mask = _recv_exact(sock, 4) if masked else None
        data = bytearray(_recv_exact(sock, length)) if length > 0 else bytearray()
        if mask:
            for i in range(length):
                data[i] ^= mask[i & 3]
        if opcode in (0x8, 0x9, 0xA):
            return opcode, bytes(data)
        if msg_opcode is None:
            msg_opcode = opcode
        chunks.extend(data)
        if fin:
            return msg_opcode, bytes(chunks)


class PcWorkerManager:
    def __init__(self):
        self._lock = threading.Lock()
        self.running = False
        self.status = "Отключён"
        self.logs: deque[str] = deque(maxlen=200)
        self._rpc_proc: subprocess.Popen | None = None
        self._stop_event = threading.Event()
        self._tunnel_thread: threading.Thread | None = None
        self._active_ws: socket.socket | None = None

    def log(self, msg: str):
        ts = time.strftime("%H:%M:%S")
        self.logs.append(f"[{ts}] {msg}")

    def start(self, cfg: dict):
        with self._lock:
            self._stop_locked()
            rpc_bin = find_rpc_binary()
            if not rpc_bin:
                self.status = "Не найден ggml-rpc-server.exe"
                self.log("ОШИБКА: ggml-rpc-server.exe не найден в tools/llama/")
                return False

            stop_evt = threading.Event()
            self._stop_event = stop_evt
            cuda_ok = has_cuda_backend(rpc_bin)
            vulkan_ok = bool(has_vulkan_backend(rpc_bin) and query_vulkan_gpus(rpc_bin))
            device = cfg.get("device", "CPU")
            if device.startswith("CUDA") and not cuda_ok:
                if vulkan_ok:
                    self.log("CUDA DLL не найдены — автоматически включаю универсальный GPU Vulkan0!")
                    device = "Vulkan0"
                else:
                    self.log("GPU-библиотеки не найдены — переключаюсь на CPU (ОЗУ)")
                    device = "CPU"
            elif device.startswith("Vulkan") and not vulkan_ok:
                self.log("Vulkan GPU недоступен на этом драйвере — переключаюсь на CPU (ОЗУ)")
                device = "CPU"
            threads = str(max(1, int(cfg.get("alloc_threads", 4))))
            use_cache = bool(cfg.get("use_cache", True))

            cmd = [
                str(rpc_bin),
                "-H", "127.0.0.1",
                "-p", str(RPC_PORT),
                "-t", threads,
            ]
            # Pass -d when a GPU backend (CUDA or Vulkan) is loaded
            if (cuda_ok or vulkan_ok) and device and device != "AUTO":
                cmd.extend(["-d", device])
            if use_cache:
                cmd.append("-c")

            self.log(f"Запуск RPC-воркера: {device}, потоков: {threads}, кэш: {'да' if use_cache else 'нет'}")
            try:
                self._rpc_proc = subprocess.Popen(
                    cmd,
                    cwd=str(rpc_bin.parent),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=CREATE_NO_WINDOW,
                )
            except Exception as e:
                self.status = f"Ошибка запуска RPC: {e}"
                self.log(self.status)
                return False

            self.running = True
            self.status = "Запуск RPC..."

            threading.Thread(target=self._read_rpc_logs, args=(self._rpc_proc, stop_evt), daemon=True).start()
            self._tunnel_thread = threading.Thread(target=self._tunnel_loop, args=(dict(cfg), stop_evt), daemon=True)
            self._tunnel_thread.start()
            return True

    def _read_rpc_logs(self, proc: subprocess.Popen, stop_evt: threading.Event):
        if not proc.stdout:
            return
        for line in proc.stdout:
            text = line.strip()
            if text:
                self.log(f"[rpc] {text}")
            if stop_evt.is_set():
                break

    def _tunnel_loop(self, cfg: dict, stop_evt: threading.Event):
        stop_evt.wait(0.8)  # wait for ggml-rpc-server to bind 127.0.0.1:50052
        if stop_evt.is_set():
            return
        base_url = normalize_base_url(cfg.get("server_url", ""))
        # При первом запуске (например, после скачивания с GitHub) сразу ищем живой туннель в облаке/сети
        if not check_connection(base_url, timeout=2.0)["ok"]:
            self.status = "Автопоиск туннеля murr AI..."
            disc = discover_tunnel("")
            if disc["ok"] and disc.get("public_url"):
                app_config["server_url"] = disc["public_url"]
                save_config(app_config)
                base_url = normalize_base_url(disc["public_url"])
                self.log(f"{disc['message']}: {base_url}")
        parsed = urllib.parse.urlparse(base_url)
        use_ssl = parsed.scheme == "https"
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if use_ssl else 80)
        ws_path = "/ws/worker"

        hostname = platform.node() or "PC"
        rpc_bin = find_rpc_binary()
        cuda_ok = has_cuda_backend(rpc_bin)
        vulkan_ok = bool(has_vulkan_backend(rpc_bin) and query_vulkan_gpus(rpc_bin))
        raw_dev = cfg.get("device", "CPU")
        if raw_dev.startswith("CUDA") and cuda_ok:
            effective_dev = raw_dev
        elif raw_dev.startswith("CUDA") and vulkan_ok:
            effective_dev = "Vulkan0"
        elif raw_dev.startswith("Vulkan") and vulkan_ok:
            effective_dev = raw_dev
        else:
            effective_dev = "CPU"
        worker_name = f"{hostname} ({effective_dev})"
        mem_type = "vram" if (effective_dev.startswith("CUDA") or effective_dev.startswith("Vulkan")) else "ram"
        alloc_mb = int(cfg.get("alloc_mem_mb", 2048))
        threads = int(cfg.get("alloc_threads", 4))

        while not stop_evt.is_set():
            if self._rpc_proc and self._rpc_proc.poll() is not None:
                self.status = "RPC-сервер завершился"
                self.log("RPC-сервер неожиданно остановился")
                break

            ws_sock = None
            conns: dict[int, socket.socket] = {}
            conns_lock = threading.Lock()
            send_lock = threading.Lock()
            ws_alive = [True]

            try:
                self.status = f"Подключение к {host}..."
                raw_sock = socket.create_connection((host, port), timeout=8)
                if use_ssl:
                    ctx = ssl.create_default_context()
                    ws_sock = ctx.wrap_socket(raw_sock, server_hostname=host)
                else:
                    ws_sock = raw_sock
                ws_sock.settimeout(75.0)
                self._active_ws = ws_sock

                ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
                host_hdr = host if port in (80, 443) else f"{host}:{port}"
                handshake = (
                    f"GET {ws_path} HTTP/1.1\r\n"
                    f"Host: {host_hdr}\r\n"
                    f"Upgrade: websocket\r\n"
                    f"Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Key: {ws_key}\r\n"
                    f"Sec-WebSocket-Version: 13\r\n\r\n"
                ).encode("ascii")
                ws_sock.sendall(handshake)

                resp = b""
                while b"\r\n\r\n" not in resp:
                    chunk = ws_sock.recv(1024)
                    if not chunk:
                        raise EOFError("Handshake closed")
                    resp += chunk
                status_line = resp.split(b"\r\n", 1)[0].decode("ascii", errors="replace")
                if "101" not in status_line:
                    raise RuntimeError(f"WS upgrade failed: {status_line}")

                adm_seed = get_local_admin_seed(app_config)
                ts_ip = tsnet_mgr.my_ts_ip()
                reg_dict = {
                    "type": "register",
                    "name": worker_name,
                    "hostname": hostname,
                    "ram_mb": alloc_mb,
                    "mem_type": mem_type,
                    "threads": threads,
                    "can_host": bool(find_local_ggufs() and find_llama_server_binary()),
                    "ts_target": f"{ts_ip}:7860" if ts_ip else "",
                }
                if adm_seed:
                    reg_dict["admin_proof"] = murr_admin.make_admin_node_proof(adm_seed, worker_name)
                reg = json.dumps(reg_dict, ensure_ascii=False).encode("utf-8")
                ws_client_send(ws_sock, 0x1, reg, send_lock)
                self.status = f"В сети ({effective_dev} · {alloc_mb} МБ)"
                self.log(f"Туннель подключён к {host_hdr}")

                def client_ping_loop():
                    while ws_alive[0] and not stop_evt.is_set():
                        stop_evt.wait(28.0)
                        if not ws_alive[0] or stop_evt.is_set():
                            break
                        try:
                            ws_client_send(ws_sock, 0x9, b"ping", send_lock)
                        except Exception:
                            break

                threading.Thread(target=client_ping_loop, daemon=True).start()

                def pump_local(cid: int, local_sock: socket.socket):
                    try:
                        while not stop_evt.is_set():
                            data = local_sock.recv(32768)
                            if not data:
                                break
                            ws_client_send(ws_sock, 0x2, struct.pack("!I", cid) + data, send_lock)
                    except Exception:
                        pass
                    finally:
                        with conns_lock:
                            conns.pop(cid, None)
                        try:
                            local_sock.close()
                        except Exception:
                            pass
                        try:
                            ws_client_send(ws_sock, 0x1, json.dumps({"type": "close", "cid": cid}).encode("utf-8"), send_lock)
                        except Exception:
                            pass

                while not stop_evt.is_set():
                    opcode, payload = ws_client_recv(ws_sock)
                    if opcode == 0x8:
                        raise EOFError("Сервер закрыл WebSocket-соединение")
                    elif opcode == 0x9:
                        ws_client_send(ws_sock, 0xA, payload, send_lock)
                    elif opcode == 0xA:
                        continue
                    elif opcode == 0x1:
                        msg = json.loads(payload.decode("utf-8", errors="replace"))
                        mtype = msg.get("type")
                        if mtype == "registered":
                            self.log(f"Зарегистрирован на хосте как {msg.get('addr')}")
                        elif mtype == "open":
                            cid = int(msg["cid"])
                            try:
                                ls = socket.create_connection(("127.0.0.1", RPC_PORT), timeout=5)
                                ls.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                                with conns_lock:
                                    conns[cid] = ls
                                threading.Thread(target=pump_local, args=(cid, ls), daemon=True).start()
                            except Exception as e:
                                self.log(f"Не удалось открыть локальный RPC ({cid}): {e}")
                                ws_client_send(ws_sock, 0x1, json.dumps({"type": "close", "cid": cid}).encode("utf-8"), send_lock)
                        elif mtype == "close":
                            cid = int(msg["cid"])
                            with conns_lock:
                                ls = conns.pop(cid, None)
                            if ls:
                                try:
                                    ls.close()
                                except Exception:
                                    pass
                    elif opcode == 0x2 and len(payload) >= 4:
                        cid = struct.unpack("!I", payload[:4])[0]
                        body = payload[4:]
                        with conns_lock:
                            ls = conns.get(cid)
                        if ls and body:
                            try:
                                ls.sendall(body)
                            except Exception:
                                pass
            except Exception as e:
                if not stop_evt.is_set():
                    self.status = "Поиск живого хоста..."
                    self.log(f"Разрыв туннеля ({host}): {e}. Ищу резервный хост...")
                    alt = resolve_live_host(app_config, exclude_url=base_url)
                    if alt and normalize_base_url(alt) != base_url:
                        app_config["server_url"] = alt
                        save_config(app_config)
                        base_url = normalize_base_url(alt)
                        parsed = urllib.parse.urlparse(base_url)
                        use_ssl = parsed.scheme == "https"
                        host = parsed.hostname or "127.0.0.1"
                        port = parsed.port or (443 if use_ssl else 80)
                        self.log(f"Подвижный хост: переключился на {base_url}")
            finally:
                ws_alive[0] = False
                with conns_lock:
                    for ls in conns.values():
                        try:
                            ls.close()
                        except Exception:
                            pass
                    conns.clear()
                if ws_sock:
                    try:
                        ws_sock.close()
                    except Exception:
                        pass
                if self._active_ws is ws_sock:
                    self._active_ws = None

            if not stop_evt.is_set():
                stop_evt.wait(3.5)

    def _stop_locked(self):
        self._stop_event.set()
        if self._active_ws:
            try:
                self._active_ws.close()
            except Exception:
                pass
            self._active_ws = None
        if self._tunnel_thread and self._tunnel_thread.is_alive() and self._tunnel_thread is not threading.current_thread():
            self._tunnel_thread.join(timeout=2.5)
        self._tunnel_thread = None
        if self._rpc_proc:
            try:
                self._rpc_proc.terminate()
                self._rpc_proc.wait(timeout=3)
            except Exception:
                try:
                    self._rpc_proc.kill()
                except Exception:
                    pass
            self._rpc_proc = None
        self.running = False
        self.status = "Отключён"

    def stop(self):
        with self._lock:
            self._stop_locked()


worker_mgr = PcWorkerManager()


class VaultSyncQueue:
    """Буферизует чаты и обратную связь и синхронизирует их на главный ПК-Хранилище владельца (100.99.35.110:7860)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._file = DATA_DIR / "chat_logs" / "pending_vault.json"

    def _load(self) -> dict:
        if self._file.exists():
            try:
                d = json.loads(self._file.read_text(encoding="utf-8"))
                if isinstance(d, dict):
                    return {"chats": d.get("chats") or [], "feedback": d.get("feedback") or []}
            except Exception:
                pass
        return {"chats": [], "feedback": []}

    def _save(self, d: dict):
        self._file.parent.mkdir(parents=True, exist_ok=True)
        self._file.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")

    def enqueue_chat(self, chat: dict):
        with self._lock:
            d = self._load()
            by_id = {c["id"]: c for c in d["chats"] if isinstance(c, dict) and c.get("id")}
            if isinstance(chat, dict) and chat.get("id"):
                by_id[chat["id"]] = chat
            d["chats"] = list(by_id.values())[:150]
            self._save(d)

    def enqueue_feedback(self, fb: dict):
        with self._lock:
            d = self._load()
            d["feedback"].append(fb)
            d["feedback"] = d["feedback"][-200:]
            self._save(d)

    def flush_once(self) -> bool:
        with self._lock:
            d = self._load()
            if not d["chats"] and not d["feedback"]:
                return True
            payload = json.dumps(d, ensure_ascii=False).encode("utf-8")
        for vault_url in (f"http://127.0.0.1:{TSNET_VAULT_PORT}", f"http://{TSNET_TARGET}"):
            try:
                req = urllib.request.Request(
                    f"{vault_url}/api/vault/sync",
                    data=payload,
                    headers={"Content-Type": "application/json; charset=utf-8"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5.0) as resp:
                    res = json.loads(resp.read().decode("utf-8", errors="replace"))
                    if res.get("ok"):
                        with self._lock:
                            self._save({"chats": [], "feedback": []})
                        return True
            except Exception:
                continue
        return False


vault_queue = VaultSyncQueue()


class FloatingHostManager:
    """Автономный дежурный хост: автоматически поднимает llama-server + меш-хаб, если главный ПК не в сети."""

    def __init__(self):
        self._lock = threading.Lock()
        self.active = False
        self.llama_proc: subprocess.Popen | None = None
        self.http_server: http.server.ThreadingHTTPServer | None = None
        self.hub: WsWorkerHub | None = None
        self.active_model = ""
        self._last_fail_streak = 0

    def can_take_over(self) -> bool:
        return bool(
            app_config.get("allow_standby_host", True)
            and find_llama_server_binary()
            and find_local_ggufs()
        )

    def start_host(self) -> bool:
        with self._lock:
            if self.active:
                return True
            llama_bin = find_llama_server_binary()
            ggufs = find_local_ggufs()
            if not llama_bin or not ggufs:
                return False
            # Не занимать порт 7860, если на этом же ПК уже работает основной app.py
            try:
                with socket.create_connection(("127.0.0.1", 7860), timeout=0.6):
                    return False
            except Exception:
                pass

            chosen_gguf = ggufs[0]
            for g in ggufs:
                if "qwen3" in g.name.lower():
                    chosen_gguf = g
                    break

            worker_mgr.log(f"[Авто-Хост] Главный узел недоступен — поднимаю автономный дежурный хост ({chosen_gguf.name})...")
            phys_cores = max(2, (os.cpu_count() or 8) // 2)
            size_gb = chosen_gguf.stat().st_size / (1024 ** 3)
            is_moe = ("a3b" in chosen_gguf.name.lower() or "moe" in chosen_gguf.name.lower()) and size_gb > 5.0
            cmd = [
                str(llama_bin),
                "-m", str(chosen_gguf),
                "--host", "127.0.0.1",
                "--port", "7861",
                "-ngl", "99",
                "-c", "16384",
                "-fa", "on",
                "-ctk", "q8_0",
                "-ctv", "q8_0",
                "--reasoning-budget", "0",
                "-t", str(max(2, phys_cores - 1)),
                "-b", "512",
                "-np", "2",
                "--cont-batching",
            ]
            if is_moe:
                cmd.extend(["--n-cpu-moe", "38"])
            else:
                cmd.extend(["--spec-type", "ngram-simple"])
            try:
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(llama_bin.parent),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=CREATE_NO_WINDOW,
                )
            except Exception as e:
                worker_mgr.log(f"[Авто-Хост] Ошибка запуска llama-server: {e}")
                return False

            ready = False
            for _ in range(180):
                if proc.poll() is not None:
                    break
                try:
                    with urllib.request.urlopen("http://127.0.0.1:7861/health", timeout=1.0) as r:
                        if r.status == 200:
                            ready = True
                            break
                except Exception:
                    pass
                time.sleep(0.5)
            if not ready:
                try:
                    proc.terminate()
                except Exception:
                    pass
                worker_mgr.log("[Авто-Хост] Не удалось дождаться готовности llama-server")
                return False

            hub = WsWorkerHub()
            mgr = self

            class _FloatingHandler(http.server.BaseHTTPRequestHandler):
                def log_message(self, fmt, *a):
                    return

                def _json(self, code: int, obj: dict):
                    b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)

                def do_GET(self):
                    if self.path.startswith("/ws/worker"):
                        hub.handle_upgrade(self)
                        return
                    if self.path == "/api/mesh":
                        ws_list = hub.list_workers()
                        tot_ram = get_system_ram_mb()[0]
                        gpus_now = query_nvidia_gpus()
                        vram = sum(int(g.get("vram_total_mb") or 0) for g in gpus_now)
                        host_gpu_lbl = (f"{len(gpus_now)}x {gpus_now[0]['name']}" if len(gpus_now) > 1 else gpus_now[0]["name"]) if gpus_now else "CPU"
                        my_node = (platform.node() or "").strip().lower()
                        ext_nodes = 0
                        seen_w = set()
                        for w in ws_list:
                            wn = str(w.get("name") or "").strip().lower()
                            wh = str(w.get("hostname") or "").strip().lower()
                            if wn in seen_w:
                                continue
                            seen_w.add(wn)
                            if my_node and (wh == my_node or wn.startswith(my_node + " (")):
                                continue
                            ext_nodes += 1
                            if w.get("mem_type") == "vram":
                                vram += int(w.get("ram_mb") or 0)
                            else:
                                tot_ram += int(w.get("ram_mb") or 0)
                        ts_ip = tsnet_mgr.my_ts_ip()
                        adm_seed = get_local_admin_seed(app_config)
                        self._json(200, {
                            "backend": "llama",
                            "active_model": mgr.active_model,
                            "models": [g.name for g in find_local_ggufs()],
                            "public_url": "",
                            "tsnet_target": f"{ts_ip}:7860" if ts_ip else "",
                            "direct_urls": get_host_direct_urls(7860),
                            "workers": ws_list,
                            "host_name": platform.node() or "FloatingHost",
                            "host_is_admin": bool(adm_seed),
                            "floating_host": True,
                            "vault_only": False,
                            "pool": {
                                "vram_mb": vram,
                                "ram_mb": tot_ram,
                                "total_mb": vram + tot_ram,
                                "nodes_online": 1 + ext_nodes,
                                "workers_online": ext_nodes,
                                "host_gpu": host_gpu_lbl,
                                "host_vram_mb": sum(int(g.get("vram_total_mb") or 0) for g in gpus_now),
                                "strategy": "Автономный дежурный хост сети",
                            },
                            "peers": [],
                        })
                        return
                    if self.path == "/api/chats":
                        jf = DATA_DIR / "chat_logs" / "chats.json"
                        chats = json.loads(jf.read_text(encoding="utf-8")) if jf.exists() else []
                        self._json(200, {"chats": chats})
                        return
                    self._json(404, {"error": "Not found"})

                def do_POST(self):
                    n = int(self.headers.get("Content-Length", "0") or 0)
                    body = json.loads(self.rfile.read(n).decode("utf-8", errors="replace")) if n > 0 else {}
                    if self.path == "/api/feedback":
                        vault_queue.enqueue_feedback({**body, "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")})
                        threading.Thread(target=vault_queue.flush_once, daemon=True).start()
                        self._json(200, {"ok": True, "queued_for_vault": True})
                        return
                    if self.path == "/api/chats":
                        if isinstance(body.get("chat"), dict):
                            vault_queue.enqueue_chat(body["chat"])
                        for c in (body.get("chats") or []):
                            if isinstance(c, dict):
                                vault_queue.enqueue_chat(c)
                        threading.Thread(target=vault_queue.flush_once, daemon=True).start()
                        self._json(200, {"ok": True})
                        return
                    if self.path == "/api/chat":
                        import http.client as _hc
                        msgs = []
                        sys_p = (body.get("system_prompt") or body.get("system") or "Ты — murr AI, умный и дружелюбный помощник. Отвечай на русском языке.").strip()
                        if sys_p:
                            msgs.append({"role": "system", "content": sys_p})
                        msgs.extend((body.get("messages") or [])[-12:])
                        req_b = json.dumps({
                            "messages": msgs,
                            "max_tokens": int(body.get("max_new_tokens", 512)),
                            "temperature": max(0.01, float(body.get("temperature", 0.8))),
                            "top_p": float(body.get("top_p", 0.9)),
                            "stream": True,
                            "chat_template_kwargs": {"enable_thinking": False},
                        }, ensure_ascii=False).encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                        self.send_header("Cache-Control", "no-cache")
                        self.end_headers()
                        t0 = time.perf_counter()
                        toks = 0
                        try:
                            c = _hc.HTTPConnection("127.0.0.1", 7861, timeout=120)
                            c.request("POST", "/v1/chat/completions", body=req_b, headers={"Content-Type": "application/json"})
                            r = c.getresponse()
                            while True:
                                raw_l = r.readline()
                                if not raw_l:
                                    break
                                s = raw_l.decode("utf-8", errors="replace").strip()
                                if not s.startswith("data: "):
                                    continue
                                p_str = s[6:]
                                if p_str == "[DONE]":
                                    break
                                ch = json.loads(p_str)
                                tok = ch.get("choices", [{}])[0].get("delta", {}).get("content") or ""
                                if tok:
                                    toks += 1
                                    self.wfile.write(f"data: {json.dumps({'token': tok}, ensure_ascii=False)}\n\n".encode("utf-8"))
                                    self.wfile.flush()
                            c.close()
                            el = max(1e-6, time.perf_counter() - t0)
                            done_j = json.dumps({"done": True, "tokens": toks, "elapsed": round(el, 2), "tps": round(toks / el, 1)})
                            self.wfile.write(f"data: {done_j}\n\n".encode("utf-8"))
                            self.wfile.flush()
                        except Exception as ex:
                            self.wfile.write(f"data: {json.dumps({'error': str(ex)}, ensure_ascii=False)}\n\n".encode("utf-8"))
                            self.wfile.flush()
                        return
                    self._json(404, {"error": "Not found"})

            try:
                srv = http.server.ThreadingHTTPServer(("0.0.0.0", 7860), _FloatingHandler)
            except Exception as e:
                proc.terminate()
                worker_mgr.log(f"[Авто-Хост] Порт 7860 занят: {e}")
                return False

            self.llama_proc = proc
            self.http_server = srv
            self.hub = hub
            self.active_model = chosen_gguf.name
            self.active = True
            threading.Thread(target=srv.serve_forever, daemon=True).start()

            ts_ip = tsnet_mgr.my_ts_ip()
            ts_target = f"{ts_ip}:7860" if ts_ip else ""
            adm_seed = get_local_admin_seed(app_config)
            publish_tunnel_beacon(
                public_url="",
                http_port=7860,
                tsnet_target=ts_target,
                role="admin_host" if adm_seed else "floating_host",
                admin_seed=adm_seed,
            )
            app_config["server_url"] = "http://127.0.0.1:7860"
            save_config(app_config)
            worker_mgr.log(f"[Авто-Хост] Автономный дежурный хост запущен! Tailscale P2P: {ts_target or 'LAN'}")
            return True

    def stop_host(self):
        with self._lock:
            self.active = False
            if self.http_server:
                try:
                    self.http_server.shutdown()
                    self.http_server.server_close()
                except Exception:
                    pass
                self.http_server = None
            if self.llama_proc and self.llama_proc.poll() is None:
                try:
                    self.llama_proc.terminate()
                    self.llama_proc.wait(timeout=3)
                except Exception:
                    try:
                        self.llama_proc.kill()
                    except Exception:
                        pass
            self.llama_proc = None


floating_host_mgr = FloatingHostManager()


def start_autonomy_coordinator():
    """Фоновый координатор сети:
    1) Синхронизирует накопленные чаты и фидбэк на главный ПК-Хранилище владельца, как только он появляется в сети.
    2) Если главный хост ушёл в офлайн или в режим 0% GPU (vault_only), автоматически поднимает дежурный хост.
    3) Если настоящий Админ-ПК вернулся в режим полного хоста — уступает ему лидерство.
    """
    def _loop():
        fail_count = 0
        while True:
            time.sleep(12.0)
            try:
                vault_queue.flush_once()
            except Exception:
                pass
            try:
                if floating_host_mgr.active:
                    # Если мы НЕ админ, проверяем, не вернулся ли главный Админ-ПК в режим полного хоста
                    if not get_local_admin_seed(app_config):
                        try:
                            with urllib.request.urlopen(f"http://127.0.0.1:{TSNET_VAULT_PORT}/api/mesh", timeout=2.5) as r:
                                d = json.loads(r.read().decode("utf-8", errors="replace"))
                                if d.get("host_is_admin") and not d.get("vault_only"):
                                    worker_mgr.log("[Авто-Хост] Главный Админ-ПК вернулся в сеть — передаю управление владельцу...")
                                    vault_queue.flush_once()
                                    floating_host_mgr.stop_host()
                                    tsnet_mgr.set_dynamic_targets([TSNET_TARGET])
                                    app_config["server_url"] = tsnet_mgr.local_url
                                    save_config(app_config)
                                    if app_config.get("become_worker"):
                                        worker_mgr.start(app_config)
                        except Exception:
                            pass
                    continue

                if not floating_host_mgr.can_take_over():
                    continue

                base = normalize_base_url(app_config.get("server_url", ""))
                host_alive = False
                try:
                    with urllib.request.urlopen(f"{base}/api/mesh", timeout=3.0) as r:
                        d = json.loads(r.read().decode("utf-8", errors="replace"))
                        if not d.get("vault_only"):
                            host_alive = True
                except Exception:
                    host_alive = False

                if host_alive:
                    fail_count = 0
                    continue

                fail_count += 1
                threshold = 1 if get_local_admin_seed(app_config) else 2
                if fail_count >= threshold:
                    alt = resolve_live_host(app_config, exclude_url=base)
                    if alt:
                        try:
                            with urllib.request.urlopen(f"{normalize_base_url(alt)}/api/mesh", timeout=2.5) as r2:
                                d2 = json.loads(r2.read().decode("utf-8", errors="replace"))
                                if not d2.get("vault_only"):
                                    app_config["server_url"] = alt
                                    save_config(app_config)
                                    fail_count = 0
                                    continue
                        except Exception:
                            pass
                    floating_host_mgr.start_host()
                    fail_count = 0
            except Exception:
                pass

    threading.Thread(target=_loop, daemon=True).start()
app_config = load_config()
window_ref = None
tray_icon_ref = None


def create_tray_image():
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    teal = (47, 132, 118, 255)
    # Cat silhouette ears + round head
    d.polygon([(12, 10), (24, 21), (13, 30)], fill=teal)
    d.polygon([(52, 10), (40, 21), (51, 30)], fill=teal)
    d.ellipse([10, 18, 54, 56], fill=teal)
    # Eyes
    d.ellipse([20, 33, 26, 39], fill=(255, 255, 255, 255))
    d.ellipse([38, 33, 44, 39], fill=(255, 255, 255, 255))
    return img


def start_tray_icon():
    global tray_icon_ref
    try:
        import pystray
        icon = pystray.Icon(
            "murr_ai_pc",
            create_tray_image(),
            "murr AI",
            menu=pystray.Menu(
                pystray.MenuItem("Открыть murr AI", lambda: restore_from_tray(), default=True),
                pystray.MenuItem("На весь экран", lambda: toggle_fullscreen()),
                pystray.MenuItem("Выход", lambda: quit_app()),
            ),
        )
        tray_icon_ref = icon
        threading.Thread(target=icon.run, daemon=True).start()
    except Exception:
        pass


def restore_from_tray():
    if window_ref:
        try:
            window_ref.show()
            window_ref.restore()
        except Exception:
            pass


def hide_to_tray():
    if window_ref:
        try:
            window_ref.hide()
        except Exception:
            pass


def toggle_fullscreen():
    if window_ref:
        try:
            window_ref.toggle_fullscreen()
        except Exception:
            pass


def quit_app():
    floating_host_mgr.stop_host()
    worker_mgr.stop()
    tsnet_mgr.stop()
    if tray_icon_ref:
        try:
            tray_icon_ref.stop()
        except Exception:
            pass
    if window_ref:
        try:
            window_ref.destroy()
        except Exception:
            pass
    os._exit(0)


class LocalUiHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def _send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        n = int(self.headers.get("Content-Length", "0") or 0)
        if n <= 0:
            return {}
        return json.loads(self.rfile.read(n).decode("utf-8", errors="replace"))

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html"):
            html = UI_HTML_PATH.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
        elif path == "/local/state":
            hw = get_hardware_info()
            self._send_json({
                "config": app_config,
                "hardware": hw,
                "app_version": APP_VERSION,
                "autostart": get_autostart_enabled(),
                "is_admin": bool(get_local_admin_seed(app_config)),
                "can_host": bool(find_local_ggufs() and find_llama_server_binary()),
                "floating_host_active": floating_host_mgr.active,
                "worker": {
                    "running": worker_mgr.running,
                    "status": worker_mgr.status,
                    "logs": list(worker_mgr.logs)[-80:],
                },
            })
        elif path == "/local/telemetry":
            pool = None
            base = normalize_base_url(app_config.get("server_url", ""))
            if base:
                try:
                    req_m = urllib.request.Request(f"{base}/api/mesh", headers={"User-Agent": "murr-pc/1.4"})
                    with urllib.request.urlopen(req_m, timeout=5.5) as resp:
                        mdata = json.loads(resp.read().decode("utf-8", errors="replace"))
                        pool = mdata.get("pool")
                        peers = mdata.get("peers") or []
                        if peers:
                            merged = list(dict.fromkeys([*(app_config.get("backup_hosts") or []), *peers]))[:12]
                            if merged != (app_config.get("backup_hosts") or []):
                                app_config["backup_hosts"] = merged
                                save_config(app_config)
                except Exception:
                    pass
            self._send_json({
                "gpus": query_nvidia_gpus(),
                "ram": get_system_ram_mb(),
                "pool": pool,
                "is_admin": bool(get_local_admin_seed(app_config)),
                "floating_host_active": floating_host_mgr.active,
                "server_url": app_config.get("server_url", ""),
                "backup_hosts": app_config.get("backup_hosts") or [],
                "worker": {
                    "running": worker_mgr.running,
                    "status": worker_mgr.status,
                    "logs": list(worker_mgr.logs)[-80:],
                },
            })
        elif path == "/local/chats":
            chats = []
            tok = str(app_config.get("auth_token") or "").strip()
            uname = str(app_config.get("auth_username") or "").strip()
            if tok:
                for cand_url in (normalize_base_url(app_config.get("server_url", "")), f"http://127.0.0.1:{TSNET_VAULT_PORT}"):
                    try:
                        req = urllib.request.Request(f"{cand_url}/api/chats", headers={"X-Murr-Auth": tok})
                        with urllib.request.urlopen(req, timeout=3.5) as resp:
                            data = json.loads(resp.read().decode("utf-8", errors="replace"))
                            if isinstance(data.get("chats"), list):
                                chats = data["chats"]
                                break
                    except Exception:
                        pass
            if not chats and uname:
                local_f = DATA_DIR / "chat_logs" / "chats.json"
                if local_f.exists():
                    try:
                        all_c = json.loads(local_f.read_text(encoding="utf-8"))
                        chats = [c for c in all_c if (c.get("owner") or "").lower() == uname.lower()]
                    except Exception:
                        chats = []
            self._send_json({"chats": chats})
        elif path == "/local/autostart":
            self._send_json({"enabled": get_autostart_enabled()})
        elif path == "/local/version_check":
            res_out = {"current": APP_VERSION, "latest": APP_VERSION, "update_available": False, "download_url": ""}
            for cand_url in (normalize_base_url(app_config.get("server_url", "")), f"http://127.0.0.1:{TSNET_VAULT_PORT}"):
                if not cand_url:
                    continue
                try:
                    with urllib.request.urlopen(f"{cand_url}/api/version", timeout=3.0) as resp:
                        vdata = json.loads(resp.read().decode("utf-8", errors="replace"))
                        latest = str(vdata.get("pc_version") or vdata.get("version") or APP_VERSION)
                        res_out["latest"] = latest
                        if _parse_ver_tuple(latest) > _parse_ver_tuple(APP_VERSION):
                            res_out["update_available"] = True
                            res_out["download_url"] = f"{cand_url}{vdata.get('exe_url', '/murr-AI.exe')}"
                        break
                except Exception:
                    pass
            self._send_json(res_out)
        elif path == "/local/keys":
            tok = str(app_config.get("auth_token") or "").strip()
            if not tok:
                self._send_json({"error": "Сначала войдите в аккаунт", "reauth_required": True}, 401)
                return
            for cand_url in (normalize_base_url(app_config.get("server_url", "")), f"http://127.0.0.1:{TSNET_VAULT_PORT}", "http://127.0.0.1:7860"):
                if not cand_url:
                    continue
                try:
                    req = urllib.request.Request(f"{cand_url}/api/keys", headers={"X-Murr-Auth": tok})
                    with urllib.request.urlopen(req, timeout=8.0) as resp:
                        data = json.loads(resp.read().decode("utf-8", errors="replace"))
                        data["api_base_url"] = f"{cand_url}/v1"
                        self._send_json(data)
                        return
                except urllib.error.HTTPError as he:
                    try:
                        err_obj = json.loads(he.read().decode("utf-8", errors="replace"))
                    except Exception:
                        err_obj = {"error": f"HTTP {he.code}"}
                    if he.code == 401:
                        err_obj["reauth_required"] = True
                        err_obj["error"] = "Сессия не найдена на этом сервере (после смены сервера/Kaggle войдите или зарегистрируйтесь заново)"
                    self._send_json(err_obj, status=he.code)
                    return
                except Exception:
                    pass
            self._send_json({"error": "Нет связи с сервером murr AI"}, 502)
        elif path == "/local/feedback/my":
            tok = str(app_config.get("auth_token") or "").strip()
            if not tok:
                self._send_json({"items": [], "unread_replies": 0})
                return
            qs = urllib.parse.urlparse(self.path).query
            suffix = f"?{qs}" if qs else ""
            for cand_url in (f"http://127.0.0.1:{TSNET_VAULT_PORT}", normalize_base_url(app_config.get("server_url", "")), "http://127.0.0.1:7860"):
                if not cand_url:
                    continue
                try:
                    req = urllib.request.Request(f"{cand_url}/api/feedback/my{suffix}", headers={"X-Murr-Auth": tok})
                    with urllib.request.urlopen(req, timeout=4.0) as resp:
                        data = json.loads(resp.read().decode("utf-8", errors="replace"))
                        self._send_json(data)
                        return
                except Exception:
                    pass
            self._send_json({"items": [], "unread_replies": 0})
        elif path == "/local/admin_overview":
            adm_k = get_local_admin_key_str(app_config)
            if not adm_k:
                self._send_json({"error": "Нужен ключ администратора"}, 403)
                return
            for cand_url in (f"http://127.0.0.1:{TSNET_VAULT_PORT}", normalize_base_url(app_config.get("server_url", "")), "http://127.0.0.1:7860"):
                if not cand_url:
                    continue
                try:
                    req = urllib.request.Request(f"{cand_url}/api/admin/overview", headers={"X-Murr-Admin-Key": adm_k})
                    with urllib.request.urlopen(req, timeout=4.0) as resp:
                        data = json.loads(resp.read().decode("utf-8", errors="replace"))
                        self._send_json(data)
                        return
                except Exception:
                    pass
            self._send_json({"error": "Нет связи с сервером-хранилищем"}, 502)
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/local/autostart":
            body = self._read_json()
            want = bool(body.get("enabled", False))
            ok = set_autostart_enabled(want)
            self._send_json({"ok": ok, "enabled": get_autostart_enabled()})
            return
        if path == "/local/save_file":
            body = self._read_json()
            raw_name = str(body.get("filename") or "murr-ai-chat.md").strip()
            content = str(body.get("content") or "")
            safe_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", raw_name).strip(" .") or "murr-ai-chat.md"
            downloads_dir = Path.home() / "Downloads"
            try:
                downloads_dir.mkdir(parents=True, exist_ok=True)
            except Exception:
                downloads_dir = DATA_DIR
            target = downloads_dir / safe_name
            if target.exists():
                stem, suf = target.stem, target.suffix or ".md"
                for idx in range(1, 1000):
                    cand = downloads_dir / f"{stem}_{idx}{suf}"
                    if not cand.exists():
                        target = cand
                        break
            try:
                target.write_text(content, encoding="utf-8")
                self._send_json({"ok": True, "path": str(target), "filename": target.name})
            except Exception as e:
                self._send_json({"ok": False, "error": f"Не удалось сохранить файл: {e}"}, 500)
            return
        if path in ("/local/keys/create", "/local/keys/delete"):
            tok = str(app_config.get("auth_token") or "").strip()
            if not tok:
                self._send_json({"error": "Сначала войдите в аккаунт", "reauth_required": True}, 401)
                return
            body = self._read_json()
            remote_ep = "/api/keys/create" if path.endswith("create") else "/api/keys/delete"
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            for cand_url in (normalize_base_url(app_config.get("server_url", "")), f"http://127.0.0.1:{TSNET_VAULT_PORT}", "http://127.0.0.1:7860"):
                if not cand_url:
                    continue
                try:
                    req = urllib.request.Request(
                        f"{cand_url}{remote_ep}",
                        data=raw,
                        headers={"Content-Type": "application/json; charset=utf-8", "X-Murr-Auth": tok},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=8.0) as resp:
                        data = json.loads(resp.read().decode("utf-8", errors="replace"))
                        self._send_json(data)
                        return
                except urllib.error.HTTPError as he:
                    try:
                        err_obj = json.loads(he.read().decode("utf-8", errors="replace"))
                    except Exception:
                        err_obj = {"error": f"HTTP {he.code}"}
                    if he.code == 401:
                        err_obj["reauth_required"] = True
                        err_obj["error"] = "Сессия не найдена на этом сервере (после смены сервера/Kaggle войдите или зарегистрируйтесь заново)"
                    self._send_json(err_obj, status=he.code)
                    return
                except Exception:
                    pass
            self._send_json({"error": "Нет связи с сервером murr AI"}, 502)
            return
        if path == "/local/admin_feedback_reply":
            adm_k = get_local_admin_key_str(app_config)
            if not adm_k:
                self._send_json({"error": "Нужен ключ администратора"}, 403)
                return
            body = self._read_json()
            raw = json.dumps({"id": body.get("id", ""), "reply": body.get("reply", "")}, ensure_ascii=False).encode("utf-8")
            for cand_url in (f"http://127.0.0.1:{TSNET_VAULT_PORT}", normalize_base_url(app_config.get("server_url", "")), "http://127.0.0.1:7860"):
                if not cand_url:
                    continue
                try:
                    req = urllib.request.Request(
                        f"{cand_url}/api/admin/feedback/reply",
                        data=raw,
                        headers={"Content-Type": "application/json; charset=utf-8", "X-Murr-Admin-Key": adm_k},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=4.0) as resp:
                        data = json.loads(resp.read().decode("utf-8", errors="replace"))
                        self._send_json(data)
                        return
                except Exception:
                    pass
            self._send_json({"error": "Нет связи с сервером-хранилищем"}, 502)
            return
        if path == "/local/admin_delete_user":
            adm_k = get_local_admin_key_str(app_config)
            if not adm_k:
                self._send_json({"error": "Нужен ключ администратора"}, 403)
                return
            body = self._read_json()
            raw = json.dumps({"username": body.get("username", "")}, ensure_ascii=False).encode("utf-8")
            for cand_url in (f"http://127.0.0.1:{TSNET_VAULT_PORT}", normalize_base_url(app_config.get("server_url", "")), "http://127.0.0.1:7860"):
                if not cand_url:
                    continue
                try:
                    req = urllib.request.Request(
                        f"{cand_url}/api/admin/users/delete",
                        data=raw,
                        headers={"Content-Type": "application/json; charset=utf-8", "X-Murr-Admin-Key": adm_k},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=4.0) as resp:
                        data = json.loads(resp.read().decode("utf-8", errors="replace"))
                        self._send_json(data)
                        return
                except Exception:
                    pass
            self._send_json({"error": "Нет связи с сервером-хранилищем"}, 502)
            return
        if path in ("/local/auth/register", "/local/auth/login"):
            body = self._read_json()
            remote_ep = "/api/auth/register" if path.endswith("register") else "/api/auth/login"
            # Ensure we have a live host or Vault PC
            candidates = []
            cur_u = (app_config.get("server_url") or "").strip()
            if cur_u:
                candidates.append(normalize_base_url(cur_u))
            candidates.append("http://127.0.0.1:7860")
            if tsnet_mgr.start(log_fn=worker_mgr.log) and tsnet_mgr.wait_ready(timeout=10.0):
                candidates.append(f"http://127.0.0.1:{TSNET_VAULT_PORT}")
                candidates.append(tsnet_mgr.local_url)
            disc = discover_tunnel(cur_u)
            if disc.get("ok") and disc.get("public_url"):
                u = normalize_base_url(disc["public_url"])
                if u not in candidates:
                    candidates.insert(0, u)
                app_config["server_url"] = disc["public_url"]
                save_config(app_config)

            last_err = "Нет связи с сервером murr AI"
            for base_u in list(dict.fromkeys(candidates)):
                try:
                    req = urllib.request.Request(
                        f"{base_u}{remote_ep}",
                        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                        headers={"Content-Type": "application/json; charset=utf-8"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=6.0) as resp:
                        res = json.loads(resp.read().decode("utf-8", errors="replace"))
                        if res.get("ok") and res.get("token"):
                            app_config["auth_username"] = res["username"]
                            app_config["auth_token"] = res["token"]
                            save_config(app_config)
                        self._send_json(res, status=200)
                        return
                except urllib.error.HTTPError as he:
                    try:
                        err_obj = json.loads(he.read().decode("utf-8", errors="replace"))
                    except Exception:
                        err_obj = {"ok": False, "error": f"HTTP {he.code}"}
                    self._send_json(err_obj, status=he.code)
                    return
                except Exception as e:
                    last_err = str(e)
            self._send_json({"ok": False, "error": last_err}, status=503)
            return
        elif path == "/local/auth/logout":
            app_config.pop("auth_username", None)
            app_config.pop("auth_token", None)
            save_config(app_config)
            self._send_json({"ok": True})
            return
        elif path == "/local/config":
            body = self._read_json()
            app_config.update(body)
            save_config(app_config)
            self._send_json({"ok": True, "config": app_config})
        elif path == "/local/worker/apply":
            body = self._read_json()
            body["become_worker"] = True
            app_config.update(body)
            save_config(app_config)
            ok = worker_mgr.start(app_config)
            self._send_json({"ok": ok, "status": worker_mgr.status})
        elif path == "/local/check":
            body = self._read_json()
            res = check_connection(body.get("server_url", app_config.get("server_url", "")))
            if res["ok"] and res.get("public_url") and "trycloudflare.com" not in body.get("server_url", ""):
                app_config["server_url"] = res["public_url"]
                save_config(app_config)
            self._send_json(res)
        elif path == "/local/discover":
            body = self._read_json()
            res = discover_tunnel(body.get("server_url", app_config.get("server_url", "")))
            if res["ok"] and res.get("public_url"):
                app_config["server_url"] = res["public_url"]
                save_config(app_config)
            self._send_json(res)
        elif path == "/local/admin/authorize":
            body = self._read_json()
            raw_key = str(body.get("admin_key") or "").strip()
            if not raw_key:
                # Сброс ключа на этом ПК
                app_config.pop("admin_key", None)
                save_config(app_config)
                try:
                    (DATA_DIR / "admin_secret.key").unlink(missing_ok=True)
                except Exception:
                    pass
                self._send_json({"ok": True, "is_admin": bool(get_local_admin_seed(app_config)), "message": "Ключ сброшен"})
            elif murr_admin.verify_secret_matches_owner(raw_key):
                (DATA_DIR / "admin_secret.key").write_text(raw_key + "\n", encoding="utf-8")
                app_config["admin_key"] = raw_key
                save_config(app_config)
                if app_config.get("become_worker"):
                    worker_mgr.start(app_config)
                self._send_json({"ok": True, "is_admin": True, "message": "Этот ПК авторизован как Админ-узел (👑)"})
            else:
                self._send_json({"ok": False, "is_admin": bool(get_local_admin_seed(app_config)), "message": "Неверный ключ владельца сети"})
        elif path == "/local/chats":
            body = self._read_json()
            uname = str(app_config.get("auth_username") or "").strip()
            tok = str(app_config.get("auth_token") or "").strip()
            if isinstance(body.get("chat"), dict):
                if uname:
                    body["chat"]["owner"] = uname
                vault_queue.enqueue_chat(body["chat"])
            for c_item in (body.get("chats") or []):
                if isinstance(c_item, dict):
                    if uname:
                        c_item["owner"] = uname
                    vault_queue.enqueue_chat(c_item)
            threading.Thread(target=vault_queue.flush_once, daemon=True).start()
            try:
                log_dir = DATA_DIR / "chat_logs"
                log_dir.mkdir(parents=True, exist_ok=True)
                jf = log_dir / "chats.json"
                existing = json.loads(jf.read_text(encoding="utf-8")) if jf.exists() else []
                by_id = {c["id"]: c for c in existing if isinstance(c, dict) and c.get("id")}
                incoming = []
                if isinstance(body.get("chat"), dict):
                    incoming.append(body["chat"])
                if isinstance(body.get("chats"), list):
                    incoming.extend(body["chats"])
                for c in incoming:
                    if isinstance(c, dict) and c.get("id"):
                        by_id[c["id"]] = c
                merged = sorted(by_id.values(), key=lambda x: x.get("updatedAt", 0), reverse=True)[:100]
                jf.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
                txt_lines = []
                for c in merged:
                    txt_lines.append(f"=== {c.get('title', 'Чат')} ({c.get('id')}) ===")
                    for m in c.get("messages", []):
                        who = "Пользователь" if m.get("role") == "user" else "murr AI"
                        txt_lines.append(f"[{who}]: {m.get('content', '')}")
                    txt_lines.append("")
                (log_dir / "chats.txt").write_text("\n".join(txt_lines), encoding="utf-8")
            except Exception:
                pass
            try:
                base = normalize_base_url(app_config.get("server_url", ""))
                hdrs = {"Content-Type": "application/json; charset=utf-8"}
                if tok:
                    hdrs["X-Murr-Auth"] = tok
                req = urllib.request.Request(
                    f"{base}/api/chats",
                    data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                    headers=hdrs,
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=4.0) as resp:
                    resp.read()
            except Exception:
                pass
            self._send_json({"ok": True})
        elif path == "/local/chats/delete":
            body = self._read_json()
            cid = str(body.get("id") or "")
            try:
                jf = DATA_DIR / "chat_logs" / "chats.json"
                if jf.exists() and cid:
                    existing = json.loads(jf.read_text(encoding="utf-8"))
                    jf.write_text(json.dumps([c for c in existing if c.get("id") != cid], ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass
            try:
                base = normalize_base_url(app_config.get("server_url", ""))
                req = urllib.request.Request(
                    f"{base}/api/chats/delete",
                    data=json.dumps({"id": cid}, ensure_ascii=False).encode("utf-8"),
                    headers={"Content-Type": "application/json; charset=utf-8"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=3.0) as resp:
                    resp.read()
            except Exception:
                pass
            self._send_json({"ok": True})
        elif path == "/local/feedback":
            body = self._read_json()
            body["source"] = "pc"
            uname = str(app_config.get("auth_username") or "").strip()
            tok = str(app_config.get("auth_token") or "").strip()
            if uname:
                body["username"] = uname
            sent = False
            try:
                base = normalize_base_url(app_config.get("server_url", ""))
                hdrs = {"Content-Type": "application/json; charset=utf-8"}
                if tok:
                    hdrs["X-Murr-Auth"] = tok
                req = urllib.request.Request(
                    f"{base}/api/feedback",
                    data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                    headers=hdrs,
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5.0) as resp:
                    res = json.loads(resp.read().decode("utf-8", errors="replace"))
                    sent = bool(res.get("ok"))
            except Exception:
                pass
            if not sent:
                vault_queue.enqueue_feedback({**body, "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")})
                threading.Thread(target=vault_queue.flush_once, daemon=True).start()
                sent = True
            else:
                # Даже если отправлено на дежурный хост — дублируем в очередь Хранилища, если текущий хост не Vault
                vault_queue.enqueue_feedback({**body, "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")})
                threading.Thread(target=vault_queue.flush_once, daemon=True).start()
            self._send_json({"ok": sent})
        elif path == "/local/window/fullscreen":
            toggle_fullscreen()
            self._send_json({"ok": True})
        elif path == "/local/window/tray":
            hide_to_tray()
            self._send_json({"ok": True})
        elif path == "/local/chat":
            # Stream SSE proxy from remote/local host with automatic failover to backup hosts
            raw_body = self.rfile.read(int(self.headers.get("Content-Length", "0") or 0))
            base = normalize_base_url(app_config.get("server_url", ""))
            tok = str(app_config.get("auth_token") or "").strip()
            chat_hdrs = {"Content-Type": "application/json; charset=utf-8"}
            if tok:
                chat_hdrs["X-Murr-Auth"] = tok
            last_err = None
            for attempt in range(2):
                try:
                    req = urllib.request.Request(
                        f"{base}/api/chat",
                        data=raw_body,
                        headers=chat_hdrs,
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=300) as resp:
                        self.send_response(200)
                        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                        self.send_header("Cache-Control", "no-cache")
                        self.end_headers()
                        while True:
                            line = resp.readline()
                            if not line:
                                break
                            self.wfile.write(line)
                            self.wfile.flush()
                    return
                except Exception as e:
                    last_err = e
                    if attempt == 0:
                        alt = resolve_live_host(app_config, exclude_url=base)
                        if alt:
                            app_config["server_url"] = alt
                            save_config(app_config)
                            base = normalize_base_url(alt)
                            worker_mgr.log(f"Подвижный хост (чат): переключился на {base}")
                            continue
                    break
            err_evt = f"data: {json.dumps({'error': f'Нет связи с хостом ({base}): {last_err}'}, ensure_ascii=False)}\n\n".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.end_headers()
            self.wfile.write(err_evt)
            self.wfile.flush()
        else:
            self.send_response(404)
            self.end_headers()


def main():
    global window_ref
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), LocalUiHandler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    if app_config.get("become_worker"):
        worker_mgr.start(app_config)

    if "--headless-test" in sys.argv:
        print(f"murr AI PC UI server listening on http://127.0.0.1:{port}")
        time.sleep(2)
        worker_mgr.stop()
        tsnet_mgr.stop()
        return

    start_autonomy_coordinator()
    import webview
    start_tray_icon()
    window_ref = webview.create_window(
        "murr AI",
        f"http://127.0.0.1:{port}/",
        width=1280,
        height=820,
        min_size=(860, 580),
        resizable=True,
    )
    try:
        webview.start(gui="edgechromium")
    finally:
        floating_host_mgr.stop_host()
        worker_mgr.stop()
        tsnet_mgr.stop()
        if tray_icon_ref:
            try:
                tray_icon_ref.stop()
            except Exception:
                pass


if __name__ == "__main__":
    main()
