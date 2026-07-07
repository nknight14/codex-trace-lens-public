"""Small text and timestamp normalization helpers shared across modules."""

from __future__ import annotations

from datetime import datetime


def first_string(*values: object) -> str:
    for value in values:
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def compact_text(value: object, max_chars: int, ellipsis: str = "…") -> str:
    text = first_string(value)
    if len(text) <= max_chars:
        return text
    suffix = ellipsis or ""
    keep = max(1, max_chars - len(suffix))
    return text[:keep].rstrip() + suffix


def iso_to_epoch_ms(value: object) -> int:
    text = first_string(value)
    if not text:
        return 0
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return 0
    return int(parsed.timestamp() * 1000)
