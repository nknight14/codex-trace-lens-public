"""Compatibility wrapper for codex_trace_lens.contract_validation."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from codex_trace_lens.contract_validation import *  # noqa: F401,F403
from codex_trace_lens.contract_validation import main


if __name__ == "__main__":
    raise SystemExit(main())
