"""Build a privacy-preserving aggregate metrics bundle for optional sharing."""

from __future__ import annotations

import argparse
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from codex_trace_lens import __version__
from codex_trace_lens.analysis import compare as comparison
from codex_trace_lens.analysis import trends
from codex_trace_lens.analysis.scorecard import build_scorecard
from codex_trace_lens.contracts import COORDINATION_MODES, DELEGATION_POLICIES, METRICS_BUNDLE_SCHEMA, WORK_PACKAGE_SOURCES


JsonObject = dict[str, Any]
DEFAULT_PRIVACY_LEVEL = "aggregate"
USAGE_STATES = {"reported", "partial", "pending", "missing", "unknown"}
RUN_LIFECYCLE_STATES = {"waiting", "running", "stale", "completed", "failed", "unknown"}
FLAG_CODES = {
    "stale",
    "usage-missing",
    "usage-pending",
    "slow",
    "token-heavy",
    "completed-open",
    "orphaned-agent",
    "closed-unwaited",
    "close-lagged",
    "small-task-delegated",
    "review-gate-missing-candidate",
    "scout-missing-candidate",
}
DELEGATION_POLICY_SET = set(DELEGATION_POLICIES)
WORK_PACKAGE_SOURCE_SET = set(WORK_PACKAGE_SOURCES)


def build_metrics_bundle(
    paths: list[Path],
    *,
    tool_version: str = __version__,
    privacy_level: str = DEFAULT_PRIVACY_LEVEL,
    install_kind: str = "unknown",
) -> JsonObject:
    compare_payload = comparison.compare(paths)
    rows = [row for row in compare_payload.get("rows", []) if isinstance(row, dict)]
    scorecard = build_scorecard(paths)
    groups = scorecard.get("groups") if isinstance(scorecard.get("groups"), dict) else {}
    quality = groups.get("quality_gates") if isinstance(groups.get("quality_gates"), dict) else {}
    lifecycle = groups.get("lifecycle_hygiene") if isinstance(groups.get("lifecycle_hygiene"), dict) else {}
    economics = groups.get("delegation_economics") if isinstance(groups.get("delegation_economics"), dict) else {}
    delegation_fit = groups.get("delegation_fit") if isinstance(groups.get("delegation_fit"), dict) else {}
    parallel_write = groups.get("parallel_write") if isinstance(groups.get("parallel_write"), dict) else {}
    delegation_protocol = groups.get("delegation_protocol") if isinstance(groups.get("delegation_protocol"), dict) else {}

    verification_total = sum_int(rows, "delegated_verification_count")
    verification_unknown = sum_int(rows, "delegated_verification_unknown_count")
    parallel_values = numeric_values(rows, "parallel_efficiency")
    wait_values = numeric_values(rows, "main_wait_blocked_ms")
    total_tokens = numeric_values(rows, "total_tokens")
    completed_commands = sum_int(rows, "completed_command_count")
    spawn_overhead = trends.estimate_spawn_overhead(rows)
    metrics = {
        "run_count": len(rows),
        "delegated_run_count": len([row for row in rows if int(row.get("subagent_count") or 0) > 0]),
        "delegation_rate": ratio(len([row for row in rows if int(row.get("subagent_count") or 0) > 0]), len(rows)),
        "event_count_total": sum_int(rows, "event_count"),
        "turn_count_total": sum_int(rows, "turn_count"),
        "subagent_count_total": sum_int(rows, "subagent_count"),
        "command_count_total": sum_int(rows, "command_count"),
        "completed_command_count_total": completed_commands,
        "total_tokens_total": sum_int(rows, "total_tokens"),
        "total_tokens_p50": percentile(total_tokens, 0.5),
        "total_tokens_p90": percentile(total_tokens, 0.9),
        "tokens_per_completed_command": ratio(sum_int(rows, "total_tokens"), completed_commands),
        "parallel_efficiency_p50": percentile(parallel_values, 0.5),
        "parallel_efficiency_p90": percentile(parallel_values, 0.9),
        "main_wait_blocked_ms_p50": percentile(wait_values, 0.5),
        "main_wait_blocked_ms_p90": percentile(wait_values, 0.9),
        "estimated_spawn_overhead_tokens": spawn_overhead.get("tokens"),
        "spawn_overhead_sample_count": int(spawn_overhead.get("sample_count") or 0),
        "reviewer_fix_required_rate": quality.get("reviewer_fix_required_rate"),
        "delegated_verification_pass_rate": quality.get("delegated_verification_pass_rate"),
        "delegated_verification_unknown_rate": ratio(verification_unknown, verification_total),
        "lifecycle_hygiene_issue_count": int(lifecycle.get("hygiene_issue_count") or 0),
        "completed_open_agent_count": int(lifecycle.get("completed_open_agent_count") or 0),
        "orphaned_agent_count": int(lifecycle.get("orphaned_agent_count") or 0),
        "closed_unwaited_agent_count": int(lifecycle.get("closed_unwaited_agent_count") or 0),
        "close_lagged_agent_count": int(lifecycle.get("close_lagged_agent_count") or 0),
        "delegation_fit_overdelegation_candidate_count": int(delegation_fit.get("overdelegation_candidate_count") or 0),
        "delegation_fit_underdelegation_candidate_count": int(delegation_fit.get("underdelegation_candidate_count") or 0),
        "main_thread_delegation_opportunity_count": int(delegation_fit.get("underdelegation_candidate_count") or 0),
        "review_gate_missing_candidate_count": int(delegation_fit.get("review_gate_missing_candidate_count") or 0),
        "scout_missing_candidate_count": delegation_fit.get("scout_missing_candidate_count"),
        "small_task_delegated_count": int(delegation_fit.get("small_task_delegated_count") or 0),
        "heavy_main_only_run_count": int(delegation_fit.get("heavy_main_only_run_count") or 0),
        "work_package_plan_count": parallel_write.get("work_package_plan_count"),
        "write_lease_count": parallel_write.get("write_lease_count"),
        "parallel_write_package_count": parallel_write.get("parallel_write_package_count"),
        "write_conflict_count": parallel_write.get("write_conflict_count"),
        "main_unplanned_edit_count": parallel_write.get("main_unplanned_edit_count"),
        "review_after_parallel_write_count": parallel_write.get("review_after_parallel_write_count"),
        "review_after_parallel_write_rate": parallel_write.get("review_after_parallel_write_rate"),
        "delegation_policy_counts": safe_enum_count_map(delegation_protocol.get("delegation_policy_counts"), allowed=DELEGATION_POLICY_SET),
        "work_package_source_counts": safe_enum_count_map(delegation_protocol.get("work_package_source_counts"), allowed=WORK_PACKAGE_SOURCE_SET),
        "delegation_protocol_scout_draft_count": delegation_protocol.get("scout_draft_count"),
        "delegation_protocol_scout_draft_accepted_count": delegation_protocol.get("scout_draft_accepted_count"),
        "coordination_mode_counts": count_values(rows, "coordination_mode", allowed=set(COORDINATION_MODES), fallback="main-only"),
        "usage_state_counts": count_values(rows, "usage_state", allowed=USAGE_STATES, fallback="unknown"),
        "lifecycle_state_counts": count_values(rows, "lifecycle_state", allowed=RUN_LIFECYCLE_STATES, fallback="unknown"),
        "flag_counts": safe_count_map((compare_payload.get("totals") or {}).get("flag_counts") or {}, allowed=FLAG_CODES),
    }
    return {
        "schema_version": METRICS_BUNDLE_SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "tool_version": tool_version,
        "privacy_level": privacy_level,
        "source": {
            "kind": "comparison_rows",
            "input_count": len(paths),
            "contains_raw_trace": False,
            "contains_row_level_data": False,
        },
        "environment": environment_summary(install_kind=install_kind),
        "sample": {
            "run_count": len(rows),
            "delegated_run_count": int(economics.get("delegated_run_count") or metrics["delegated_run_count"]),
        },
        "metrics": metrics,
        "recommendations": recommendations(metrics),
    }


def environment_summary(*, install_kind: str = "unknown") -> JsonObject:
    return {
        "os": platform.system().lower() or "unknown",
        "python": f"{sys.version_info.major}.{sys.version_info.minor}",
        "install_kind": str(install_kind or "unknown"),
    }


def numeric_values(rows: list[JsonObject], key: str) -> list[float]:
    values: list[float] = []
    for row in rows:
        value = row.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            values.append(float(value))
    return values


def percentile(values: list[float], quantile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 4)
    position = max(0.0, min(1.0, quantile)) * (len(ordered) - 1)
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return round(ordered[lower] * (1 - weight) + ordered[upper] * weight, 4)


def sum_int(rows: list[JsonObject], key: str) -> int:
    return sum(int(row.get(key) or 0) for row in rows)


def ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def count_values(rows: list[JsonObject], key: str, *, allowed: set[str], fallback: str = "unknown") -> JsonObject:
    counts: dict[str, int] = {}
    for row in rows:
        value = str(row.get(key) or "unknown")
        if value not in allowed:
            value = fallback
        counts[value] = counts.get(value, 0) + 1
    return {key: value for key, value in sorted(counts.items(), key=lambda item: (-item[1], item[0])) if value}


def safe_count_map(value: Any, *, allowed: set[str]) -> JsonObject:
    if not isinstance(value, dict):
        return {}
    counts: dict[str, int] = {}
    for key, count in value.items():
        text = str(key or "")
        if text not in allowed:
            continue
        try:
            number = int(count)
        except (TypeError, ValueError):
            continue
        if number > 0:
            counts[text] = number
    return {key: value for key, value in sorted(counts.items(), key=lambda item: (-item[1], item[0]))}


def safe_enum_count_map(value: Any, *, allowed: set[str]) -> JsonObject:
    if not isinstance(value, dict):
        return {}
    counts: dict[str, int] = {}
    for key, count in value.items():
        text = str(key or "").strip()
        if not text:
            continue
        if text not in allowed:
            text = "other"
        try:
            number = int(count)
        except (TypeError, ValueError):
            continue
        if number > 0:
            counts[text] = number
    return {key: value for key, value in sorted(counts.items(), key=lambda item: (-item[1], item[0]))}


def recommendations(metrics: JsonObject) -> list[JsonObject]:
    rows: list[JsonObject] = []
    unknown_rate = metrics.get("delegated_verification_unknown_rate")
    if isinstance(unknown_rate, (int, float)) and unknown_rate > 0.5:
        rows.append(
            {
                "code": "verification-contract",
                "severity": "warning",
                "summary": "Delegated verification outcomes are often unknown; add stable PASS/FAIL markers to worker briefs.",
            }
        )
    hygiene_issues = int(metrics.get("lifecycle_hygiene_issue_count") or 0)
    if hygiene_issues:
        rows.append(
            {
                "code": "delegation-lifecycle",
                "severity": "warning",
                "summary": "Some delegated agents were left open, orphaned, closed without wait, or closed late; close consumed agents explicitly.",
            }
        )
    delegation_rate = metrics.get("delegation_rate")
    parallel_p50 = metrics.get("parallel_efficiency_p50")
    if isinstance(delegation_rate, (int, float)) and delegation_rate >= 0.3 and isinstance(parallel_p50, (int, float)) and parallel_p50 < 1.05:
        rows.append(
            {
                "code": "parallel-efficiency",
                "severity": "info",
                "summary": "Delegation is common but median parallel efficiency is low; batch small tasks or reduce serial wait patterns.",
            }
        )
    review_candidates = int(metrics.get("review_gate_missing_candidate_count") or 0)
    if review_candidates:
        rows.append(
            {
                "code": "main-thread-review-candidates",
                "severity": "info",
                "summary": "Some heavy main-only runs had no reviewer outcome; consider defaulting similar heavy main-only runs to a review sidecar.",
            }
        )
    small_delegations = int(metrics.get("small_task_delegated_count") or 0)
    if small_delegations:
        rows.append(
            {
                "code": "small-task-delegation",
                "severity": "info",
                "summary": "Some delegated runs were very small; batch similar small work or keep it in the main thread.",
            }
        )
    write_conflicts = int(metrics.get("write_conflict_count") or 0)
    unplanned_edits = int(metrics.get("main_unplanned_edit_count") or 0)
    if write_conflicts or unplanned_edits:
        rows.append(
            {
                "code": "parallel-write-discipline",
                "severity": "warning",
                "summary": "Some parallel-write work had lease conflicts or unplanned main-thread edits; tighten package boundaries before increasing concurrency.",
            }
        )
    return rows


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs="*", help="Comparison JSON, performance JSON, or trace JSONL inputs.")
    parser.add_argument("-o", "--output", type=Path, default=None, help="Write aggregate metrics JSON to this path.")
    parser.add_argument("--privacy-level", choices=("aggregate",), default=DEFAULT_PRIVACY_LEVEL)
    parser.add_argument("--install-kind", default="unknown")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    payload = build_metrics_bundle(args.paths, privacy_level=args.privacy_level, install_kind=args.install_kind)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
