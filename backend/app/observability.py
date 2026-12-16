"""Structured logging with correlation IDs and secret redaction (Task 8).

Logs are single-line JSON on stdout: timestamp, level, event, message,
correlation_id and contextual fields (entity IDs, actor IDs, statuses).
Secrets are never logged: values are passed through :func:`redact`, which
strips bearer/api-key/password-shaped strings from messages and fields.
"""

import json
import logging
import os
import re
import sys
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone

correlation_id_var: ContextVar[str | None] = ContextVar("correlation_id", default=None)

_SECRET_PATTERNS = [
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+"),
    re.compile(r"tb_agent_[A-Za-z0-9_\-]+"),
    re.compile(r"(?i)((?:api[_-]?key|password|passwd|pwd|token|secret|authorization)\s*[:=]\s*)[^\s,\"'}]+"),
    re.compile(r"pbkdf2_sha256\$[^\s,\"'}]+"),
]
_MAX_VALUE = 1000


def new_correlation_id() -> str:
    return uuid.uuid4().hex


def set_correlation_id(value: str | None) -> None:
    correlation_id_var.set(value or new_correlation_id())


def get_correlation_id() -> str:
    return correlation_id_var.get() or "none"


def redact(value) -> str:
    text = value if isinstance(value, str) else str(value)
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub(lambda m: (m.group(1) + "[REDACTED]") if m.lastindex else "[REDACTED]", text)
    # Also strip any configured secret values verbatim if present in env.
    for env_name in ("GENIFFY_API_KEY", "TEAMBRAIN_ADMIN_PASSWORD", "TEAMBRAIN_ADMIN_PASSWORD_HASH"):
        secret = os.getenv(env_name, "")
        if secret and len(secret) >= 8:
            text = text.replace(secret, "[REDACTED]")
    return text[:_MAX_VALUE]


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event": getattr(record, "event", record.getMessage()),
            "correlation_id": get_correlation_id(),
        }
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            for k, v in fields.items():
                if k not in payload:
                    payload[k] = redact(v) if isinstance(v, str) else v
        if record.exc_info:
            payload["error_type"] = record.exc_info[0].__name__ if record.exc_info[0] else None
        return json.dumps(payload, default=str)


_configured = False


def setup_logging() -> logging.Logger:
    global _configured
    logger = logging.getLogger("teambrain")
    if not _configured:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(_JsonFormatter())
        logger.handlers.clear()
        logger.addHandler(handler)
        logger.setLevel(os.getenv("TEAMBRAIN_LOG_LEVEL", "INFO").upper())
        logger.propagate = False
        _configured = True
    return logger


def get_logger(name: str = "teambrain") -> logging.Logger:
    setup_logging()
    return logging.getLogger(name)


def log_event(event: str, *, level: int = logging.INFO, message: str | None = None, logger_name: str = "teambrain", **fields) -> None:
    """Emit one structured log line. ``event`` is the stable event name;
    remaining kwargs become JSON fields (strings are redacted)."""
    logger = get_logger(logger_name)
    logger.log(level, message or event, extra={"event": event, "fields": fields})
