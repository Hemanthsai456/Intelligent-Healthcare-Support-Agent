"""Structured JSON logging. Request bodies, tokens and connection strings are never logged."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime

from app.core.request_context import request_id_var, user_id_var

_RESERVED = set(vars(logging.LogRecord("", 0, "", 0, "", None, None)).keys()) | {"message", "asctime"}

# Last line of defence: call sites log codes and ids only, but an exception's own text can repeat what it was given.
_REDACT = [(re.compile(p, re.I), r) for p, r in (
    (r"\beyJ[\w-]+\.[\w-]+\.[\w-]*", "[token]"),
    (r"\bbearer\s+\S+", "Bearer [token]"),
    (r"\bsk-[\w-]{8,}", "[key]"),
    (r"(://[^:/@\s]+:)[^@\s]+@", r"\1[password]@"),
    (r"\b(password|secret|api_key|token)(['\"]?\s*[=:]\s*)['\"]?[^\s'\",)]+", r"\1\2[removed]"),
    (r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "[email]"),
    (r"\bSYN-M-\d+", "[member]"),
    (r"input_value=.*?(?=, input_type=)|(?<=DETAIL:).*", "[removed]"),
)]


def redact(text: str) -> str:
    for pattern, replacement in _REDACT:
        text = pattern.sub(replacement, text)
    return text


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat().replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": redact(record.getMessage()),
        }
        request_id = request_id_var.get()
        if request_id:
            payload["request_id"] = str(request_id)
        user_id = user_id_var.get()
        if user_id:
            payload["user_id"] = str(user_id)
        for key, value in record.__dict__.items():
            if key not in _RESERVED and not key.startswith("_"):
                payload[key] = redact(value) if isinstance(value, str) else value
        if record.exc_info:
            # Tracebacks stay in server logs only; clients never receive them.
            payload["exception"] = redact(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    # Uvicorn's access log would duplicate our request log line; SQL echo is never enabled.
    logging.getLogger("uvicorn.access").disabled = True
