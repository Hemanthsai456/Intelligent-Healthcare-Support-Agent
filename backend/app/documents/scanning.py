"""Upload malware scanning (IHSA 2.0 Phase 6).

- `none` (default): nothing is scanned and every upload is stored as NOT_SCANNED. The status is shown, never
  hidden, so no one reads "not scanned" as "clean".
- `clamav`: the bytes are streamed to a clamd daemon with the INSTREAM command (TCP). Only the verdict and the
  signature name are kept. clamd is not bundled; install and run it separately.
- `eicar-test`: detects only the standard EICAR anti-virus test string. It exists to demonstrate the
  quarantine path where ClamAV isn't installed, and must never be used as protection.
"""

from __future__ import annotations

import socket
import struct
from dataclasses import dataclass
from typing import Literal, Protocol

from app.core.config import Settings

Verdict = Literal["CLEAN", "INFECTED", "NOT_SCANNED", "ERROR"]
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
_CHUNK = 64 * 1024


@dataclass(frozen=True)
class ScanResult:
    verdict: Verdict
    engine: str
    signature: str | None = None
    error: str | None = None  # internal reason (logged), never shown to users


class Scanner(Protocol):
    name: str

    def scan(self, data: bytes) -> ScanResult: ...


class NoScanner:
    name = "none"

    def scan(self, data: bytes) -> ScanResult:
        return ScanResult("NOT_SCANNED", self.name)


class EicarTestScanner:
    name = "eicar-test"

    def scan(self, data: bytes) -> ScanResult:
        if EICAR in data:
            return ScanResult("INFECTED", self.name, "Eicar-Test-Signature")
        return ScanResult("CLEAN", self.name)


class ClamdScanner:
    """Minimal clamd client: zINSTREAM, 4-byte big-endian chunk lengths, a zero-length terminator."""

    name = "clamav"

    def __init__(self, host: str, port: int, timeout: float) -> None:
        self.host, self.port, self.timeout = host, port, timeout

    def scan(self, data: bytes) -> ScanResult:
        try:
            with socket.create_connection((self.host, self.port), timeout=self.timeout) as conn:
                conn.sendall(b"zINSTREAM\0")
                for start in range(0, len(data), _CHUNK):
                    chunk = data[start:start + _CHUNK]
                    conn.sendall(struct.pack(">I", len(chunk)) + chunk)
                conn.sendall(struct.pack(">I", 0))
                reply = b""
                while not reply.endswith(b"\0"):
                    part = conn.recv(4096)
                    if not part:
                        break
                    reply += part
        except OSError as exc:
            return ScanResult("ERROR", self.name, error=type(exc).__name__)
        return parse_reply(reply.rstrip(b"\0").decode("utf-8", "replace"), self.name)


def parse_reply(reply: str, engine: str = "clamav") -> ScanResult:
    """clamd replies 'stream: OK', 'stream: <signature> FOUND' or '... ERROR'."""
    body = reply.split(":", 1)[1].strip() if ":" in reply else reply.strip()
    if body == "OK":
        return ScanResult("CLEAN", engine)
    if body.endswith(" FOUND"):
        return ScanResult("INFECTED", engine, body[: -len(" FOUND")].strip()[:120] or "unknown")
    return ScanResult("ERROR", engine, error=(body or "empty reply")[:80])


def build_scanner(settings: Settings) -> Scanner:
    if settings.malware_scanner == "clamav":
        return ClamdScanner(settings.clamav_host, settings.clamav_port, settings.clamav_timeout_seconds)
    if settings.malware_scanner == "eicar-test":
        return EicarTestScanner()
    return NoScanner()
