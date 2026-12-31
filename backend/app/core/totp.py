"""Codes for two-step sign-in (RFC 6238: SHA-1, 6 digits, 30 seconds), as every authenticator app makes them.

The secret is derived from the server's key and a random value stored with the account, so a copy of the database alone
can't produce codes. Changing JWT_SECRET therefore turns every authenticator off until it is set up again."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from urllib.parse import quote, urlencode
from uuid import UUID

from app.core.config import Settings

STEP_SECONDS = 30
ISSUER = "IHSA"
_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no i, l, o, 0 or 1: these are read aloud and typed


def new_salt() -> str:
    return secrets.token_hex(20)


def _keyed(settings: Settings, purpose: str, value: str) -> bytes:
    key = settings.jwt_secret.get_secret_value().encode()
    return hmac.new(key, f"{purpose}:{value}".encode(), hashlib.sha256).digest()


def secret(settings: Settings, user_id: UUID, salt: str) -> str:
    return base64.b32encode(_keyed(settings, "two-step-secret", f"{user_id}:{salt}")[:20]).decode()


def code_at(secret_b32: str, step: int) -> str:
    digest = hmac.new(base64.b32decode(secret_b32), step.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = digest[-1] & 15
    return f"{(int.from_bytes(digest[offset:offset + 4], 'big') & 0x7FFFFFFF) % 1_000_000:06d}"


def matching_step(secret_b32: str, code: str, last_step: int | None, now: float | None = None) -> int | None:
    """The time step `code` belongs to: the current one or a neighbour, and never one that was already used."""
    current = int((time.time() if now is None else now) // STEP_SECONDS)
    found = None
    for step in (current - 1, current, current + 1):
        if hmac.compare_digest(code_at(secret_b32, step), code) and (last_step is None or step > last_step):
            found = step
    return found


def setup_uri(secret_b32: str, email: str) -> str:
    query = urlencode({"secret": secret_b32, "issuer": ISSUER})
    return f"otpauth://totp/{ISSUER}:{quote(email)}?{query}"


def _groups(count: int, size: int) -> str:
    return "-".join("".join(secrets.choice(_ALPHABET) for _ in range(size)) for _ in range(count))


def temporary_password() -> str:
    return _groups(4, 4)


def recovery_codes() -> list[str]:
    return [_groups(2, 5) for _ in range(8)]


def recovery_hash(settings: Settings, user_id: UUID, code: str) -> str:
    return _keyed(settings, "recovery-code", f"{user_id}:{code.strip().lower().replace('-', '')}").hex()


def qr_rows(text: str) -> list[str]:
    """The QR code as rows of 0 and 1 (1 is dark). Empty when OpenCV is missing: the key can then be typed in."""
    try:
        import cv2
    except ImportError:
        return []
    return ["".join("1" if cell == 0 else "0" for cell in row) for row in cv2.QRCodeEncoder_create().encode(text)]
