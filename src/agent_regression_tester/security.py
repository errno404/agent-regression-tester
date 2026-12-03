"""Redaction of credentials before anything is persisted or exported."""

from __future__ import annotations

import re
from typing import Any

PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{16,}"),
    re.compile(r"(?i)(?<=password=)[^\s;&\"']+"),
    re.compile(r"(?i)(?<=://)[^/\s:@]+:[^/\s@]+(?=@)"),
]
SECRET_KEYS = re.compile(r"(?i)^(password|passwd|secret|api[_-]?key|authorization|access_token)$")
MASK = "[REDACTED]"


def redact(value: Any) -> Any:
    if isinstance(value, str):
        for pattern in PATTERNS:
            value = pattern.sub(MASK, value)
        return value
    if isinstance(value, dict):
        return {k: MASK if SECRET_KEYS.match(str(k)) else redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value
