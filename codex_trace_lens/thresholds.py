"""Shared threshold defaults for Codex Trace Lens producers and viewer metadata."""

from __future__ import annotations


DEFAULT_STALE_AFTER_MS = 120_000
COMPARISON_SLOW_RUN_MS = 120_000
COMPARISON_TOKEN_HEAVY_TOKENS = 100_000
IDLE_GAP_MS = 1_000
SUBAGENT_CLOSE_LAG_MS = 60_000
STALE_THRESHOLD_VALUES_MS = [120_000, 300_000, 900_000, 1_800_000]


def viewer_thresholds() -> dict[str, object]:
    return {
        "staleAfterMs": DEFAULT_STALE_AFTER_MS,
        "comparisonSlowRunMs": COMPARISON_SLOW_RUN_MS,
        "comparisonTokenHeavyTokens": COMPARISON_TOKEN_HEAVY_TOKENS,
        "idleGapMs": IDLE_GAP_MS,
        "subagentCloseLagMs": SUBAGENT_CLOSE_LAG_MS,
        "staleOptionsMs": STALE_THRESHOLD_VALUES_MS,
    }
