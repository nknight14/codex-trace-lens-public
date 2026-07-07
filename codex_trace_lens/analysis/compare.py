"""Compare multiple Codex performance summaries."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from codex_trace_lens import thresholds
from codex_trace_lens.analysis import performance as analyzer
from codex_trace_lens.contracts import COMPARISON_SCHEMA, COORDINATION_MODES, DELEGATION_POLICIES, WORK_PACKAGE_SOURCES
from codex_trace_lens.coordination import infer_rollout_turn_coordination_mode
from codex_trace_lens.source_paths import expand_globbed_paths


JsonObject = dict[str, Any]
SCHEMA_VERSION = COMPARISON_SCHEMA
SLOW_RUN_MS = thresholds.COMPARISON_SLOW_RUN_MS
TOKEN_HEAVY_TOKENS = thresholds.COMPARISON_TOKEN_HEAVY_TOKENS
DEFAULT_STALE_AFTER_MS = thresholds.DEFAULT_STALE_AFTER_MS
COORDINATION_MODE_SET = set(COORDINATION_MODES)
DELEGATION_POLICY_SET = set(DELEGATION_POLICIES)
WORK_PACKAGE_SOURCE_SET = set(WORK_PACKAGE_SOURCES)
PARALLEL_WRITE_COUNTER_KEYS = (
    "work_package_plan_count",
    "write_lease_count",
    "parallel_write_package_count",
    "write_conflict_count",
    "main_unplanned_edit_count",
    "review_after_parallel_write_count",
)
TOKEN_SPLIT_KEYS = (
    "main_thread_tokens",
    "subagent_tokens",
    "reviewer_tokens",
    "executor_tokens",
    "expensive_model_tokens",
)


def expand_sources(paths: list[Path]) -> list[Path]:
    return expand_globbed_paths(paths)


def load_json(path: Path) -> JsonObject:
    if path.suffix.lower() == ".json":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}
    return {}


def load_summary(path: Path) -> JsonObject:
    data = load_json(path)
    if data.get("schema_version") == analyzer.SCHEMA_VERSION and isinstance(data.get("metrics"), dict):
        return data
    if data:
        raise ValueError(f"unsupported JSON schema for performance comparison: {path} ({data.get('schema_version') or 'missing schema_version'})")
    if path.suffix.lower() == ".json":
        raise ValueError(f"unsupported JSON input for performance comparison: {path}")
    return analyzer.summarize(path)


def load_rows(path: Path, stale_after_ms: int = DEFAULT_STALE_AFTER_MS, now_ms: int | None = None) -> list[JsonObject]:
    data = load_json(path)
    if data.get("schema_version") == SCHEMA_VERSION and isinstance(data.get("rows"), list):
        return [normalize_comparison_row(row, fallback_id=f"{path.stem}-{index + 1}", stale_after_ms=stale_after_ms, now_ms=now_ms) for index, row in enumerate(data["rows"]) if isinstance(row, dict)]
    if data.get("schema_version") == analyzer.SCHEMA_VERSION and isinstance(data.get("metrics"), dict):
        return [comparison_row(data, stale_after_ms=stale_after_ms, now_ms=now_ms)]
    if data:
        raise ValueError(f"unsupported JSON schema for performance comparison: {path} ({data.get('schema_version') or 'missing schema_version'})")
    if path.suffix.lower() == ".json":
        raise ValueError(f"unsupported JSON input for performance comparison: {path}")
    return [comparison_row(load_summary(path), stale_after_ms=stale_after_ms, now_ms=now_ms)]


def compare(paths: list[Path], stale_after_ms: int = DEFAULT_STALE_AFTER_MS, now_ms: int | None = None) -> JsonObject:
    now_ms = current_time_ms() if now_ms is None else now_ms
    rows = [row for path in expand_sources(paths) for row in load_rows(path, stale_after_ms=stale_after_ms, now_ms=now_ms)]
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "run_count": len(rows),
        "rows": rows,
        "totals": comparison_totals(rows),
        "leaders": comparison_leaders(rows),
    }


def comparison_row(summary: JsonObject, stale_after_ms: int = DEFAULT_STALE_AFTER_MS, now_ms: int | None = None) -> JsonObject:
    run = summary.get("run") if isinstance(summary.get("run"), dict) else {}
    metrics = summary.get("metrics") if isinstance(summary.get("metrics"), dict) else {}
    run_id = str(run.get("id") or Path(str(summary.get("source") or "")).stem or "run")
    row = {
        "id": run_id,
        "label": str(run.get("label") or run_id),
        "source": str(run.get("source") or summary.get("source") or ""),
        "duration_ms": number_or_none(metrics.get("duration_ms", summary.get("duration_ms"))),
        "started_ms": number_or_none(run.get("started_ms")),
        "ended_ms": number_or_none(run.get("ended_ms")),
        "event_count": int(run.get("event_count") or summary.get("events") or 0),
        "turn_count": int(run.get("turn_count") or summary.get("turns") or 0),
        "coordination_mode": coordination_mode_from_summary(summary, metrics),
        "actor_count": int(metrics.get("actor_count") or len(summary.get("actors") or [])),
        "subagent_count": int(metrics.get("subagent_count") or len(summary.get("subagents") or [])),
        "command_count": int(metrics.get("command_count") or len(summary.get("commands") or [])),
        "completed_command_count": int(metrics.get("completed_command_count") or 0),
        "idle_gap_count": int(metrics.get("idle_gap_count") or len(summary.get("idle_gaps") or [])),
        "file_touch_count": number_or_none(metrics.get("file_touch_count")),
        "read_breadth_count": number_or_none(metrics.get("read_breadth_count")),
        "work_package_plan_count": number_or_none(metrics.get("work_package_plan_count")),
        "write_lease_count": number_or_none(metrics.get("write_lease_count")),
        "parallel_write_package_count": number_or_none(metrics.get("parallel_write_package_count")),
        "write_conflict_count": number_or_none(metrics.get("write_conflict_count")),
        "main_unplanned_edit_count": number_or_none(metrics.get("main_unplanned_edit_count")),
        "review_after_parallel_write_count": number_or_none(metrics.get("review_after_parallel_write_count")),
        "max_concurrent_agents": int(metrics.get("max_concurrent_agents") or 0),
        "parallel_efficiency": number_or_none(metrics.get("parallel_efficiency")),
        "main_wait_blocked_ms": number_or_none(metrics.get("main_wait_blocked_ms")),
        "reviewer_outcome_count": int(metrics.get("reviewer_outcome_count") or 0),
        "reviewer_accept_count": int(metrics.get("reviewer_accept_count") or 0),
        "reviewer_fix_required_count": int(metrics.get("reviewer_fix_required_count") or 0),
        "reviewer_reject_count": int(metrics.get("reviewer_reject_count") or 0),
        "reviewer_unknown_count": int(metrics.get("reviewer_unknown_count") or 0),
        "delegated_verification_count": int(metrics.get("delegated_verification_count") or 0),
        "delegated_verification_pass_count": int(metrics.get("delegated_verification_pass_count") or 0),
        "delegated_verification_fail_count": int(metrics.get("delegated_verification_fail_count") or 0),
        "delegated_verification_unknown_count": int(metrics.get("delegated_verification_unknown_count") or 0),
        "completed_closed_agent_count": int(metrics.get("completed_closed_agent_count") or 0),
        "completed_open_agent_count": int(metrics.get("completed_open_agent_count") or 0),
        "orphaned_agent_count": int(metrics.get("orphaned_agent_count") or 0),
        "closed_unwaited_agent_count": int(metrics.get("closed_unwaited_agent_count") or 0),
        "close_lagged_agent_count": int(metrics.get("close_lagged_agent_count") or 0),
        "subagent_close_lag_count": int(metrics.get("subagent_close_lag_count") or 0),
        "subagent_close_lag_total_ms": int(metrics.get("subagent_close_lag_total_ms") or 0),
        "tokens_per_command": number_or_none(metrics.get("tokens_per_command")),
        "total_tokens": int(metrics.get("total_tokens") or 0),
        "input_tokens": int(metrics.get("input_tokens") or (summary.get("usage") or {}).get("input_tokens") or 0),
        "output_tokens": int(metrics.get("output_tokens") or (summary.get("usage") or {}).get("output_tokens") or 0),
        "cached_input_tokens": int(metrics.get("cached_input_tokens") or (summary.get("usage") or {}).get("cached_input_tokens") or 0),
        **token_split_fields(metrics),
        "cache_ratio": metrics.get("cache_ratio"),
        "usage_state": str(run.get("usage_state") or (summary.get("usage_telemetry") or {}).get("state") or "unknown"),
        "lifecycle_state": str(run.get("lifecycle_state") or summary.get("lifecycle_state") or "unknown"),
        "slow_path": slow_path_from_summary(summary),
    }
    apply_static_stale(row, stale_after_ms=stale_after_ms, now_ms=current_time_ms() if now_ms is None else now_ms)
    row["flags"] = comparison_flags(row)
    return row


def normalize_comparison_row(row: JsonObject, fallback_id: str, stale_after_ms: int = DEFAULT_STALE_AFTER_MS, now_ms: int | None = None) -> JsonObject:
    row_id = str(row.get("id") or fallback_id)
    normalized = {
        "id": row_id,
        "label": str(row.get("label") or row_id),
        "source": str(row.get("source") or row_id),
        "duration_ms": number_or_none(row.get("duration_ms")),
        "started_ms": number_or_none(row.get("started_ms")),
        "ended_ms": number_or_none(row.get("ended_ms")),
        "event_count": int(row.get("event_count") or 0),
        "turn_count": int(row.get("turn_count") or 0),
        "coordination_mode": coordination_mode_from_row(row),
        "actor_count": int(row.get("actor_count") or 0),
        "subagent_count": int(row.get("subagent_count") or 0),
        "command_count": int(row.get("command_count") or 0),
        "completed_command_count": int(row.get("completed_command_count") or 0),
        "idle_gap_count": int(row.get("idle_gap_count") or 0),
        "file_touch_count": number_or_none(row.get("file_touch_count")),
        "read_breadth_count": number_or_none(row.get("read_breadth_count")),
        "work_package_plan_count": number_or_none(row.get("work_package_plan_count")),
        "write_lease_count": number_or_none(row.get("write_lease_count")),
        "parallel_write_package_count": number_or_none(row.get("parallel_write_package_count")),
        "write_conflict_count": number_or_none(row.get("write_conflict_count")),
        "main_unplanned_edit_count": number_or_none(row.get("main_unplanned_edit_count")),
        "review_after_parallel_write_count": number_or_none(row.get("review_after_parallel_write_count")),
        "delegation_policy": normalize_protocol_value(first_text(row.get("delegation_policy"), row.get("delegationPolicy")), DELEGATION_POLICY_SET) or None,
        "delegation_reason": first_text(row.get("delegation_reason"), row.get("delegationReason")) or None,
        "not_delegated_reason": first_text(row.get("not_delegated_reason"), row.get("notDelegatedReason")) or None,
        "work_package_source": normalize_protocol_value(first_text(row.get("work_package_source"), row.get("workPackageSource")), WORK_PACKAGE_SOURCE_SET) or None,
        "scout_draft_count": number_or_none(row.get("scout_draft_count")),
        "scout_draft_accepted_count": number_or_none(row.get("scout_draft_accepted_count")),
        "max_concurrent_agents": int(row.get("max_concurrent_agents") or 0),
        "parallel_efficiency": number_or_none(row.get("parallel_efficiency")),
        "main_wait_blocked_ms": number_or_none(row.get("main_wait_blocked_ms")),
        "reviewer_outcome_count": int(row.get("reviewer_outcome_count") or 0),
        "reviewer_accept_count": int(row.get("reviewer_accept_count") or 0),
        "reviewer_fix_required_count": int(row.get("reviewer_fix_required_count") or 0),
        "reviewer_reject_count": int(row.get("reviewer_reject_count") or 0),
        "reviewer_unknown_count": int(row.get("reviewer_unknown_count") or 0),
        "delegated_verification_count": int(row.get("delegated_verification_count") or 0),
        "delegated_verification_pass_count": int(row.get("delegated_verification_pass_count") or 0),
        "delegated_verification_fail_count": int(row.get("delegated_verification_fail_count") or 0),
        "delegated_verification_unknown_count": int(row.get("delegated_verification_unknown_count") or 0),
        "completed_closed_agent_count": int(row.get("completed_closed_agent_count") or 0),
        "completed_open_agent_count": int(row.get("completed_open_agent_count") or 0),
        "orphaned_agent_count": int(row.get("orphaned_agent_count") or 0),
        "closed_unwaited_agent_count": int(row.get("closed_unwaited_agent_count") or 0),
        "close_lagged_agent_count": int(row.get("close_lagged_agent_count") or 0),
        "subagent_close_lag_count": int(row.get("subagent_close_lag_count") or 0),
        "subagent_close_lag_total_ms": int(row.get("subagent_close_lag_total_ms") or 0),
        "tokens_per_command": number_or_none(row.get("tokens_per_command")),
        "total_tokens": int(row.get("total_tokens") or 0),
        "input_tokens": int(row.get("input_tokens") or 0),
        "output_tokens": int(row.get("output_tokens") or 0),
        "cached_input_tokens": int(row.get("cached_input_tokens") or 0),
        **token_split_fields(row),
        "cache_ratio": row.get("cache_ratio"),
        "usage_state": str(row.get("usage_state") or "unknown"),
        "lifecycle_state": str(row.get("lifecycle_state") or "unknown"),
        "slow_path": normalize_slow_path(row.get("slow_path")),
    }
    apply_static_stale(normalized, stale_after_ms=stale_after_ms, now_ms=current_time_ms() if now_ms is None else now_ms)
    normalized["flags"] = comparison_flags(normalized, flag_evidence_by_code(row.get("flags")))
    return normalized


def coordination_mode_from_summary(summary: JsonObject, metrics: JsonObject) -> str:
    run = summary.get("run") if isinstance(summary.get("run"), dict) else {}
    for container in (run, summary, metrics):
        mode = first_text(container.get("coordination_mode"), container.get("coordinationMode"))
        if mode:
            return normalize_coordination_mode(mode)
    modes = turn_coordination_modes(run) or turn_coordination_modes(summary)
    if modes:
        return aggregate_coordination_modes(modes)
    subagents = summary.get("subagents") if isinstance(summary.get("subagents"), list) else []
    roles = [str(subagent.get("role") or "") for subagent in subagents if isinstance(subagent, dict)]
    subagent_count = int(metrics.get("subagent_count") or len(subagents))
    return infer_rollout_turn_coordination_mode({"fileCount": 0, "subagentCount": subagent_count, "subagentRoles": roles})


def coordination_mode_from_row(row: JsonObject) -> str:
    mode = first_text(row.get("coordination_mode"), row.get("coordinationMode"))
    if mode:
        return normalize_coordination_mode(mode)
    subagent_count = int(row.get("subagent_count") or 0)
    return infer_rollout_turn_coordination_mode({"fileCount": 0, "subagentCount": subagent_count, "subagentRoles": []})


def turn_coordination_modes(container: JsonObject) -> list[str]:
    turns = container.get("turnSummaries") or container.get("turn_summaries")
    if not isinstance(turns, list):
        return []
    modes: list[str] = []
    for turn in turns:
        if not isinstance(turn, dict):
            continue
        mode = first_text(turn.get("coordinationMode"), turn.get("coordination_mode"))
        if mode:
            modes.append(normalize_coordination_mode(mode))
    return modes


def aggregate_coordination_modes(modes: list[str]) -> str:
    normalized = {normalize_coordination_mode(mode) for mode in modes}
    if "multi-round" in normalized:
        return "multi-round"
    if "execute-review" in normalized or {"execute-only", "critic-only"}.issubset(normalized):
        return "execute-review"
    if "execute-only" in normalized:
        return "execute-only"
    if "critic-only" in normalized:
        return "critic-only"
    if "scout-only" in normalized:
        return "scout-only"
    if "human-gated" in normalized:
        return "human-gated"
    if "external-probe" in normalized:
        return "external-probe"
    return "main-only"


def normalize_coordination_mode(value: object) -> str:
    text = str(value or "").strip().lower().replace("_", "-").replace(" ", "-")
    return text if text in COORDINATION_MODE_SET else "main-only"


def first_text(*values: object) -> str:
    for value in values:
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def normalize_protocol_value(value: str, allowed: set[str]) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return text if text in allowed else "other"


def current_time_ms() -> int:
    return int(datetime.now(timezone.utc).timestamp() * 1000)


def apply_static_stale(row: JsonObject, stale_after_ms: int, now_ms: int) -> None:
    if stale_after_ms <= 0 or row.get("lifecycle_state") != "running":
        return
    ended_ms = row.get("ended_ms")
    if not isinstance(ended_ms, (int, float)) or isinstance(ended_ms, bool):
        return
    if now_ms - int(ended_ms) > stale_after_ms:
        row["lifecycle_state"] = "stale"
        row["stale_after_ms"] = stale_after_ms


def comparison_flags(row: JsonObject, evidence_by_code: dict[str, str] | None = None) -> list[JsonObject]:
    evidence_by_code = evidence_by_code or {}
    flags: list[JsonObject] = []
    if row.get("lifecycle_state") == "stale":
        flags.append({"code": "stale", "label": "Stale", "severity": "warning", "evidence": evidence_by_code.get("stale") or stale_flag_evidence(row)})
    usage_state = row.get("usage_state")
    if usage_state == "missing":
        flags.append({"code": "usage-missing", "label": "No usage", "severity": "warning", "evidence": evidence_by_code.get("usage-missing") or "usage_state is missing"})
    elif usage_state == "pending":
        flags.append({"code": "usage-pending", "label": "Usage pending", "severity": "info", "evidence": evidence_by_code.get("usage-pending") or "usage_state is pending"})
    if (row.get("duration_ms") or 0) >= SLOW_RUN_MS:
        flags.append({"code": "slow", "label": "Slow", "severity": "warning", "evidence": evidence_by_code.get("slow") or slow_flag_evidence(row)})
    if (row.get("total_tokens") or 0) >= TOKEN_HEAVY_TOKENS:
        flags.append({"code": "token-heavy", "label": "Token heavy", "severity": "warning", "evidence": evidence_by_code.get("token-heavy") or f"total_tokens {row.get('total_tokens')} >= {TOKEN_HEAVY_TOKENS}"})
    if (row.get("completed_open_agent_count") or 0) > 0:
        flags.append({"code": "completed-open", "label": "Agent open", "severity": "info", "evidence": evidence_by_code.get("completed-open") or f"completed_open_agent_count {row.get('completed_open_agent_count')}"})
    if (row.get("orphaned_agent_count") or 0) > 0:
        flags.append({"code": "orphaned-agent", "label": "Agent orphaned", "severity": "warning", "evidence": evidence_by_code.get("orphaned-agent") or f"orphaned_agent_count {row.get('orphaned_agent_count')}"})
    if (row.get("closed_unwaited_agent_count") or 0) > 0:
        flags.append({"code": "closed-unwaited", "label": "Closed before result", "severity": "critical", "evidence": evidence_by_code.get("closed-unwaited") or f"closed_unwaited_agent_count {row.get('closed_unwaited_agent_count')}"})
    if (row.get("close_lagged_agent_count") or 0) > 0:
        flags.append({"code": "close-lagged", "label": "Close lagged", "severity": "info", "evidence": evidence_by_code.get("close-lagged") or f"close_lagged_agent_count {row.get('close_lagged_agent_count')}"})
    if small_task_delegated(row):
        flags.append(
            {
                "code": "small-task-delegated",
                "label": "Small delegation",
                "severity": "info",
                "evidence": evidence_by_code.get("small-task-delegated") or "delegated run with <=1 completed command and <=1 turn",
            }
        )
    if review_gate_missing_candidate(row):
        flags.append(
            {
                "code": "review-gate-missing-candidate",
                "label": "Review missing",
                "severity": "info",
                "evidence": evidence_by_code.get("review-gate-missing-candidate") or review_gate_candidate_evidence(row),
            }
        )
    if scout_missing_candidate(row):
        flags.append(
            {
                "code": "scout-missing-candidate",
                "label": "Scout missing",
                "severity": "info",
                "evidence": evidence_by_code.get("scout-missing-candidate") or scout_candidate_evidence(row),
            }
        )
    return flags


def small_task_delegated(row: JsonObject) -> bool:
    return int(row.get("subagent_count") or 0) > 0 and int(row.get("completed_command_count") or 0) <= 1 and int(row.get("turn_count") or 0) <= 1


def review_gate_missing_candidate(row: JsonObject) -> bool:
    if normalize_coordination_mode(row.get("coordination_mode")) != "main-only":
        return False
    if int(row.get("subagent_count") or 0) > 0:
        return False
    if int(row.get("reviewer_outcome_count") or 0) > 0:
        return False
    return (row.get("duration_ms") or 0) >= SLOW_RUN_MS or (row.get("total_tokens") or 0) >= TOKEN_HEAVY_TOKENS


def scout_missing_candidate(row: JsonObject) -> bool:
    if normalize_coordination_mode(row.get("coordination_mode")) != "main-only":
        return False
    if int(row.get("subagent_count") or 0) > 0:
        return False
    read_breadth = number_or_none(row.get("read_breadth_count"))
    file_touch = number_or_none(row.get("file_touch_count"))
    breadth = max([value for value in (read_breadth, file_touch) if value is not None], default=0)
    return breadth >= 4


def review_gate_candidate_evidence(row: JsonObject) -> str:
    reasons: list[str] = []
    if (row.get("duration_ms") or 0) >= SLOW_RUN_MS:
        reasons.append(f"duration_ms {row.get('duration_ms')} >= {SLOW_RUN_MS}")
    if (row.get("total_tokens") or 0) >= TOKEN_HEAVY_TOKENS:
        reasons.append(f"total_tokens {row.get('total_tokens')} >= {TOKEN_HEAVY_TOKENS}")
    detail = "; ".join(reasons) if reasons else "heavy main-thread work"
    return f"main-only run with no reviewer outcome; {detail}"


def scout_candidate_evidence(row: JsonObject) -> str:
    read_breadth = number_or_none(row.get("read_breadth_count"))
    file_touch = number_or_none(row.get("file_touch_count"))
    rows = []
    if read_breadth is not None:
        rows.append(f"read_breadth_count {read_breadth:g} >= 4")
    if file_touch is not None:
        rows.append(f"file_touch_count {file_touch:g} >= 4")
    detail = "; ".join(rows) if rows else "read breadth >= 4"
    return f"main-only run with no scout sidecar; {detail}"


def flag_evidence_by_code(flags: Any) -> dict[str, str]:
    evidence: dict[str, str] = {}
    for flag in (flags if isinstance(flags, list) else []):
        if not isinstance(flag, dict):
            continue
        code = str(flag.get("code") or "")
        value = flag.get("evidence")
        if code and isinstance(value, str):
            evidence[code] = value
    return evidence


def slow_flag_evidence(row: JsonObject) -> str:
    base = f"duration_ms {row.get('duration_ms')} >= {SLOW_RUN_MS}"
    slow_path = row.get("slow_path")
    if not isinstance(slow_path, dict):
        return base
    return f"{base}; largest segment: {slow_path_text(slow_path)}"


def stale_flag_evidence(row: JsonObject) -> str:
    ended_ms = row.get("ended_ms")
    threshold = row.get("stale_after_ms") or DEFAULT_STALE_AFTER_MS
    if isinstance(ended_ms, (int, float)) and not isinstance(ended_ms, bool):
        return f"last event ended_ms {int(ended_ms)} is older than stale_after_ms {int(threshold)}"
    return "lifecycle_state is stale"


def slow_path_text(slow_path: JsonObject) -> str:
    kind = str(slow_path.get("kind") or "segment")
    label = str(slow_path.get("label") or "")
    detail = str(slow_path.get("detail") or "")
    duration_ms = slow_path.get("duration_ms")
    duration = f"{duration_ms}ms" if isinstance(duration_ms, (int, float)) else "unknown"
    parts = [kind, duration]
    if label:
        parts.append(label)
    if detail:
        parts.append(f"({detail})")
    return " ".join(parts)


def slow_path_from_summary(summary: JsonObject) -> JsonObject | None:
    candidates: list[JsonObject] = []
    for item in summary.get("subagents") or []:
        if not isinstance(item, dict) or not isinstance(item.get("duration_ms"), (int, float)):
            continue
        candidates.append(
            {
                "kind": "subagent",
                "label": str(item.get("role") or item.get("thread_id") or "subagent"),
                "detail": subagent_detail(item),
                "duration_ms": item["duration_ms"],
            }
        )
    for item in summary.get("commands") or []:
        if not isinstance(item, dict) or not isinstance(item.get("duration_ms"), (int, float)):
            continue
        candidates.append(
            {
                "kind": "command",
                "label": str(item.get("command") or item.get("id") or "command"),
                "detail": str(item.get("status") or ""),
                "duration_ms": item["duration_ms"],
            }
        )
    for item in summary.get("idle_gaps") or []:
        if not isinstance(item, dict) or not isinstance(item.get("gap_ms"), (int, float)):
            continue
        candidates.append(
            {
                "kind": "idle_gap",
                "label": f"{item.get('from') or '?'} -> {item.get('to') or '?'}",
                "detail": "gap",
                "duration_ms": item["gap_ms"],
            }
        )
    if not candidates:
        return None
    selected = sorted(candidates, key=lambda item: (-(item.get("duration_ms") or 0), str(item.get("kind") or ""), str(item.get("label") or "")))[0]
    return normalize_slow_path(selected)


def normalize_slow_path(value: Any) -> JsonObject | None:
    if not isinstance(value, dict):
        return None
    duration_ms = value.get("duration_ms")
    if duration_ms is None:
        duration_ms = value.get("sort_ms")
    return {
        "kind": str(value.get("kind") or "segment"),
        "label": str(value.get("label") or ""),
        "detail": str(value.get("detail") or ""),
        "duration_ms": number_or_none(duration_ms),
        "target_index": number_or_none(value.get("target_index")),
    }


def subagent_detail(item: JsonObject) -> str:
    parts = [f"{int(item.get('events') or 0)} events"]
    lifecycle = str(item.get("lifecycle_state") or "")
    run_ms = number_or_none(item.get("run_ms"))
    close_lag_ms = number_or_none(item.get("close_lag_ms"))
    if lifecycle:
        parts.append(lifecycle.replace("_", " "))
    if run_ms is not None:
        parts.append(f"run {format_ms(run_ms)}")
    if close_lag_ms is not None and close_lag_ms > 0:
        parts.append(f"close lag {format_ms(close_lag_ms)}")
    return "; ".join(parts)


def format_ms(value: int | float) -> str:
    seconds = int(round(value / 1000))
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def number_or_none(value: Any) -> int | float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    return None


def token_split_fields(container: JsonObject) -> JsonObject:
    fields = {key: number_or_none(container.get(key)) for key in TOKEN_SPLIT_KEYS}
    fields["model_token_totals"] = normalize_model_token_totals(container.get("model_token_totals"))
    return fields


def normalize_model_token_totals(value: object) -> JsonObject | None:
    if not isinstance(value, dict):
        return None
    totals: dict[str, int | float] = {}
    for key, count in value.items():
        token_count = number_or_none(count)
        if token_count is None or token_count < 0:
            continue
        model = str(key or "").strip()
        if model:
            totals[model] = token_count
    return totals or None


def comparison_totals(rows: list[JsonObject]) -> JsonObject:
    totals = {
        "duration_ms": sum(row["duration_ms"] or 0 for row in rows),
        "event_count": sum(row["event_count"] for row in rows),
        "turn_count": sum(row["turn_count"] for row in rows),
        "subagent_count": sum(row["subagent_count"] for row in rows),
        "command_count": sum(row["command_count"] for row in rows),
        "completed_command_count": sum(row["completed_command_count"] for row in rows),
        "idle_gap_count": sum(row["idle_gap_count"] for row in rows),
        "reviewer_outcome_count": sum(row["reviewer_outcome_count"] for row in rows),
        "reviewer_accept_count": sum(row["reviewer_accept_count"] for row in rows),
        "reviewer_fix_required_count": sum(row["reviewer_fix_required_count"] for row in rows),
        "reviewer_reject_count": sum(row["reviewer_reject_count"] for row in rows),
        "reviewer_unknown_count": sum(row["reviewer_unknown_count"] for row in rows),
        "delegated_verification_count": sum(row["delegated_verification_count"] for row in rows),
        "delegated_verification_pass_count": sum(row["delegated_verification_pass_count"] for row in rows),
        "delegated_verification_fail_count": sum(row["delegated_verification_fail_count"] for row in rows),
        "delegated_verification_unknown_count": sum(row["delegated_verification_unknown_count"] for row in rows),
        "completed_closed_agent_count": sum(row["completed_closed_agent_count"] for row in rows),
        "completed_open_agent_count": sum(row["completed_open_agent_count"] for row in rows),
        "orphaned_agent_count": sum(row["orphaned_agent_count"] for row in rows),
        "closed_unwaited_agent_count": sum(row["closed_unwaited_agent_count"] for row in rows),
        "close_lagged_agent_count": sum(row["close_lagged_agent_count"] for row in rows),
        "subagent_close_lag_count": sum(row["subagent_close_lag_count"] for row in rows),
        "subagent_close_lag_total_ms": sum(row["subagent_close_lag_total_ms"] for row in rows),
        "total_tokens": sum(row["total_tokens"] for row in rows),
        "input_tokens": sum(row["input_tokens"] for row in rows),
        "output_tokens": sum(row["output_tokens"] for row in rows),
        "cached_input_tokens": sum(row["cached_input_tokens"] for row in rows),
        "reported_usage_runs": sum(1 for row in rows if row["usage_state"] in {"reported", "partial"}),
        "pending_usage_runs": sum(1 for row in rows if row["usage_state"] == "pending"),
        "missing_usage_runs": sum(1 for row in rows if row["usage_state"] == "missing"),
        "flagged_runs": sum(1 for row in rows if row.get("flags")),
        "flag_counts": flag_counts(rows),
        "tokens_per_command": (sum(row["total_tokens"] for row in rows) / sum(row["completed_command_count"] for row in rows)) if sum(row["completed_command_count"] for row in rows) else None,
    }
    totals.update({key: optional_counter_sum(rows, key) for key in PARALLEL_WRITE_COUNTER_KEYS})
    return totals


def optional_counter_sum(rows: list[JsonObject], key: str) -> int | None:
    values = [int(row[key]) for row in rows if isinstance(row.get(key), (int, float)) and not isinstance(row.get(key), bool)]
    return sum(values) if values else None


def flag_counts(rows: list[JsonObject]) -> JsonObject:
    counts: dict[str, int] = {}
    for row in rows:
        for flag in row.get("flags") or []:
            if not isinstance(flag, dict):
                continue
            code = str(flag.get("code") or "")
            if not code:
                continue
            counts[code] = counts.get(code, 0) + 1
    return {code: count for code, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))}


def comparison_leaders(rows: list[JsonObject]) -> JsonObject:
    return {
        "longest_duration": leader(rows, "duration_ms"),
        "most_tokens": leader(rows, "total_tokens"),
        "most_subagents": leader(rows, "subagent_count"),
        "most_commands": leader(rows, "command_count"),
    }


def leader(rows: list[JsonObject], field: str) -> JsonObject | None:
    if not rows:
        return None
    selected = sorted(rows, key=lambda row: (-(row.get(field) or 0), str(row.get("id") or "")))[0]
    return {"id": selected["id"], "label": selected["label"], "source": selected["source"], "value": selected.get(field)}


def render_table(payload: JsonObject) -> str:
    rows = payload["rows"]
    if not rows:
        return "No runs."
    header = "run\tduration_ms\ttokens\ttokens_per_command\tsubagents\tcommands\tusage\tflags"
    lines = [header]
    for row in rows:
        lines.append(
            "\t".join(
                [
                    str(row["id"]),
                    str(row["duration_ms"] if row["duration_ms"] is not None else ""),
                    str(row["total_tokens"]),
                    str(int(row["tokens_per_command"])) if row.get("tokens_per_command") is not None else "",
                    str(row["subagent_count"]),
                    str(row["command_count"]),
                    str(row["usage_state"]),
                    ",".join(str(flag.get("code") or "") for flag in row.get("flags", []) if isinstance(flag, dict)),
                ]
            )
        )
    return "\n".join(lines)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs="+", help="JSONL traces, performance JSON, comparison JSON, or glob patterns.")
    parser.add_argument("-o", "--output", type=Path, help="Write comparison output to this path. Defaults to stdout.")
    parser.add_argument("--format", choices=["json", "table"], default="json", help="Output format.")
    parser.add_argument("--stale-after", type=float, default=DEFAULT_STALE_AFTER_MS / 1000, help="Seconds after the last event before a running trace is flagged stale. Use 0 to disable.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    try:
        payload = compare(args.paths, stale_after_ms=max(0, int(args.stale_after * 1000)))
    except ValueError as exc:
        print(f"compare failed: {exc}", file=sys.stderr)
        return 2
    content = render_table(payload) if args.format == "table" else json.dumps(payload, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content + "\n", encoding="utf-8")
    else:
        print(content)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
