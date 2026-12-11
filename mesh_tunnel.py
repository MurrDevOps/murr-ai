"""WebSocket обратный туннель (/ws/worker) + автозапуск Cloudflare Tunnel.

Позволяет Android MeshWorker.apk (и другим ПК) подключаться к главному ПК
по ОДНОЙ ссылке (локальный IP, Tailscale или публичный https://...trycloudflare.com)
через WebSocket поверх того же порта 7860 — без проброса портов и без Tailscale.

Протокол поверх WebSocket (/ws/worker):
- TEXT-фреймы (JSON):
    Worker -> PC: {"type": "register", "name": "...", "ram_mb": 2048, "threads": 4}
    PC -> Worker: {"type": "registered", "id": "...", "addr": "127.0.0.1:50123"}
    PC -> Worker: {"type": "open", "cid": 1}
    Любая сторона: {"type": "close", "cid": 1}
- BINARY-фреймы:
    4 байта big-endian uint32 (cid) + сырые байты TCP-трафика ggml-rpc.
"""
import base64
import hashlib
import json
import os
import platform
import re
import socket
import struct
import subprocess
import threading
import time
import urllib.request
import uuid
from pathlib import Path

try:
    import murr_admin
except Exception:
    murr_admin = None

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
TRY_CF_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
MURR_BEACON_TOPIC = "murr_ai_beacon_9f4c2e71b8d3a605"
_WIN_SUBPROC_KWARGS = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}


def get_host_direct_urls(http_port: int) -> list[str]:
    """Собирает прямые P2P/LAN/Tailscale адреса этого ПК (для минимального пинга без крюка Cloudflare)."""
    urls: list[str] = []
    # 1. Tailscale IPv4 (если Tailscale запущен и авторизован)
    try:
        out = subprocess.check_output(
            ["tailscale", "ip", "-4"],
            stderr=subprocess.DEVNULL,
            timeout=2,
            text=True,
            **_WIN_SUBPROC_KWARGS,
        ).strip()
        for line in out.splitlines():
            ip = line.strip()
            if ip and ip.startswith("100."):
                u = f"http://{ip}:{http_port}"
                if u not in urls:
                    urls.append(u)
    except Exception:
        pass
    # 2. LAN / VPN IPv4 адреса (кроме loopback, APIPA и VirtualBox host-only)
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
    for ip in sorted(ips):
        if ip.startswith(("127.", "169.254.", "192.168.56.")):
            continue
        u = f"http://{ip}:{http_port}"
        if u not in urls:
            urls.append(u)
    return urls


def publish_tunnel_beacon(
    public_url: str = "",
    http_port: int = 7860,
    tsnet_target: str = "",
    role: str = "host",
    admin_seed: bytes | None = None,
    policy: dict | None = None,
) -> bool:
    """Публикует актуальный адрес хоста (Tailscale P2P tsnet_target, Cloudflare URL, LAN) и криптоподпись админа в маяк."""
    pub_clean = (public_url or "").strip()
    if pub_clean and not TRY_CF_RE.fullmatch(pub_clean) and not pub_clean.startswith("http"):
        pub_clean = ""
    direct = get_host_direct_urls(http_port)
    if not tsnet_target:
        for u in direct:
            if u.startswith("http://100."):
                tsnet_target = u[len("http://"):]
                break
    if not pub_clean and not tsnet_target and not direct:
        return False
    try:
        host_name = platform.node() or "murr-host"
        body = {
            "public_url": pub_clean,
            "tsnet_target": tsnet_target,
            "direct_urls": direct,
            "host": host_name,
            "role": role,
            "is_admin": bool(admin_seed),
            "ts": int(time.time()),
        }
        if admin_seed and murr_admin:
            body["admin_proof"] = murr_admin.make_admin_node_proof(admin_seed, host_name)
        if policy:
            body["policy"] = policy
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            f"https://ntfy.sh/{MURR_BEACON_TOPIC}",
            data=payload,
            headers={"Cache": "yes", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            return 200 <= resp.status < 300
    except Exception as e:
        print(f"[Beacon] Не удалось опубликовать маяк: {e}")
        return False


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError("WebSocket closed")
        buf.extend(chunk)
    return bytes(buf)


def ws_recv_frame(sock: socket.socket):
    """Читает одно полное WebSocket-сообщение (собирает фрагментированные фреймы). Возвращает (opcode, payload_bytes)."""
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


def ws_send_frame(sock: socket.socket, opcode: int, payload: bytes, lock: threading.Lock):
    """Отправляет серверный (немаскированный) WebSocket-фрейм."""
    length = len(payload)
    header = bytearray([0x80 | (opcode & 0x0F)])
    if length < 126:
        header.append(length)
    elif length < 65536:
        header.append(126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", length))
    with lock:
        sock.sendall(bytes(header) + payload)


class WsWorkerHub:
    def __init__(self, on_change=None):
        self.on_change = on_change
        self._lock = threading.Lock()
        self._workers = {}  # worker_id -> dict
        self._banned_names: set[str] = set()

    def kick_worker(self, target_id_or_addr: str, ban_name: bool = False) -> bool:
        kicked = False
        sock_to_close = None
        with self._lock:
            for wid, w in list(self._workers.items()):
                if wid == target_id_or_addr or w.get("addr") == target_id_or_addr or w.get("name") == target_id_or_addr:
                    if ban_name and w.get("name"):
                        self._banned_names.add(w["name"])
                    sock_to_close = w.get("sock")
                    kicked = True
                    break
        if sock_to_close:
            try:
                sock_to_close.close()
            except Exception:
                pass
        return kicked

    def list_workers(self):
        with self._lock:
            return [
                {
                    "id": w["id"],
                    "name": w["name"],
                    "hostname": w.get("hostname", ""),
                    "addr": w["addr"],
                    "mode": "tunnel",
                    "ram_mb": w["ram_mb"],
                    "mem_type": w.get("mem_type", "ram"),
                    "threads": w["threads"],
                    "is_admin": bool(w.get("is_admin", False)),
                    "can_host": bool(w.get("can_host", False)),
                    "ts_target": w.get("ts_target", ""),
                    "rtt_ms": round(float(w.get("rtt_ms", 15.0)), 1),
                    "online": True,
                }
                for w in self._workers.values()
            ]

    def _notify_change(self):
        if self.on_change:
            threading.Thread(target=self.on_change, daemon=True).start()

    def handle_upgrade(self, handler):
        """Обрабатывает HTTP Upgrade: websocket на /ws/worker."""
        key = handler.headers.get("Sec-WebSocket-Key")
        if not key:
            handler.send_response(400)
            handler.end_headers()
            return

        accept = base64.b64encode(
            hashlib.sha1((key.strip() + WS_GUID).encode("ascii")).digest()
        ).decode("ascii")

        resp = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
        ).encode("ascii")
        sock = handler.connection
        sock.sendall(resp)
        sock.settimeout(90.0)
        self._serve_worker_ws(sock)

    def _serve_worker_ws(self, sock: socket.socket):
        send_lock = threading.Lock()
        worker_id = None
        listener = None
        streams = {}       # cid -> socket
        streams_lock = threading.Lock()
        next_cid = [1]

        def send_json(obj):
            ws_send_frame(sock, 0x1, json.dumps(obj, ensure_ascii=False).encode("utf-8"), send_lock)

        def send_bin(cid: int, data: bytes):
            ws_send_frame(sock, 0x2, struct.pack("!I", cid) + data, send_lock)

        def close_stream(cid: int, notify_remote: bool):
            with streams_lock:
                s = streams.pop(cid, None)
            if s:
                try:
                    s.close()
                except Exception:
                    pass
            if notify_remote:
                try:
                    send_json({"type": "close", "cid": cid})
                except Exception:
                    pass

        def local_reader(cid: int, local_sock: socket.socket):
            try:
                while True:
                    chunk = local_sock.recv(16384)
                    if not chunk:
                        break
                    send_bin(cid, chunk)
            except Exception:
                pass
            finally:
                close_stream(cid, notify_remote=True)

        def accept_loop(srv: socket.socket):
            while True:
                try:
                    c_sock, _ = srv.accept()
                except Exception:
                    break
                with streams_lock:
                    cid = next_cid[0]
                    next_cid[0] += 1
                    streams[cid] = c_sock
                try:
                    send_json({"type": "open", "cid": cid})
                except Exception:
                    close_stream(cid, notify_remote=False)
                    break
                # Небольшая пауза, чтобы воркер успел открыть локальный сокет до первого пакета
                def _delayed_start(c_id=cid, s=c_sock):
                    import time as _t
                    _t.sleep(0.15)
                    local_reader(c_id, s)
                threading.Thread(target=_delayed_start, daemon=True).start()

        try:
            alive_flag = [True]
            last_ping_sent = [0.0]

            def ping_loop():
                import time as _t
                while alive_flag[0]:
                    _t.sleep(28.0)
                    if not alive_flag[0]:
                        break
                    try:
                        last_ping_sent[0] = _t.perf_counter()
                        ws_send_frame(sock, 0x9, b"keepalive", send_lock)
                    except Exception:
                        break

            threading.Thread(target=ping_loop, daemon=True).start()

            while True:
                opcode, payload = ws_recv_frame(sock)
                if opcode == 0x8:  # Close
                    break
                if opcode == 0x9:  # Ping
                    ws_send_frame(sock, 0xA, payload, send_lock)
                    continue
                if opcode == 0xA:  # Pong
                    if worker_id and last_ping_sent[0] > 0:
                        rtt = (time.perf_counter() - last_ping_sent[0]) * 1000.0
                        with self._lock:
                            if worker_id in self._workers:
                                self._workers[worker_id]["rtt_ms"] = rtt
                    continue

                if opcode == 0x1:  # Text JSON
                    msg = json.loads(payload.decode("utf-8", errors="replace"))
                    mtype = msg.get("type")
                    if mtype == "register" and worker_id is None:
                        name = str(msg.get("name") or "Worker")[:40]
                        with self._lock:
                            if name in self._banned_names:
                                send_json({"type": "error", "error": "Узел заблокирован администратором"})
                                break
                        worker_id = uuid.uuid4().hex[:10]
                        ram_mb = max(256, int(msg.get("ram_mb", 2048)))
                        threads = max(1, int(msg.get("threads", 4)))
                        mem_type = str(msg.get("mem_type") or ("vram" if "CUDA" in name.upper() or "VRAM" in name.upper() or "VULKAN" in name.upper() else "ram")).lower()
                        if mem_type not in ("vram", "ram"):
                            mem_type = "ram"
                        proof = msg.get("admin_proof")
                        is_adm = bool(murr_admin and isinstance(proof, dict) and murr_admin.verify_admin_node_proof(proof))
                        can_host = bool(msg.get("can_host", False))
                        ts_target = str(msg.get("ts_target") or "")[:64]
                        worker_hostname = str(msg.get("hostname") or "").strip()[:64]

                        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                        listener.bind(("127.0.0.1", 0))
                        listener.listen(16)
                        local_port = listener.getsockname()[1]
                        addr = f"127.0.0.1:{local_port}"

                        stale_socks = []
                        with self._lock:
                            # Удаляем устаревшие дубликаты того же устройства при переподключении
                            for old_id, old_w in list(self._workers.items()):
                                if old_w.get("name", "").lower() == name.lower():
                                    stale_socks.append(old_w.get("sock"))
                                    self._workers.pop(old_id, None)
                            self._workers[worker_id] = {
                                "id": worker_id,
                                "name": name,
                                "hostname": worker_hostname,
                                "addr": addr,
                                "ram_mb": ram_mb,
                                "mem_type": mem_type,
                                "threads": threads,
                                "is_admin": is_adm,
                                "can_host": can_host,
                                "ts_target": ts_target,
                                "rtt_ms": 5.0 if mem_type == "vram" else 25.0,
                                "sock": sock,
                            }
                        for ss in stale_socks:
                            try:
                                if ss:
                                    ss.close()
                            except Exception:
                                pass
                        last_ping_sent[0] = time.perf_counter()
                        try:
                            ws_send_frame(sock, 0x9, b"probe", send_lock)
                        except Exception:
                            pass
                        send_json({"type": "registered", "id": worker_id, "addr": addr, "is_admin": is_adm})
                        threading.Thread(target=accept_loop, args=(listener,), daemon=True).start()
                        self._notify_change()
                    elif mtype == "close":
                        cid = int(msg.get("cid", 0))
                        close_stream(cid, notify_remote=False)

                elif opcode == 0x2:  # Binary data
                    if len(payload) < 4:
                        continue
                    cid = struct.unpack("!I", payload[:4])[0]
                    data = payload[4:]
                    with streams_lock:
                        target = streams.get(cid)
                    if target and data:
                        try:
                            target.sendall(data)
                        except Exception:
                            close_stream(cid, notify_remote=True)
        except Exception:
            pass
        finally:
            alive_flag[0] = False
            if listener:
                try:
                    listener.close()
                except Exception:
                    pass
            with streams_lock:
                for s in list(streams.values()):
                    try:
                        s.close()
                    except Exception:
                        pass
                streams.clear()
            if worker_id:
                with self._lock:
                    existed = self._workers.pop(worker_id, None) is not None
                if existed:
                    self._notify_change()


class CloudflareTunnel:
    """Запускает cloudflared.exe tunnel --url http://127.0.0.1:<port>, ловит ссылку и публикует в облачный маяк."""

    def __init__(self, binary_path: Path, local_port: int, admin_seed: bytes | None = None, get_role_fn=None):
        self.binary_path = binary_path
        self.local_port = local_port
        self.admin_seed = admin_seed
        self.get_role_fn = get_role_fn
        self.url = ""
        self.proc = None
        self._stopped = False

    def _publish(self):
        role = self.get_role_fn() if self.get_role_fn else "host"
        if role == "vault_only":
            return
        publish_tunnel_beacon(self.url, self.local_port, role=role, admin_seed=self.admin_seed)

    def start(self):
        if not self.binary_path.exists():
            return
        self._stopped = False
        self._spawn()
        threading.Thread(target=self._keeper_loop, daemon=True).start()

    def _spawn(self):
        self.url = ""
        cmd = [
            str(self.binary_path),
            "tunnel",
            "--url", f"http://127.0.0.1:{self.local_port}",
            "--no-autoupdate",
        ]
        self.proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            **_WIN_SUBPROC_KWARGS,
        )
        threading.Thread(target=self._watch_stderr, args=(self.proc,), daemon=True).start()

    def _watch_stderr(self, proc):
        if not proc or not proc.stderr:
            return
        for line in proc.stderr:
            m = TRY_CF_RE.search(line)
            if m and not self.url:
                self.url = m.group(0)
                print(f"Cloudflare Tunnel готов: {self.url}")
                threading.Thread(target=self._publish, daemon=True).start()

    def _keeper_loop(self):
        last_pub = time.time()
        while not self._stopped:
            time.sleep(10.0)
            if self._stopped:
                break
            if self.proc and self.proc.poll() is not None:
                print("[Tunnel] cloudflared остановился — перезапускаю туннель...")
                self._spawn()
                last_pub = time.time()
            elif self.url and (time.time() - last_pub) >= 7200:
                self._publish()
                last_pub = time.time()

    def stop(self):
        self._stopped = True
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()


class DiscoveryResponder:
    """Отвечает на UDP-запросы MESH_DISCOVER в локальной сети (порт 7864), отдавая public_url и http_port."""

    def __init__(self, udp_port: int, get_info_fn):
        self.udp_port = udp_port
        self.get_info_fn = get_info_fn
        self._sock = None
        self._running = False

    def start(self):
        self._running = True
        try:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self._sock.bind(("0.0.0.0", self.udp_port))
            threading.Thread(target=self._loop, daemon=True).start()
        except Exception:
            self._running = False

    def _loop(self):
        while self._running:
            try:
                data, peer = self._sock.recvfrom(1024)
                if b"MESH_DISCOVER" in data:
                    info = self.get_info_fn()
                    payload = json.dumps(info, ensure_ascii=False).encode("utf-8")
                    self._sock.sendto(payload, peer)
            except Exception:
                if not self._running:
                    break

    def stop(self):
        self._running = False
        if self._sock:
            try:
                self._sock.close()
            except Exception:
                pass
