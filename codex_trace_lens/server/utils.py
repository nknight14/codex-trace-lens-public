"""Small server-side normalization helpers."""

from __future__ import annotations

from pathlib import Path

from codex_trace_lens.text_utils import first_string


def normalize_project_filter(values: list[str] | None) -> set[str]:
    projects: set[str] = set()
    for value in values or []:
        for part in str(value or "").split(","):
            text = part.strip()
            if text:
                projects.add(text.casefold())
    return projects


def safe_int(value: object) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def strip_windows_extended_prefix(value: object) -> str:
    text = first_string(value)
    if text.startswith("\\\\?\\"):
        return text[4:]
    return text


def path_identity_key(value: object) -> str:
    text = strip_windows_extended_prefix(value)
    if not text:
        return ""
    try:
        return str(Path(text).resolve()).casefold()
    except (OSError, RuntimeError, ValueError):
        return text.replace("/", "\\").casefold()
