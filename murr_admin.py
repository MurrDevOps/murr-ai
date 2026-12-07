"""Криптографическая авторизация админ-узлов и подпись политики сети murr AI (RFC 8032 Ed25519).

- Приватный ключ владельца (`admin_secret.key`) хранится ТОЛЬКО на админ-ПК и НИКОГДА не вшивается в .exe или .apk.
- Публичный ключ владельца (`OWNER_PUBKEY_HEX`) вшит во все клиенты и узлы: любой узел сети математически проверяет,
  что команда управления, политика сети или статус «Админ-ПК» подписаны настоящим владельцем сети.
"""
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

# --- Pure-Python RFC 8032 Ed25519 ---
_P = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _xrecover(y: int) -> int:
    xx = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    x = pow(xx, (_P + 3) // 8, _P)
    if (x * x - xx) % _P != 0:
        x = (x * _I) % _P
    if x % 2 != 0:
        x = _P - x
    return x


_BY = 4 * pow(5, _P - 2, _P) % _P
_BX = _xrecover(_BY)
_B = (_BX % _P, _BY % _P, 1, (_BX * _BY) % _P)


def _ed_add(P1, P2):
    x1, y1, z1, t1 = P1
    x2, y2, z2, t2 = P2
    a = (y1 - x1) * (y2 - x2) % _P
    b = (y1 + x1) * (y2 + x2) % _P
    c = t1 * 2 * _D * t2 % _P
    d = z1 * 2 * z2 % _P
    e = (b - a) % _P
    f = (d - c) % _P
    g = (d + c) % _P
    h = (b + a) % _P
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _ed_mul(P, e: int):
    R = (0, 1, 1, 0)
    Q = P
    while e > 0:
        if e & 1:
            R = _ed_add(R, Q)
        Q = _ed_add(Q, Q)
        e >>= 1
    return R


def _encode_point(P) -> bytes:
    x, y, z, _ = P
    zi = pow(z, _P - 2, _P)
    xp = (x * zi) % _P
    yp = (y * zi) % _P
    b = bytearray(yp.to_bytes(32, "little"))
    if xp & 1:
        b[31] |= 0x80
    return bytes(b)


def _decode_point(b: bytes):
    if len(b) != 32:
        raise ValueError("Bad pubkey len")
    y = int.from_bytes(b, "little") & ((1 << 255) - 1)
    if y >= _P:
        raise ValueError("y >= p")
    sign = (b[31] >> 7) & 1
    xx = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    x = pow(xx, (_P + 3) // 8, _P)
    if (x * x - xx) % _P != 0:
        x = (x * _I) % _P
    if (x * x - xx) % _P != 0:
        raise ValueError("Point not on curve")
    if (x & 1) != sign:
        x = _P - x
    return (x, y, 1, (x * y) % _P)


def ed25519_pubkey(seed32: bytes) -> bytes:
    h = hashlib.sha512(seed32).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return _encode_point(_ed_mul(_B, a))


def ed25519_sign(seed32: bytes, msg: bytes) -> bytes:
    h = hashlib.sha512(seed32).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    prefix = h[32:]
    pub = _encode_point(_ed_mul(_B, a))
    r = int.from_bytes(hashlib.sha512(prefix + msg).digest(), "little") % _L
    R = _encode_point(_ed_mul(_B, r))
    k = int.from_bytes(hashlib.sha512(R + pub + msg).digest(), "little") % _L
    S = (r + k * a) % _L
    return R + S.to_bytes(32, "little")


def ed25519_verify(pub32: bytes, msg: bytes, sig64: bytes) -> bool:
    try:
        if len(pub32) != 32 or len(sig64) != 64:
            return False
        A = _decode_point(pub32)
        R_bytes = sig64[:32]
        R = _decode_point(R_bytes)
        S = int.from_bytes(sig64[32:], "little")
        if S >= _L:
            return False
        k = int.from_bytes(hashlib.sha512(R_bytes + pub32 + msg).digest(), "little") % _L
        lhs = _encode_point(_ed_mul(_B, S))
        rhs = _encode_point(_ed_add(R, _ed_mul(A, k)))
        return hmac.compare_digest(lhs, rhs)
    except Exception:
        return False


# Публичный ключ владельца сети murr AI (вшивается во все узлы; приватный ключ есть только на админ-ПК)
OWNER_PUBKEY_HEX = "9e14a8520e6f549a1f34a9584e2fcbb7bbab441ae40d1f8ef923c525ff970210"
VAULT_DEFAULT_TS_ADDR = "100.99.35.110:7860"


def parse_secret_key(raw: str) -> bytes | None:
    s = (raw or "").strip()
    if s.startswith("murr_adm_"):
        s = s[len("murr_adm_"):]
    try:
        b = bytes.fromhex(s)
        if len(b) == 32:
            return b
    except Exception:
        pass
    return None


def format_secret_key(seed32: bytes) -> str:
    return "murr_adm_" + seed32.hex()


def verify_secret_matches_owner(raw: str, owner_pub_hex: str | None = None) -> bool:
    seed = parse_secret_key(raw)
    if not seed:
        return False
    target_pub = (owner_pub_hex or OWNER_PUBKEY_HEX).strip().lower()
    if not target_pub or target_pub.startswith("replace_"):
        return True
    return ed25519_pubkey(seed).hex().lower() == target_pub


def load_local_admin_seed(search_dirs: list[Path]) -> bytes | None:
    env_key = os.environ.get("MURR_ADMIN_KEY", "").strip()
    if env_key and verify_secret_matches_owner(env_key):
        return parse_secret_key(env_key)
    for d in search_dirs:
        p = Path(d) / "admin_secret.key"
        if p.exists():
            try:
                raw = p.read_text(encoding="utf-8").strip().splitlines()[0].strip()
                if verify_secret_matches_owner(raw):
                    return parse_secret_key(raw)
            except Exception:
                pass
    return None


def sign_payload(seed32: bytes, data: dict) -> dict:
    clean = {k: v for k, v in data.items() if k != "sig"}
    canonical = json.dumps(clean, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    sig = ed25519_sign(seed32, canonical).hex()
    return {**clean, "sig": sig}


def verify_signed_payload(data: dict, owner_pub_hex: str | None = None) -> bool:
    if not isinstance(data, dict) or not data.get("sig"):
        return False
    pub_hex = (owner_pub_hex or OWNER_PUBKEY_HEX).strip()
    try:
        pub = bytes.fromhex(pub_hex)
        sig = bytes.fromhex(str(data["sig"]))
    except Exception:
        return False
    clean = {k: v for k, v in data.items() if k != "sig"}
    canonical = json.dumps(clean, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return ed25519_verify(pub, canonical, sig)


def make_admin_node_proof(seed32: bytes, node_name: str) -> dict:
    return sign_payload(seed32, {
        "role": "admin",
        "node": str(node_name)[:64],
        "ts": int(time.time()),
    })


def verify_admin_node_proof(proof: dict, max_age_sec: int = 86400 * 7) -> bool:
    if not verify_signed_payload(proof):
        return False
    if proof.get("role") != "admin":
        return False
    ts = int(proof.get("ts") or 0)
    return abs(time.time() - ts) <= max_age_sec
