"""Public CLI entry module.

The implementation lives in `codex_trace_lens.cli_core`; this facade preserves
the historical `codex_trace_lens.cli:main` entry point and test-facing helper
access during the CLI split.
"""

from __future__ import annotations

from . import cli_doctor as _doctor
from . import cli_core as _core
from .cli_doctor import directory_writable
from .cli_core import *  # noqa: F401,F403
from .cli_core import main

shutil = _doctor.shutil


def doctor_payload(home, port, *, show_paths=False):
    original = _doctor.directory_writable
    _doctor.directory_writable = directory_writable
    try:
        return _doctor.doctor_payload(home, port, show_paths=show_paths)
    finally:
        _doctor.directory_writable = original


if __name__ == "__main__":
    raise SystemExit(main())
