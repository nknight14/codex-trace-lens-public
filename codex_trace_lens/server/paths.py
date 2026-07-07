"""Path defaults for the local Trace Lens store and Codex session inputs."""

from __future__ import annotations

import os
from pathlib import Path


def default_data_home() -> Path:
    explicit = os.environ.get("CODEX_TRACE_LENS_HOME")
    if explicit:
        return Path(explicit).expanduser().resolve()
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return (base / "codex-trace-lens").resolve()


def default_logs_dir() -> Path:
    explicit = os.environ.get("CODEX_TRACE_LENS_RUNS_DIR")
    if explicit:
        return Path(explicit).expanduser().resolve()
    return default_data_home() / "runs"


def default_sessions_dir() -> Path:
    explicit = os.environ.get("CODEX_TRACE_LENS_SESSIONS_DIR")
    if explicit:
        return Path(explicit).expanduser().resolve()
    return Path.home() / ".codex" / "sessions"


def default_codex_state_db() -> Path:
    explicit = os.environ.get("CODEX_TRACE_LENS_CODEX_STATE_DB")
    if explicit:
        return Path(explicit).expanduser().resolve()
    return Path.home() / ".codex" / "state_5.sqlite"


def default_codex_session_index() -> Path:
    explicit = os.environ.get("CODEX_TRACE_LENS_CODEX_SESSION_INDEX")
    if explicit:
        return Path(explicit).expanduser().resolve()
    return Path.home() / ".codex" / "session_index.jsonl"
