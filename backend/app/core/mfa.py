"""TOTP/RFC 6238 et codes de récupération, sans dépendance externe.

Le secret est stocké en base, jamais journalisé. Les codes de récupération
sont stockés sous forme d'empreintes SHA-256 et supprimés après usage.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import struct
import time
from urllib.parse import quote

_B32_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"


def generate_secret(length: int = 32) -> str:
    raw = secrets.token_bytes(length)
    return base64.b32encode(raw).decode("ascii").rstrip("=")


def _decode_base32(secret: str) -> bytes:
    cleaned = (secret or "").strip().upper().replace(" ", "")
    cleaned += "=" * (-len(cleaned) % 8)
    return base64.b32decode(cleaned, casefold=True)


def totp_code(secret: str, timestamp: int | None = None, period: int = 30, digits: int = 6) -> str:
    counter = int((timestamp if timestamp is not None else int(time.time())) // period)
    key = _decode_base32(secret)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{value % (10 ** digits):0{digits}d}"


def verify_totp(secret: str, code: str, *, window: int = 1, timestamp: int | None = None) -> bool:
    candidate = (code or "").strip()
    if not candidate.isdigit() or len(candidate) != 6:
        return False
    now = timestamp if timestamp is not None else int(time.time())
    for offset in range(-window, window + 1):
        expected = totp_code(secret, now + offset * 30)
        if hmac.compare_digest(candidate, expected):
            return True
    return False


def provisioning_uri(secret: str, email: str, issuer: str = "BizSense AI") -> str:
    label = quote(f"{issuer}:{email}", safe="")
    params = f"secret={quote(secret, safe='')}&issuer={quote(issuer, safe='')}&algorithm=SHA1&digits=6&period=30"
    return f"otpauth://totp/{label}?{params}"


def generate_recovery_codes(count: int = 8) -> list[str]:
    return [f"{secrets.token_hex(4)}-{secrets.token_hex(4)}" for _ in range(count)]


def hash_recovery_code(code: str) -> str:
    return hashlib.sha256((code or "").strip().lower().encode("utf-8")).hexdigest()


def encode_recovery_hashes(codes: list[str]) -> str:
    return json.dumps([hash_recovery_code(code) for code in codes])


def decode_recovery_hashes(payload: str | None) -> list[str]:
    if not payload:
        return []
    try:
        values = json.loads(payload)
    except (TypeError, ValueError):
        return []
    return [value for value in values if isinstance(value, str)]


def consume_recovery_code(payload: str | None, code: str) -> tuple[bool, str | None]:
    """Retourne (valide, nouveau payload). Le code utilisé est retiré."""
    hashes = decode_recovery_hashes(payload)
    candidate = hash_recovery_code(code)
    match = next((value for value in hashes if hmac.compare_digest(value, candidate)), None)
    if match is None:
        return False, None
    hashes.remove(match)
    return True, json.dumps(hashes)
