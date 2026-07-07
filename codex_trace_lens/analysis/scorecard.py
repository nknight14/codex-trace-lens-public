"""Build a delegation scorecard from Trace Lens comparison rows."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from codex_trace_lens import thresholds
from codex_trace_lens.analysis import compare as comparison
from codex_trace_lens.analysis import trends
from codex_trace_lens.contracts import DELEGATION_POLICIES, DELEGATION_SCORECARD_SCHEMA, WORK_PACKAGE_SOURCES


JsonObject = dict[str, Any]
DEFAULT_MATRIX_VERSION = "2026-07"
DELEGATION_POLICY_SET = set(DELEGATION_POLICIES)
WORK_PACKAGE_SOURCE_SET = set(WORK_PACKAGE_SOURCES)
HIGH_BLOCKED_WAIT_MS = 60_000
TOKEN_SHARE_MISSING_REASON = (
    "comparison rows do not yet expose source-specific main/subagent token split; "
    "Desktop rollout sources can support this later, while wrapper traces may remain aggregate-only"
)
QUOTA_TOKEN_SPLIT_MISSING_REASON = (
    "comparison rows do not yet expose role-level token split; "
    "Desktop rollout sources can support this later, while wrapper traces may remain aggregate-only"
)
QUOTA_MODEL_TOKEN_MISSING_REASON = "comparison rows do not yet expose model_token_totals"
QUOTA_WEIGHTS_MISSING_REASON = "quota weight config was not provided; estimates are local assumptions, not billing data"
MAIN_REWORK_MISSING_REASON = "comparison rows do not yet expose main-thread rework after delegated failure"
DELEGATION_OPPORTUNITY_MISSING_REASON = (
    "comparison rows do not yet expose recipe labels or explicit decision records; "
    "recipe-chain and reasonable-delegation counts stay null"
)
SCOUT_EVIDENCE_MISSING_REASON = "comparison rows do not yet expose file-touch or read-breadth counts; scout opportunities stay null"
PARALLEL_WRITE_MISSING_REASON = (
    "comparison rows do not yet expose declared work-package plans, write leases, "
    "observed write conflicts, main-thread unplanned edits, or review-after-parallel-write evidence"
)
DELEGATION_PROTOCOL_MISSING_REASON = (
    "comparison rows do not yet expose explicit delegation policy, work-package source, "
    "or scout-draft accept/reject decision records"
)
PARALLEL_WRITE_COUNTER_KEYS = (
    "work_package_plan_count",
    "write_lease_count",
    "parallel_write_package_count",
    "write_conflict_count",
    "main_unplanned_edit_count",
    "review_after_parallel_write_count",
)
DELEGATION_PROTOCOL_COUNTER_KEYS = (
    "scout_draft_count",
    "scout_draft_accepted_count",
)
TOKEN_SPLIT_KEYS = (
    "main_thread_tokens",
    "subagent_tokens",
    "reviewer_tokens",
    "executor_tokens",
    "expensive_model_tokens",
)


def build_scorecard(
    paths: list[Path],
    matrix_version: str = DEFAULT_MATRIX_VERSION,
    delegation_policy: str | None = None,
    quota_weights: JsonObject | None = None,
) -> JsonObject:
    compare_payload = comparison.compare(paths)
    rows = [row for row in compare_payload.get("rows", []) if isinstance(row, dict)]
    spawn_overhead = trends.estimate_spawn_overhead(rows)
    run_count = len(rows)
    delegated_rows = [row for row in rows if int(row.get("subagent_count") or 0) > 0]
    small_task_delegated = [row for row in delegated_rows if comparison.small_task_delegated(row)]
    heavy_main_only = [
        row
        for row in rows
        if comparison.normalize_coordination_mode(row.get("coordination_mode")) == "main-only"
        and (
            (row.get("duration_ms") or 0) >= thresholds.COMPARISON_SLOW_RUN_MS
            or (row.get("total_tokens") or 0) >= thresholds.COMPARISON_TOKEN_HEAVY_TOKENS
        )
    ]
    review_gate_candidates = [row for row in rows if comparison.review_gate_missing_candidate(row)]
    scout_evidence_available = any(row.get("read_breadth_count") is not None or row.get("file_touch_count") is not None for row in rows)
    scout_candidates = [row for row in rows if comparison.scout_missing_candidate(row)] if scout_evidence_available else []
    fit_missing_reasons = [DELEGATION_OPPORTUNITY_MISSING_REASON]
    if not scout_evidence_available:
        fit_missing_reasons.insert(0, SCOUT_EVIDENCE_MISSING_REASON)
    parallel_values = [
        float(row["parallel_efficiency"])
        for row in rows
        if isinstance(row.get("parallel_efficiency"), (int, float)) and not isinstance(row.get("parallel_efficiency"), bool)
    ]
    wait_values = [
        float(row["main_wait_blocked_ms"])
        for row in rows
        if isinstance(row.get("main_wait_blocked_ms"), (int, float)) and not isinstance(row.get("main_wait_blocked_ms"), bool)
    ]
    reviewer_accept = sum(int(row.get("reviewer_accept_count") or 0) for row in rows)
    reviewer_fix_required = sum(int(row.get("reviewer_fix_required_count") or 0) for row in rows)
    reviewer_reject = sum(int(row.get("reviewer_reject_count") or 0) for row in rows)
    reviewer_unknown = sum(int(row.get("reviewer_unknown_count") or 0) for row in rows)
    reviewer_known = reviewer_accept + reviewer_fix_required + reviewer_reject
    verification_pass = sum(int(row.get("delegated_verification_pass_count") or 0) for row in rows)
    verification_fail = sum(int(row.get("delegated_verification_fail_count") or 0) for row in rows)
    verification_unknown = sum(int(row.get("delegated_verification_unknown_count") or 0) for row in rows)
    verification_known = verification_pass + verification_fail
    completed_closed = sum(int(row.get("completed_closed_agent_count") or 0) for row in rows)
    completed_open = sum(int(row.get("completed_open_agent_count") or 0) for row in rows)
    orphaned = sum(int(row.get("orphaned_agent_count") or 0) for row in rows)
    closed_unwaited = sum(int(row.get("closed_unwaited_agent_count") or 0) for row in rows)
    close_lagged = sum(int(row.get("close_lagged_agent_count") or 0) for row in rows)
    close_lag_count = sum(int(row.get("subagent_close_lag_count") or 0) for row in rows)
    close_lag_total_ms = sum(int(row.get("subagent_close_lag_total_ms") or 0) for row in rows)
    parallel_write = parallel_write_group(rows)
    delegation_protocol = delegation_protocol_group(rows, delegation_policy=delegation_policy)
    quota_economics = quota_economics_group(rows, quota_weights=quota_weights)
    main_thread_token_share = quota_economics["token_mix"]["main_thread_token_share"]
    total_wait = sum(wait_values) if wait_values else None
    return {
        "schema_version": DELEGATION_SCORECARD_SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "matrix_version": matrix_version,
        "source": {
            "kind": "comparison_rows",
            "input_count": len(paths),
            "comparison_run_count": run_count,
        },
        "run_count": run_count,
        "groups": {
            "delegation_economics": {
                "delegated_run_count": len(delegated_rows),
                "delegation_rate": ratio(len(delegated_rows), run_count),
                "small_task_delegated_run_count": len(small_task_delegated),
                "estimated_spawn_overhead_tokens": spawn_overhead.get("tokens"),
                "spawn_overhead_sample_count": int(spawn_overhead.get("sample_count") or 0),
            },
            "parallel_effectiveness": {
                "rows_with_parallel_efficiency": len(parallel_values),
                "average_parallel_efficiency": average(parallel_values),
                "total_main_wait_blocked_ms": int(total_wait) if total_wait is not None else None,
                "average_main_wait_blocked_ms": average(wait_values),
                "high_blocked_run_count": sum(1 for value in wait_values if value >= HIGH_BLOCKED_WAIT_MS),
                "main_thread_token_share": main_thread_token_share,
                "main_thread_token_share_missing_reason": "" if main_thread_token_share is not None else TOKEN_SHARE_MISSING_REASON,
            },
            "quota_economics": quota_economics,
            "quality_gates": {
                "reviewer_outcome_count": reviewer_known + reviewer_unknown,
                "reviewer_known_outcome_count": reviewer_known,
                "reviewer_accept_count": reviewer_accept,
                "reviewer_fix_required_count": reviewer_fix_required,
                "reviewer_reject_count": reviewer_reject,
                "reviewer_unknown_count": reviewer_unknown,
                "reviewer_fix_required_rate": ratio(reviewer_fix_required, reviewer_known),
                "delegated_verification_count": verification_known + verification_unknown,
                "delegated_verification_known_count": verification_known,
                "delegated_verification_pass_count": verification_pass,
                "delegated_verification_fail_count": verification_fail,
                "delegated_verification_unknown_count": verification_unknown,
                "delegated_verification_pass_rate": ratio(verification_pass, verification_known),
                "repair_round_count": reviewer_fix_required + reviewer_reject if reviewer_known else None,
                "premature_close_count": closed_unwaited,
                "missing_reason": "" if reviewer_known or verification_known else "comparison rows do not yet expose reviewer outcomes or delegated verification results",
            },
            "delegation_fit": {
                "overdelegation_candidate_count": len(small_task_delegated),
                "small_task_delegated_count": len(small_task_delegated),
                "underdelegation_candidate_count": len(review_gate_candidates) + len(scout_candidates),
                "review_gate_missing_candidate_count": len(review_gate_candidates),
                "scout_missing_candidate_count": len(scout_candidates) if scout_evidence_available else None,
                "reasonable_delegation_count": None,
                "heavy_main_only_run_count": len(heavy_main_only),
                "recipe_chain_candidate_count": None,
                "lifecycle_issue_count": completed_open + orphaned + closed_unwaited + close_lagged,
                "premature_close_count": closed_unwaited,
                "missing_reason": "; ".join(fit_missing_reasons),
            },
            "lifecycle_hygiene": {
                "completed_closed_agent_count": completed_closed,
                "completed_open_agent_count": completed_open,
                "orphaned_agent_count": orphaned,
                "closed_unwaited_agent_count": closed_unwaited,
                "close_lagged_agent_count": close_lagged,
                "close_lag_threshold_ms": thresholds.SUBAGENT_CLOSE_LAG_MS,
                "subagent_close_lag_count": close_lag_count,
                "subagent_close_lag_total_ms": close_lag_total_ms,
                "average_close_lag_ms": average_from_total(close_lag_total_ms, close_lag_count),
                "hygiene_issue_count": completed_open + orphaned + closed_unwaited + close_lagged,
                "missing_reason": "" if completed_closed or completed_open or orphaned or closed_unwaited else "comparison rows contain no delegated agent lifecycle evidence",
            },
            "parallel_write": parallel_write,
            "delegation_protocol": delegation_protocol,
            "calibration_and_drift": {
                "matrix_version": matrix_version,
                "matrix_deviation_count": None,
                "planner_drift_count": None,
                "missing_reason": "planner declared evidence and matrix decision records are not yet linked to comparison rows",
            },
        },
    }


def ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def average(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 4) if values else None


def average_from_total(total: int, count: int) -> float | None:
    return round(total / count, 4) if count else None


def quota_economics_group(rows: list[JsonObject], *, quota_weights: JsonObject | None = None) -> JsonObject:
    row_count = len(rows)
    total_tokens = sum(int(row.get("total_tokens") or 0) for row in rows)
    role_coverage = row_coverage_count(rows, ("main_thread_tokens", "subagent_tokens"))
    reviewer_executor_coverage = row_coverage_count(rows, ("reviewer_tokens", "executor_tokens"))
    model_coverage = row_model_token_coverage_count(rows)
    role_complete = row_count > 0 and role_coverage == row_count
    reviewer_executor_complete = row_count > 0 and reviewer_executor_coverage == row_count
    model_complete = row_count > 0 and model_coverage == row_count
    explicit_expensive_complete = row_count > 0 and row_coverage_count(rows, ("expensive_model_tokens",)) == row_count
    model_totals = aggregate_model_token_totals(rows) if model_complete else {}
    token_mix = {
        "total_tokens": total_tokens,
        "rows_with_role_token_split": role_coverage,
        "rows_with_reviewer_executor_token_split": reviewer_executor_coverage,
        "rows_with_model_token_totals": model_coverage,
        "main_thread_tokens": optional_counter_sum(rows, "main_thread_tokens") if role_complete else None,
        "subagent_tokens": optional_counter_sum(rows, "subagent_tokens") if role_complete else None,
        "reviewer_tokens": optional_counter_sum(rows, "reviewer_tokens") if reviewer_executor_complete else None,
        "executor_tokens": optional_counter_sum(rows, "executor_tokens") if reviewer_executor_complete else None,
        "expensive_model_tokens": expensive_model_tokens(rows, model_totals=model_totals) if (explicit_expensive_complete or model_complete) else None,
    }
    token_mix["main_thread_token_share"] = ratio_optional(token_mix["main_thread_tokens"], total_tokens)
    token_mix["expensive_model_token_share"] = ratio_optional(token_mix["expensive_model_tokens"], total_tokens)
    token_mix["reviewer_token_ratio"] = ratio_optional(token_mix["reviewer_tokens"], token_mix["executor_tokens"])
    missing_reasons = []
    if row_count == 0:
        missing_reasons.append("no comparison rows")
    if not role_complete:
        missing_reasons.append(f"{QUOTA_TOKEN_SPLIT_MISSING_REASON} (coverage {role_coverage}/{row_count})")
    if token_mix["expensive_model_tokens"] is None:
        missing_reasons.append(f"expensive_model_tokens or model_token_totals are not fully available (model coverage {model_coverage}/{row_count})")
    if token_mix["reviewer_token_ratio"] is None:
        missing_reasons.append(f"reviewer/executor token split is not fully available (coverage {reviewer_executor_coverage}/{row_count})")
    token_mix["missing_reason"] = "; ".join(missing_reasons)

    estimate = quota_estimate_group(model_totals, quota_weights=quota_weights, model_coverage=model_coverage, row_count=row_count)
    reviewer_ratio = token_mix["reviewer_token_ratio"]
    cost_risk_missing = [] if reviewer_ratio is not None else ["reviewer/executor token split is not available"]
    cost_risk_missing.append(MAIN_REWORK_MISSING_REASON)
    return {
        "mode": "subscription_quota",
        "cash_claim": "not_estimated",
        "cash_claim_reason": "Trace Lens reports quota/throughput economics; cash impact depends on whether the subscription quota is a real bottleneck.",
        "token_mix": token_mix,
        "quota_estimate": estimate,
        "cost_risks": {
            "reviewer_cost_center_candidate": None if reviewer_ratio is None else reviewer_ratio > 1,
            "main_rework_cost_candidate": None,
            "missing_reason": "; ".join(cost_risk_missing),
        },
    }


def aggregate_model_token_totals(rows: list[JsonObject]) -> JsonObject:
    totals: dict[str, int | float] = {}
    for row in rows:
        model_totals = row.get("model_token_totals")
        if not isinstance(model_totals, dict):
            continue
        for model, count in model_totals.items():
            if isinstance(count, bool) or not isinstance(count, (int, float)) or count < 0:
                continue
            model_key = str(model or "").strip()
            if not model_key:
                continue
            totals[model_key] = totals.get(model_key, 0) + count
    return dict(sorted(totals.items()))


def expensive_model_tokens(rows: list[JsonObject], *, model_totals: JsonObject) -> int | float | None:
    if row_coverage_count(rows, ("expensive_model_tokens",)) == len(rows) and rows:
        explicit = optional_counter_sum(rows, "expensive_model_tokens")
        if explicit is not None:
            return explicit
    if not model_totals:
        return None
    values = [count for model, count in model_totals.items() if is_expensive_model_key(model)]
    return sum(values) if values else 0


def row_coverage_count(rows: list[JsonObject], keys: tuple[str, ...]) -> int:
    return sum(1 for row in rows if all(isinstance(row.get(key), (int, float)) and not isinstance(row.get(key), bool) for key in keys))


def row_model_token_coverage_count(rows: list[JsonObject]) -> int:
    return sum(1 for row in rows if isinstance(row.get("model_token_totals"), dict) and bool(row.get("model_token_totals")))


def is_expensive_model_key(model: str) -> bool:
    value = model.lower().replace("_", "-")
    if "mini" in value:
        return False
    if "gpt-5.5" in value:
        return True
    if "gpt-5.4" in value and ("high" in value or "xhigh" in value):
        return True
    return False


def quota_estimate_group(
    model_totals: JsonObject,
    *,
    quota_weights: JsonObject | None = None,
    model_coverage: int = 0,
    row_count: int = 0,
) -> JsonObject:
    normalized = normalize_quota_weights(quota_weights)
    weights = normalized["weights"]
    version = normalized["version"]
    weighted_by_model: dict[str, float] = {}
    for model, count in model_totals.items():
        weight = weight_for_model(model, weights)
        if weight is None:
            continue
        weighted_by_model[model] = round(float(count) * weight, 4)
    estimated = round(sum(weighted_by_model.values()), 4) if weighted_by_model else None
    missing_reasons = []
    if row_count == 0:
        missing_reasons.append("no comparison rows")
    if model_coverage != row_count or not model_totals:
        missing_reasons.append(f"{QUOTA_MODEL_TOKEN_MISSING_REASON} (coverage {model_coverage}/{row_count})")
    if not weights:
        missing_reasons.append(QUOTA_WEIGHTS_MISSING_REASON)
    elif len(weighted_by_model) < len(model_totals):
        missing_reasons.append("some model_token_totals have no configured quota weight")
    return {
        "weight_version": version,
        "estimated_quota_burn": estimated,
        "weighted_tokens_by_model": weighted_by_model or None,
        "model_token_total_count": len(model_totals),
        "model_weight_count": len(weights),
        "missing_reason": "; ".join(missing_reasons),
    }


def normalize_quota_weights(value: JsonObject | None) -> JsonObject:
    if not isinstance(value, dict):
        return {"version": None, "weights": {}}
    raw_weights = value.get("weights") if isinstance(value.get("weights"), dict) else value
    weights: dict[str, float] = {}
    for model, weight in raw_weights.items():
        if isinstance(weight, bool) or not isinstance(weight, (int, float)) or weight < 0:
            continue
        model_key = str(model or "").strip()
        if model_key:
            weights[model_key.lower()] = float(weight)
    version = str(value.get("version") or "").strip() if isinstance(value.get("version"), str) else None
    return {"version": version, "weights": weights}


def weight_for_model(model: str, weights: dict[str, float]) -> float | None:
    key = str(model or "").strip().lower()
    if key in weights:
        return weights[key]
    collapsed = key.replace(" · ", ":").replace(" ", ":")
    if collapsed in weights:
        return weights[collapsed]
    model_only = collapsed.split(":", 1)[0]
    return weights.get(model_only)


def ratio_optional(numerator: int | float | None, denominator: int | float | None) -> float | None:
    if numerator is None or denominator is None or denominator == 0:
        return None
    return round(float(numerator) / float(denominator), 4)


def parallel_write_group(rows: list[JsonObject]) -> JsonObject:
    counts = {key: optional_counter_sum(rows, key) for key in PARALLEL_WRITE_COUNTER_KEYS}
    parallel_packages = counts["parallel_write_package_count"]
    reviewed = counts["review_after_parallel_write_count"]
    evidence_available = any(value is not None for value in counts.values())
    return {
        **counts,
        "review_after_parallel_write_rate": ratio(reviewed or 0, parallel_packages or 0) if parallel_packages is not None and reviewed is not None else None,
        "missing_reason": "" if evidence_available else PARALLEL_WRITE_MISSING_REASON,
    }


def delegation_protocol_group(rows: list[JsonObject], *, delegation_policy: str | None = None) -> JsonObject:
    policy_counts = optional_text_counts(rows, "delegation_policy", allowed=DELEGATION_POLICY_SET)
    source_counts = optional_text_counts(rows, "work_package_source", allowed=WORK_PACKAGE_SOURCE_SET)
    counters = {key: optional_counter_sum(rows, key) for key in DELEGATION_PROTOCOL_COUNTER_KEYS}
    row_evidence_available = bool(policy_counts or source_counts or any(value is not None for value in counters.values()))
    return {
        "active_policy": normalize_protocol_value(delegation_policy, DELEGATION_POLICY_SET) or None,
        "delegation_policy_counts": policy_counts or None,
        "work_package_source_counts": source_counts or None,
        **counters,
        "missing_reason": "" if row_evidence_available else DELEGATION_PROTOCOL_MISSING_REASON,
    }


def optional_counter_sum(rows: list[JsonObject], key: str) -> int | None:
    values = [int(row[key]) for row in rows if isinstance(row.get(key), (int, float)) and not isinstance(row.get(key), bool)]
    return sum(values) if values else None


def optional_text_counts(rows: list[JsonObject], key: str, *, allowed: set[str]) -> JsonObject:
    counts: dict[str, int] = {}
    for row in rows:
        text = normalize_protocol_value(row.get(key), allowed)
        if not text:
            continue
        counts[text] = counts.get(text, 0) + 1
    return {key: value for key, value in sorted(counts.items(), key=lambda item: (-item[1], item[0]))}


def normalize_protocol_value(value: object, allowed: set[str]) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return text if text in allowed else "other"


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs="+", help="Comparison JSON, performance JSON, or trace JSONL inputs.")
    parser.add_argument("-o", "--output", type=Path, default=None, help="Write scorecard JSON to this path.")
    parser.add_argument("--matrix-version", default=DEFAULT_MATRIX_VERSION, help="Adaptive delegation matrix version used for calibration.")
    parser.add_argument("--delegation-policy", default=None, help="Optional active delegation intervention label, e.g. delegation-heavy-dogfood.")
    parser.add_argument("--quota-weights", type=Path, default=None, help="Optional local model quota weight JSON used for estimated quota burn.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    payload = build_scorecard(
        args.paths,
        matrix_version=args.matrix_version,
        delegation_policy=args.delegation_policy,
        quota_weights=load_quota_weights(args.quota_weights) if args.quota_weights else None,
    )
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0


def load_quota_weights(path: Path) -> JsonObject:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SystemExit(f"cannot read quota weights {path}: {error}") from error
    if not isinstance(payload, dict):
        raise SystemExit(f"quota weights {path} must be a JSON object")
    return payload


if __name__ == "__main__":
    raise SystemExit(main())
