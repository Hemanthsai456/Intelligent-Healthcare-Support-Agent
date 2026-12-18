"""IHSA 2.0 Phase 10: short-lived signed download links for uploaded documents.

A link is `/api/v1/documents/download/{token}`. The token carries the document id, the user it was made for,
that user's sign-in (token jti) and an expiry, and is signed with HMAC-SHA256 under a key derived from the
server secret. It is not a bearer of access on its own: when used, the server checks the signature and expiry,
that the sign-in hasn't been logged out, and that the user may still read the document, then audits the
download. Links expire after DOCUMENT_LINK_TTL_SECONDS (default 5 minutes, at most 15) and can be used again
until then; logging out ends them at once."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from uuid import UUID

_CONTEXT = b"ihsa-document-download-link-v1"


@dataclass(frozen=True)
class LinkClaims:
    document_id: UUID
    user_id: UUID
    token_jti: UUID
    expires_at: int  # epoch seconds


class LinkError(Exception):
    """Why a link was refused; the reason is audited, never shown in detail to the caller."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _key(secret: str) -> bytes:
    return hmac.new(secret.encode(), _CONTEXT, hashlib.sha256).digest()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign(secret: str, document_id: UUID, user_id: UUID, token_jti: UUID, ttl_seconds: int,
         now: float | None = None) -> tuple[str, int]:
    expires = int((now if now is not None else time.time()) + ttl_seconds)
    body = _b64(json.dumps({"d": str(document_id), "u": str(user_id), "j": str(token_jti), "e": expires},
                           separators=(",", ":")).encode())
    mac = _b64(hmac.new(_key(secret), body.encode(), hashlib.sha256).digest())
    return f"{body}.{mac}", expires


def verify(secret: str, token: str, now: float | None = None) -> LinkClaims:
    body, dot, mac = token.partition(".")
    if not dot or not body or not mac or len(token) > 512:
        raise LinkError("MALFORMED")
    expected = _b64(hmac.new(_key(secret), body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(expected, mac):
        raise LinkError("BAD_SIGNATURE")
    try:
        data = json.loads(_unb64(body))
        claims = LinkClaims(UUID(data["d"]), UUID(data["u"]), UUID(data["j"]), int(data["e"]))
    except (ValueError, KeyError, TypeError):
        raise LinkError("MALFORMED") from None
    if claims.expires_at <= (now if now is not None else time.time()):
        raise LinkError("EXPIRED")
    return claims
