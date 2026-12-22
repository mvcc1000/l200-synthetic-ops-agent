"""Structured JSON logging, OpenTelemetry tracing, and PII redaction."""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

from opentelemetry import trace

logger = logging.getLogger("synthetic_ops_agent")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
logger.setLevel(os.getenv("LOG_LEVEL", "INFO"))

tracer = trace.get_tracer("synthetic_ops_agent")

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_CARD_RE = re.compile(r"\b(?:\d[ -]*?){13,16}\b")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_SECRET_RE = re.compile(r"\b(?:AIza[0-9A-Za-z_-]{20,}|sk-[0-9A-Za-z]{16,}|ghp_[0-9A-Za-z]{20,})\b")


def redact_pii(text: str) -> str:
    """Deterministically scrubs emails, payment cards, SSNs, and token-like strings."""
    redacted = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    redacted = _CARD_RE.sub("[REDACTED_CARD]", redacted)
    redacted = _SSN_RE.sub("[REDACTED_SSN]", redacted)
    return _SECRET_RE.sub("[REDACTED_SECRET]", redacted)


def sanitize_value(value: Any) -> Any:
    """Recursively redacts PII inside strings, dicts, and lists prior to logging."""
    if isinstance(value, str):
        return redact_pii(value)
    if isinstance(value, dict):
        return {k: sanitize_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [sanitize_value(item) for item in value]
    return value


def log_event(event_type: str, payload: dict[str, Any]) -> None:
    """Emits a structured JSON log record with PII redacted."""
    safe_payload = sanitize_value(payload)
    logger.info(json.dumps({"event": event_type, **safe_payload}, sort_keys=True))
