"""IHSA 2.0 Phase 6: upload malware scanners. The ClamAV client is tested against a fake clamd that speaks the
INSTREAM protocol (ClamAV itself is not installed in CI)."""

import socket
import struct
import threading

import pytest

from app.core.config import get_settings
from app.core.metrics import Counter, Histogram, gauge_lines, render
from app.documents.scanning import EICAR, ClamdScanner, EicarTestScanner, NoScanner, build_scanner, parse_reply


class FakeClamd:
    """Accepts one INSTREAM per connection; reports FOUND when the stream contains EICAR."""

    def __init__(self, reply: bytes | None = None):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen()
        self.port = self.sock.getsockname()[1]
        self.reply, self.received = reply, b""
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                command = b""
                while not command.endswith(b"\0"):
                    command += conn.recv(1)
                assert command == b"zINSTREAM\0"
                data = b""
                while True:
                    size = struct.unpack(">I", self._exact(conn, 4))[0]
                    if size == 0:
                        break
                    data += self._exact(conn, size)
                self.received = data
                verdict = self.reply or (b"stream: Eicar-Test-Signature FOUND\0" if EICAR in data else b"stream: OK\0")
                conn.sendall(verdict)

    @staticmethod
    def _exact(conn, n):
        buf = b""
        while len(buf) < n:
            buf += conn.recv(n - len(buf))
        return buf

    def close(self):
        self.sock.close()


@pytest.fixture
def clamd():
    servers = []

    def make(reply=None):
        servers.append(FakeClamd(reply))
        return servers[-1]

    yield make
    for s in servers:
        s.close()


def test_clean_and_infected_streams(clamd):
    server = clamd()
    scanner = ClamdScanner("127.0.0.1", server.port, timeout=5)
    big = b"%PDF-1.7 " + b"x" * 200_000  # several 64 KB chunks
    assert scanner.scan(big).verdict == "CLEAN" and server.received == big
    result = scanner.scan(b"%PDF " + EICAR)
    assert result.verdict == "INFECTED" and result.signature == "Eicar-Test-Signature" and result.engine == "clamav"


def test_clamd_error_reply_and_unreachable_daemon(clamd):
    server = clamd(b"INSTREAM size limit exceeded. ERROR\0")
    assert ClamdScanner("127.0.0.1", server.port, timeout=5).scan(b"data").verdict == "ERROR"
    with socket.socket() as s:  # a port with nothing listening
        s.bind(("127.0.0.1", 0))
        free = s.getsockname()[1]
    result = ClamdScanner("127.0.0.1", free, timeout=1).scan(b"data")
    assert result.verdict == "ERROR" and result.error


@pytest.mark.parametrize(("reply", "verdict", "signature"), [
    ("stream: OK", "CLEAN", None),
    ("stream: Win.Test.EICAR_HDB-1 FOUND", "INFECTED", "Win.Test.EICAR_HDB-1"),
    ("stream: lstat() failed ERROR", "ERROR", None),
    ("", "ERROR", None),
])
def test_parse_reply(reply, verdict, signature):
    result = parse_reply(reply)
    assert result.verdict == verdict and result.signature == signature


def test_other_scanners_and_factory():
    assert NoScanner().scan(EICAR).verdict == "NOT_SCANNED"
    assert EicarTestScanner().scan(b"abc" + EICAR).verdict == "INFECTED"
    assert EicarTestScanner().scan(b"clean").verdict == "CLEAN"
    settings = get_settings()
    assert isinstance(build_scanner(settings.model_copy(update={"malware_scanner": "none"})), NoScanner)
    assert isinstance(build_scanner(settings.model_copy(update={"malware_scanner": "clamav"})), ClamdScanner)
    assert isinstance(build_scanner(settings.model_copy(update={"malware_scanner": "eicar-test"})), EicarTestScanner)


def test_metrics_text_format():
    from app.core import metrics

    before = list(metrics.REGISTRY)
    try:
        c = Counter("t_total", "help", ("a",))
        c.inc(a='x"y')
        c.inc(2, a='x"y')
        h = Histogram("t_seconds", "help", ("r",), buckets=(0.1, 1.0))
        h.observe(0.05, r="/x")
        h.observe(5, r="/x")
        text = render(gauge_lines("t_gauge", "help", [({"k": "v"}, 1.5)]))
        assert 't_total{a="x\\"y"} 3' in text
        assert 't_seconds_bucket{r="/x",le="0.1"} 1' in text and 't_seconds_bucket{r="/x",le="+Inf"} 2' in text
        assert 't_seconds_count{r="/x"} 2' in text and 't_gauge{k="v"} 1.5' in text
        assert h.quantile(0.5, ("/x",)) == 0.1 and h.quantile(0.99, ("/x",)) == float("inf")
    finally:
        metrics.REGISTRY[:] = before
