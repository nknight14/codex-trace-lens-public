"""Validate Codex Trace Lens JSON contracts."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from codex_trace_lens.contracts import (
    COMPARISON_SCHEMA,
    COORDINATION_MODES,
    DELEGATION_POLICIES,
    DELEGATION_SCORECARD_SCHEMA,
    METRICS_BUNDLE_SCHEMA,
    PERFORMANCE_SCHEMA,
    PLANNER_ARTIFACT_SCHEMA,
    TRENDS_SCHEMA,
    WORK_PACKAGE_SOURCES,
)

JsonObject = dict[str, Any]
COORDINATION_MODE_SET = set(COORDINATION_MODES)
DELEGATION_POLICY_SET = set(DELEGATION_POLICIES)
WORK_PACKAGE_SOURCE_SET = set(WORK_PACKAGE_SOURCES)
METRICS_BUNDLE_USAGE_STATES = {"reported", "partial", "pending", "missing", "unknown"}
METRICS_BUNDLE_RUN_LIFECYCLE_STATES = {"waiting", "running", "stale", "completed", "failed", "unknown"}
METRICS_BUNDLE_FLAG_CODES = {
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
OPTIONAL_COMPARISON_LIFECYCLE_KEYS = {
    "completed_closed_agent_count",
    "completed_open_agent_count",
    "orphaned_agent_count",
    "closed_unwaited_agent_count",
    "close_lagged_agent_count",
    "subagent_close_lag_count",
    "subagent_close_lag_total_ms",
}
OPTIONAL_COMPARISON_PARALLEL_WRITE_KEYS = {
    "work_package_plan_count",
    "write_lease_count",
    "parallel_write_package_count",
    "write_conflict_count",
    "main_unplanned_edit_count",
    "review_after_parallel_write_count",
}
OPTIONAL_COMPARISON_DELEGATION_PROTOCOL_COUNTER_KEYS = {
    "scout_draft_count",
    "scout_draft_accepted_count",
}
OPTIONAL_COMPARISON_DELEGATION_PROTOCOL_TEXT_KEYS = {
    "delegation_policy",
    "delegation_reason",
    "not_delegated_reason",
    "work_package_source",
}
OPTIONAL_COMPARISON_TOKEN_SPLIT_KEYS = {
    "main_thread_tokens",
    "subagent_tokens",
    "reviewer_tokens",
    "executor_tokens",
    "expensive_model_tokens",
}


class ContractError(ValueError):
    """Raised when a JSON artifact does not satisfy its declared contract."""


def load_payload(path: Path) -> JsonObject:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ContractError(f"cannot read {path}: {error}") from error
    except json.JSONDecodeError as error:
        raise ContractError(f"{path}: invalid JSON: {error}") from error
    if not isinstance(data, dict):
        raise ContractError(f"{path}: top-level JSON value must be an object")
    return data


def validate_payload(payload: JsonObject) -> None:
    schema = payload.get("schema_version")
    if schema == PERFORMANCE_SCHEMA:
        validate_performance(payload)
    elif schema == COMPARISON_SCHEMA:
        validate_comparison(payload)
    elif schema == TRENDS_SCHEMA:
        validate_trends(payload)
    elif schema == PLANNER_ARTIFACT_SCHEMA:
        validate_planner_artifact(payload)
    elif schema == DELEGATION_SCORECARD_SCHEMA:
        validate_delegation_scorecard(payload)
    elif schema == METRICS_BUNDLE_SCHEMA:
        validate_metrics_bundle(payload)
    else:
        raise ContractError(f"unsupported schema_version: {schema!r}")


def validate_metrics_bundle(payload: JsonObject) -> None:
    require_string(payload, "generated_at")
    require_string(payload, "tool_version")
    privacy_level = require_string(payload, "privacy_level")
    if privacy_level != "aggregate":
        raise ContractError("privacy_level must be aggregate")
    source = require_object(payload, "source")
    environment = require_object(payload, "environment")
    sample = require_object(payload, "sample")
    metrics = require_object(payload, "metrics")
    recommendations = require_array(payload, "recommendations")

    require_string(source, "kind")
    require_integer(source, "input_count", "source", minimum=0)
    if source.get("contains_raw_trace") is not False:
        raise ContractError("source.contains_raw_trace must be false")
    if source.get("contains_row_level_data") is not False:
        raise ContractError("source.contains_row_level_data must be false")

    require_string(environment, "os", "environment")
    require_string(environment, "python", "environment")
    require_string(environment, "install_kind", "environment")
    require_integer(sample, "run_count", "sample", minimum=0)
    require_integer(sample, "delegated_run_count", "sample", minimum=0)
    if sample["delegated_run_count"] > sample["run_count"]:
        raise ContractError("sample.delegated_run_count must be <= sample.run_count")

    for key in (
        "run_count",
        "delegated_run_count",
        "event_count_total",
        "turn_count_total",
        "subagent_count_total",
        "command_count_total",
        "completed_command_count_total",
        "total_tokens_total",
        "spawn_overhead_sample_count",
        "lifecycle_hygiene_issue_count",
        "completed_open_agent_count",
        "orphaned_agent_count",
        "closed_unwaited_agent_count",
        "close_lagged_agent_count",
    ):
        require_integer(metrics, key, "metrics", minimum=0)
    delegation_fit_metric_keys = (
        "delegation_fit_overdelegation_candidate_count",
        "delegation_fit_underdelegation_candidate_count",
        "main_thread_delegation_opportunity_count",
        "review_gate_missing_candidate_count",
        "small_task_delegated_count",
        "heavy_main_only_run_count",
    )
    has_delegation_fit_metrics = any(key in metrics for key in delegation_fit_metric_keys) or "scout_missing_candidate_count" in metrics
    for key in delegation_fit_metric_keys:
        if has_delegation_fit_metrics:
            require_integer(metrics, key, "metrics", minimum=0)
    if "scout_missing_candidate_count" in metrics and metrics.get("scout_missing_candidate_count") is not None:
        require_integer(metrics, "scout_missing_candidate_count", "metrics", minimum=0)
    parallel_write_metric_keys = (
        "work_package_plan_count",
        "write_lease_count",
        "parallel_write_package_count",
        "write_conflict_count",
        "main_unplanned_edit_count",
        "review_after_parallel_write_count",
    )
    for key in parallel_write_metric_keys:
        if key in metrics and metrics.get(key) is not None:
            require_integer(metrics, key, "metrics", minimum=0)
    require_optional_number(metrics, "review_after_parallel_write_rate", "metrics", minimum=0)
    if isinstance(metrics.get("review_after_parallel_write_rate"), (int, float)) and metrics["review_after_parallel_write_rate"] > 1:
        raise ContractError("metrics.review_after_parallel_write_rate must be <= 1")
    validate_parallel_write_counts(metrics, "metrics")
    if metrics["run_count"] != sample["run_count"]:
        raise ContractError("metrics.run_count must match sample.run_count")
    if metrics["delegated_run_count"] != sample["delegated_run_count"]:
        raise ContractError("metrics.delegated_run_count must match sample.delegated_run_count")
    if has_delegation_fit_metrics:
        opportunity_count = int(metrics["main_thread_delegation_opportunity_count"])
        underdelegation_count = int(metrics["delegation_fit_underdelegation_candidate_count"])
        overdelegation_count = int(metrics["delegation_fit_overdelegation_candidate_count"])
        review_candidates = int(metrics["review_gate_missing_candidate_count"])
        heavy_main_only = int(metrics["heavy_main_only_run_count"])
        small_task_delegated = int(metrics["small_task_delegated_count"])
        scout_candidates = metrics.get("scout_missing_candidate_count")
        if opportunity_count > metrics["run_count"]:
            raise ContractError("metrics.main_thread_delegation_opportunity_count must be <= metrics.run_count")
        if underdelegation_count != opportunity_count:
            raise ContractError("metrics.delegation_fit_underdelegation_candidate_count must equal main_thread_delegation_opportunity_count")
        if overdelegation_count > sample["delegated_run_count"]:
            raise ContractError("metrics.delegation_fit_overdelegation_candidate_count must be <= sample.delegated_run_count")
        if small_task_delegated != overdelegation_count:
            raise ContractError("metrics.small_task_delegated_count must equal delegation_fit_overdelegation_candidate_count")
        if heavy_main_only > metrics["run_count"]:
            raise ContractError("metrics.heavy_main_only_run_count must be <= metrics.run_count")
        if review_candidates > opportunity_count:
            raise ContractError("metrics.review_gate_missing_candidate_count must be <= main_thread_delegation_opportunity_count")
        if review_candidates > heavy_main_only:
            raise ContractError("metrics.review_gate_missing_candidate_count must be <= heavy_main_only_run_count")
        if isinstance(scout_candidates, int) and review_candidates + scout_candidates != underdelegation_count:
            raise ContractError("metrics.delegation_fit_underdelegation_candidate_count must equal review plus scout candidates")
    for key in (
        "delegation_rate",
        "total_tokens_p50",
        "total_tokens_p90",
        "tokens_per_completed_command",
        "parallel_efficiency_p50",
        "parallel_efficiency_p90",
        "main_wait_blocked_ms_p50",
        "main_wait_blocked_ms_p90",
        "estimated_spawn_overhead_tokens",
        "reviewer_fix_required_rate",
        "delegated_verification_pass_rate",
        "delegated_verification_unknown_rate",
    ):
        value = require_optional_number(metrics, key, "metrics", minimum=0)
        if key.endswith("_rate") and value is not None and value > 1:
            raise ContractError(f"metrics.{key} must be <= 1")
    require_enum_count_map(metrics.get("coordination_mode_counts", {}), "metrics.coordination_mode_counts", COORDINATION_MODE_SET)
    require_enum_count_map(metrics.get("usage_state_counts", {}), "metrics.usage_state_counts", METRICS_BUNDLE_USAGE_STATES)
    require_enum_count_map(metrics.get("lifecycle_state_counts", {}), "metrics.lifecycle_state_counts", METRICS_BUNDLE_RUN_LIFECYCLE_STATES)
    require_enum_count_map(metrics.get("flag_counts", {}), "metrics.flag_counts", METRICS_BUNDLE_FLAG_CODES)
    if "delegation_policy_counts" in metrics:
        require_enum_count_map(metrics.get("delegation_policy_counts", {}), "metrics.delegation_policy_counts", DELEGATION_POLICY_SET)
    if "work_package_source_counts" in metrics:
        require_enum_count_map(metrics.get("work_package_source_counts", {}), "metrics.work_package_source_counts", WORK_PACKAGE_SOURCE_SET)
    draft_count = metrics.get("delegation_protocol_scout_draft_count")
    accepted_count = metrics.get("delegation_protocol_scout_draft_accepted_count")
    if draft_count is not None:
        require_integer(metrics, "delegation_protocol_scout_draft_count", "metrics", minimum=0)
    if accepted_count is not None:
        require_integer(metrics, "delegation_protocol_scout_draft_accepted_count", "metrics", minimum=0)
    if draft_count is not None and accepted_count is not None and int(accepted_count) > int(draft_count):
        raise ContractError("metrics.delegation_protocol_scout_draft_accepted_count must be <= delegation_protocol_scout_draft_count")

    for index, item in enumerate(recommendations):
        if not isinstance(item, dict):
            raise ContractError(f"recommendations[{index}] must be an object")
        require_string(item, "code", f"recommendations[{index}]")
        severity = require_string(item, "severity", f"recommendations[{index}]")
        if severity not in {"info", "warning"}:
            raise ContractError(f"recommendations[{index}].severity must be info or warning")
        require_string(item, "summary", f"recommendations[{index}]")


def validate_delegation_scorecard(payload: JsonObject) -> None:
    require_string(payload, "generated_at")
    matrix_version = require_string(payload, "matrix_version")
    source = require_object(payload, "source")
    groups = require_object(payload, "groups")
    run_count = require_integer(payload, "run_count", minimum=0)

    require_string(source, "kind")
    require_integer(source, "input_count", minimum=0)

    economics = require_object(groups, "delegation_economics", "groups")
    delegated = require_integer(economics, "delegated_run_count", "groups.delegation_economics", minimum=0)
    if delegated > run_count:
        raise ContractError("groups.delegation_economics.delegated_run_count must be <= run_count")
    require_integer(economics, "small_task_delegated_run_count", "groups.delegation_economics", minimum=0)
    require_integer(economics, "spawn_overhead_sample_count", "groups.delegation_economics", minimum=0)
    rate = require_optional_number(economics, "delegation_rate", "groups.delegation_economics", minimum=0)
    if rate is not None and rate > 1:
        raise ContractError("groups.delegation_economics.delegation_rate must be <= 1")
    require_optional_number(economics, "estimated_spawn_overhead_tokens", "groups.delegation_economics", minimum=0)

    parallel = require_object(groups, "parallel_effectiveness", "groups")
    require_integer(parallel, "rows_with_parallel_efficiency", "groups.parallel_effectiveness", minimum=0)
    require_optional_number(parallel, "average_parallel_efficiency", "groups.parallel_effectiveness", minimum=0)
    require_optional_number(parallel, "total_main_wait_blocked_ms", "groups.parallel_effectiveness", minimum=0)
    require_optional_number(parallel, "average_main_wait_blocked_ms", "groups.parallel_effectiveness", minimum=0)
    require_integer(parallel, "high_blocked_run_count", "groups.parallel_effectiveness", minimum=0)
    main_share = require_optional_number(parallel, "main_thread_token_share", "groups.parallel_effectiveness", minimum=0)
    if main_share is not None and main_share > 1:
        raise ContractError("groups.parallel_effectiveness.main_thread_token_share must be <= 1")
    if "main_thread_token_share_missing_reason" in parallel:
        require_text(parallel, "main_thread_token_share_missing_reason", "groups.parallel_effectiveness")

    quality = require_object(groups, "quality_gates", "groups")
    for key in ("reviewer_fix_required_rate", "delegated_verification_pass_rate"):
        value = require_optional_number(quality, key, "groups.quality_gates", minimum=0)
        if value is not None and value > 1:
            raise ContractError(f"groups.quality_gates.{key} must be <= 1")
    require_optional_number(quality, "repair_round_count", "groups.quality_gates", minimum=0)
    require_text(quality, "missing_reason", "groups.quality_gates")
    validate_quality_counts(quality, "groups.quality_gates")
    if "reviewer_known_outcome_count" in quality:
        known = require_integer(quality, "reviewer_known_outcome_count", "groups.quality_gates", minimum=0)
        bucket_total = sum(
            int(quality.get(key) or 0)
            for key in ["reviewer_accept_count", "reviewer_fix_required_count", "reviewer_reject_count"]
        )
        if known != bucket_total:
            raise ContractError("groups.quality_gates.reviewer_known_outcome_count must equal known reviewer buckets")
    if "delegated_verification_known_count" in quality:
        known = require_integer(quality, "delegated_verification_known_count", "groups.quality_gates", minimum=0)
        bucket_total = sum(
            int(quality.get(key) or 0)
            for key in ["delegated_verification_pass_count", "delegated_verification_fail_count"]
        )
        if known != bucket_total:
            raise ContractError("groups.quality_gates.delegated_verification_known_count must equal known verification buckets")
    premature_close = require_integer(quality, "premature_close_count", "groups.quality_gates", minimum=0)

    if "lifecycle_hygiene" in groups:
        lifecycle = require_object(groups, "lifecycle_hygiene", "groups")
        validate_lifecycle_hygiene(lifecycle)
        if premature_close != int(lifecycle.get("closed_unwaited_agent_count") or 0):
            raise ContractError("groups.quality_gates.premature_close_count must equal lifecycle closed_unwaited_agent_count")

    if "delegation_fit" in groups:
        fit = require_object(groups, "delegation_fit", "groups")
        overdelegation = require_integer(fit, "overdelegation_candidate_count", "groups.delegation_fit", minimum=0)
        small_task = require_integer(fit, "small_task_delegated_count", "groups.delegation_fit", minimum=0)
        underdelegation = require_integer(fit, "underdelegation_candidate_count", "groups.delegation_fit", minimum=0)
        review_candidates = require_integer(fit, "review_gate_missing_candidate_count", "groups.delegation_fit", minimum=0)
        heavy_main_only = require_integer(fit, "heavy_main_only_run_count", "groups.delegation_fit", minimum=0)
        lifecycle_issues = require_integer(fit, "lifecycle_issue_count", "groups.delegation_fit", minimum=0)
        fit_premature_close = require_integer(fit, "premature_close_count", "groups.delegation_fit", minimum=0)
        if overdelegation > delegated or small_task != overdelegation:
            raise ContractError("groups.delegation_fit small-task counts must be bounded by delegated_run_count")
        if underdelegation > run_count or review_candidates > underdelegation or heavy_main_only > run_count:
            raise ContractError("groups.delegation_fit opportunity counts must be bounded by run_count")
        if review_candidates > heavy_main_only:
            raise ContractError("groups.delegation_fit.review_gate_missing_candidate_count must be <= heavy_main_only_run_count")
        scout_candidates = fit.get("scout_missing_candidate_count")
        if scout_candidates is not None:
            require_integer(fit, "scout_missing_candidate_count", "groups.delegation_fit", minimum=0)
            if review_candidates + int(scout_candidates) != underdelegation:
                raise ContractError("groups.delegation_fit.underdelegation_candidate_count must equal review plus scout candidates")
        if "reasonable_delegation_count" in fit and fit.get("reasonable_delegation_count") is not None:
            require_integer(fit, "reasonable_delegation_count", "groups.delegation_fit", minimum=0)
        if "recipe_chain_candidate_count" in fit and fit.get("recipe_chain_candidate_count") is not None:
            require_integer(fit, "recipe_chain_candidate_count", "groups.delegation_fit", minimum=0)
        if lifecycle_issues < fit_premature_close:
            raise ContractError("groups.delegation_fit.lifecycle_issue_count must include premature_close_count")
        if fit_premature_close != premature_close:
            raise ContractError("groups.delegation_fit.premature_close_count must match quality_gates.premature_close_count")
        require_text(fit, "missing_reason", "groups.delegation_fit")

    if "quota_economics" in groups:
        quota = require_object(groups, "quota_economics", "groups")
        validate_quota_economics_group(quota)

    if "parallel_write" in groups:
        validate_parallel_write_group(require_object(groups, "parallel_write", "groups"))

    if "delegation_protocol" in groups:
        validate_delegation_protocol_group(require_object(groups, "delegation_protocol", "groups"))

    calibration = require_object(groups, "calibration_and_drift", "groups")
    if require_string(calibration, "matrix_version", "groups.calibration_and_drift") != matrix_version:
        raise ContractError("groups.calibration_and_drift.matrix_version must match matrix_version")
    require_optional_number(calibration, "matrix_deviation_count", "groups.calibration_and_drift", minimum=0)
    require_optional_number(calibration, "planner_drift_count", "groups.calibration_and_drift", minimum=0)
    require_text(calibration, "missing_reason", "groups.calibration_and_drift")


def validate_parallel_write_group(group: JsonObject) -> None:
    prefix = "groups.parallel_write"
    for key in OPTIONAL_COMPARISON_PARALLEL_WRITE_KEYS:
        if group.get(key) is not None:
            require_integer(group, key, prefix, minimum=0)
    rate = require_optional_number(group, "review_after_parallel_write_rate", prefix, minimum=0)
    if rate is not None and rate > 1:
        raise ContractError(f"{prefix}.review_after_parallel_write_rate must be <= 1")
    require_text(group, "missing_reason", prefix)
    validate_parallel_write_counts(group, prefix)


def validate_delegation_protocol_group(group: JsonObject) -> None:
    prefix = "groups.delegation_protocol"
    active_policy = group.get("active_policy")
    if active_policy is not None:
        if require_text(group, "active_policy", prefix) not in DELEGATION_POLICY_SET:
            raise ContractError(f"{prefix}.active_policy is not a known delegation policy")
    policy_counts = group.get("delegation_policy_counts")
    if policy_counts is not None:
        require_enum_count_map(policy_counts, f"{prefix}.delegation_policy_counts", DELEGATION_POLICY_SET)
    source_counts = group.get("work_package_source_counts")
    if source_counts is not None:
        require_enum_count_map(source_counts, f"{prefix}.work_package_source_counts", WORK_PACKAGE_SOURCE_SET)
    draft_count = group.get("scout_draft_count")
    accepted_count = group.get("scout_draft_accepted_count")
    if draft_count is not None:
        require_integer(group, "scout_draft_count", prefix, minimum=0)
    if accepted_count is not None:
        require_integer(group, "scout_draft_accepted_count", prefix, minimum=0)
    if draft_count is not None and accepted_count is not None and int(accepted_count) > int(draft_count):
        raise ContractError(f"{prefix}.scout_draft_accepted_count must be <= scout_draft_count")
    require_text(group, "missing_reason", prefix)


def validate_quota_economics_group(group: JsonObject) -> None:
    prefix = "groups.quota_economics"
    mode = require_text(group, "mode", prefix)
    if mode != "subscription_quota":
        raise ContractError(f"{prefix}.mode must be subscription_quota")
    cash_claim = require_text(group, "cash_claim", prefix)
    if cash_claim != "not_estimated":
        raise ContractError(f"{prefix}.cash_claim must be not_estimated")
    require_text(group, "cash_claim_reason", prefix)
    token_mix = require_object(group, "token_mix", prefix)
    require_integer(token_mix, "total_tokens", f"{prefix}.token_mix", minimum=0)
    require_integer(token_mix, "rows_with_role_token_split", f"{prefix}.token_mix", minimum=0)
    require_integer(token_mix, "rows_with_reviewer_executor_token_split", f"{prefix}.token_mix", minimum=0)
    require_integer(token_mix, "rows_with_model_token_totals", f"{prefix}.token_mix", minimum=0)
    for key in OPTIONAL_COMPARISON_TOKEN_SPLIT_KEYS:
        if token_mix.get(key) is not None:
            require_optional_number(token_mix, key, f"{prefix}.token_mix", minimum=0)
    for key in ("main_thread_token_share", "expensive_model_token_share"):
        value = require_optional_number(token_mix, key, f"{prefix}.token_mix", minimum=0)
        if value is not None and value > 1:
            raise ContractError(f"{prefix}.token_mix.{key} must be <= 1")
    require_optional_number(token_mix, "reviewer_token_ratio", f"{prefix}.token_mix", minimum=0)
    require_text(token_mix, "missing_reason", f"{prefix}.token_mix")

    estimate = require_object(group, "quota_estimate", prefix)
    weight_version = estimate.get("weight_version")
    if weight_version is not None:
        require_text(estimate, "weight_version", f"{prefix}.quota_estimate")
    require_optional_number(estimate, "estimated_quota_burn", f"{prefix}.quota_estimate", minimum=0)
    weighted = estimate.get("weighted_tokens_by_model")
    if weighted is not None:
        require_number_map(weighted, f"{prefix}.quota_estimate.weighted_tokens_by_model")
    require_integer(estimate, "model_token_total_count", f"{prefix}.quota_estimate", minimum=0)
    require_integer(estimate, "model_weight_count", f"{prefix}.quota_estimate", minimum=0)
    require_text(estimate, "missing_reason", f"{prefix}.quota_estimate")

    risks = require_object(group, "cost_risks", prefix)
    for key in ("reviewer_cost_center_candidate", "main_rework_cost_candidate"):
        value = risks.get(key)
        if value is not None and not isinstance(value, bool):
            raise ContractError(f"{prefix}.cost_risks.{key} must be boolean or null")
    require_text(risks, "missing_reason", f"{prefix}.cost_risks")


def validate_parallel_write_counts(payload: JsonObject, prefix: str) -> None:
    work_packages = payload.get("work_package_plan_count")
    write_leases = payload.get("write_lease_count")
    parallel_packages = payload.get("parallel_write_package_count")
    reviewed = payload.get("review_after_parallel_write_count")
    write_conflicts = payload.get("write_conflict_count")
    unplanned_edits = payload.get("main_unplanned_edit_count")
    for key, value in (
        ("review_after_parallel_write_count", reviewed),
        ("write_conflict_count", write_conflicts),
        ("main_unplanned_edit_count", unplanned_edits),
    ):
        if isinstance(value, int) and value > 0 and not (isinstance(parallel_packages, int) and parallel_packages > 0):
            raise ContractError(f"{prefix}.parallel_write_package_count is required when {key} is positive")
    if isinstance(parallel_packages, int):
        if isinstance(work_packages, int) and parallel_packages > work_packages:
            raise ContractError(f"{prefix}.parallel_write_package_count must be <= work_package_plan_count")
        if isinstance(write_leases, int) and parallel_packages > write_leases:
            raise ContractError(f"{prefix}.parallel_write_package_count must be <= write_lease_count")
        if isinstance(reviewed, int) and reviewed > parallel_packages:
            raise ContractError(f"{prefix}.review_after_parallel_write_count must be <= parallel_write_package_count")


def validate_lifecycle_hygiene(lifecycle: JsonObject) -> None:
    completed_open = require_integer(lifecycle, "completed_open_agent_count", "groups.lifecycle_hygiene", minimum=0)
    orphaned = require_integer(lifecycle, "orphaned_agent_count", "groups.lifecycle_hygiene", minimum=0)
    closed_unwaited = require_integer(lifecycle, "closed_unwaited_agent_count", "groups.lifecycle_hygiene", minimum=0)
    close_lagged = require_integer(lifecycle, "close_lagged_agent_count", "groups.lifecycle_hygiene", minimum=0)
    require_integer(lifecycle, "completed_closed_agent_count", "groups.lifecycle_hygiene", minimum=0)
    require_integer(lifecycle, "close_lag_threshold_ms", "groups.lifecycle_hygiene", minimum=0)
    require_integer(lifecycle, "subagent_close_lag_count", "groups.lifecycle_hygiene", minimum=0)
    require_integer(lifecycle, "subagent_close_lag_total_ms", "groups.lifecycle_hygiene", minimum=0)
    require_optional_number(lifecycle, "average_close_lag_ms", "groups.lifecycle_hygiene", minimum=0)
    issue_count = require_integer(lifecycle, "hygiene_issue_count", "groups.lifecycle_hygiene", minimum=0)
    if issue_count != completed_open + orphaned + closed_unwaited + close_lagged:
        raise ContractError(
            "groups.lifecycle_hygiene.hygiene_issue_count must equal completed_open + orphaned + closed_unwaited + close_lagged"
        )
    require_text(lifecycle, "missing_reason", "groups.lifecycle_hygiene")


def validate_planner_artifact(payload: JsonObject) -> None:
    require_string(payload, "generated_at")
    require_string(payload, "matrix_version")
    source = require_object(payload, "source")
    declared = require_object(payload, "declared")

    require_text(source, "project")
    require_text(source, "thread_id")
    require_text(source, "turn_id")
    origin = require_string(source, "origin")
    if origin not in {"main", "planner"}:
        raise ContractError("source.origin must be main or planner")

    layer = require_string(declared, "source_layer")
    if layer != "declared":
        raise ContractError("declared.source_layer must be declared")
    require_string(declared, "summary")
    require_text(declared, "planner_role")
    if "scheduler_profile" in declared:
        profile = require_string(declared, "scheduler_profile")
        if profile not in {"serial", "packed", "balanced", "burst"}:
            raise ContractError("declared.scheduler_profile must be serial, packed, balanced, or burst")
    work_packages = require_array(declared, "work_packages")
    waves = require_array(declared, "waves")
    if not work_packages:
        raise ContractError("declared.work_packages must not be empty")

    package_ids: set[str] = set()
    for index, package in enumerate(work_packages):
        if not isinstance(package, dict):
            raise ContractError(f"declared.work_packages[{index}] must be an object")
        package_id = validate_planner_work_package(package, index)
        if package_id in package_ids:
            raise ContractError(f"declared.work_packages[{index}].id must be unique")
        package_ids.add(package_id)

    for index, package in enumerate(work_packages):
        package_id = str(package.get("id") or "")
        depends_on = require_string_array(package, "depends_on", f"declared.work_packages[{index}]")
        for dependency in depends_on:
            if dependency == package_id:
                raise ContractError(f"declared.work_packages[{index}].depends_on cannot include itself")
            if dependency not in package_ids:
                raise ContractError(f"declared.work_packages[{index}].depends_on references unknown package {dependency!r}")

    write_leases = declared.get("write_leases")
    if write_leases is not None:
        if not isinstance(write_leases, list):
            raise ContractError("declared.write_leases must be an array")
        lease_package_ids: set[str] = set()
        for index, lease in enumerate(write_leases):
            if not isinstance(lease, dict):
                raise ContractError(f"declared.write_leases[{index}] must be an object")
            package_id = validate_write_lease(lease, index)
            if package_id not in package_ids:
                raise ContractError(f"declared.write_leases[{index}].package_id references unknown package {package_id!r}")
            if package_id in lease_package_ids:
                raise ContractError(f"declared.write_leases[{index}].package_id must be unique")
            lease_package_ids.add(package_id)

    if isinstance(declared.get("parallel_write"), dict):
        parallel_write = declared["parallel_write"]
        for key in OPTIONAL_COMPARISON_PARALLEL_WRITE_KEYS:
            if parallel_write.get(key) is not None:
                require_integer(parallel_write, key, "declared.parallel_write", minimum=0)
        validate_parallel_write_counts(parallel_write, "declared.parallel_write")

    wave_ids: set[str] = set()
    for index, wave in enumerate(waves):
        if not isinstance(wave, dict):
            raise ContractError(f"declared.waves[{index}] must be an object")
        wave_id = require_string(wave, "id", f"declared.waves[{index}]")
        if wave_id in wave_ids:
            raise ContractError(f"declared.waves[{index}].id must be unique")
        wave_ids.add(wave_id)
        profile = require_string(wave, "profile", f"declared.waves[{index}]")
        if profile not in {"serial", "packed", "balanced", "burst"}:
            raise ContractError(f"declared.waves[{index}].profile must be serial, packed, balanced, or burst")
        package_refs = require_string_array(wave, "work_packages", f"declared.waves[{index}]", min_items=1)
        for package_ref in package_refs:
            if package_ref not in package_ids:
                raise ContractError(f"declared.waves[{index}].work_packages references unknown package {package_ref!r}")


def validate_planner_work_package(package: JsonObject, index: int) -> str:
    prefix = f"declared.work_packages[{index}]"
    package_id = require_string(package, "id", prefix)
    require_string(package, "title", prefix)
    kind = require_string(package, "kind", prefix)
    if kind not in {"scout", "execute", "review", "validate", "write", "plan", "other"}:
        raise ContractError(f"{prefix}.kind must be scout, execute, review, validate, write, plan, or other")
    require_text(package, "owner_hint", prefix)
    risk = require_string(package, "risk", prefix)
    if risk not in {"low", "medium", "high"}:
        raise ContractError(f"{prefix}.risk must be low, medium, or high")
    require_string_array(package, "depends_on", prefix)
    if "allowed_paths" in package:
        require_string_array(package, "allowed_paths", prefix)
    if "forbidden_paths" in package:
        require_string_array(package, "forbidden_paths", prefix)
    require_string_array(package, "dod", prefix, min_items=1)
    require_string_array(package, "verification", prefix)
    require_string_array(package, "stop_conditions", prefix)
    return package_id


def validate_write_lease(lease: JsonObject, index: int) -> str:
    prefix = f"declared.write_leases[{index}]"
    package_id = require_string(lease, "package_id", prefix)
    require_text(lease, "owner", prefix)
    require_string_array(lease, "paths", prefix, min_items=1)
    if "forbidden_paths" in lease:
        require_string_array(lease, "forbidden_paths", prefix)
    return package_id


def validate_performance(payload: JsonObject) -> None:
    require_string(payload, "generated_at")
    require_string(payload, "source")
    run = require_object(payload, "run")
    metrics = require_object(payload, "metrics")
    usage = require_object(payload, "usage")
    telemetry = require_object(payload, "usage_telemetry")
    actors = require_array(payload, "actors")
    subagents = require_array(payload, "subagents")
    commands = require_array(payload, "commands")
    idle_gaps = require_array(payload, "idle_gaps")

    require_string(run, "id")
    require_string(run, "source")
    require_integer(run, "event_count", minimum=0)
    require_integer(run, "turn_count", minimum=0)
    require_optional_number(run, "duration_ms", minimum=0)
    require_string(run, "usage_state")
    require_string(run, "lifecycle_state")

    require_optional_number(metrics, "duration_ms", minimum=0)
    require_integer(metrics, "actor_count", minimum=0)
    require_integer(metrics, "subagent_count", minimum=0)
    require_integer(metrics, "command_count", minimum=0)
    if "completed_command_count" in metrics:
        require_integer(metrics, "completed_command_count", minimum=0)
    require_integer(metrics, "idle_gap_count", minimum=0)
    require_integer(metrics, "total_tokens", minimum=0)
    require_integer(metrics, "input_tokens", minimum=0)
    require_integer(metrics, "output_tokens", minimum=0)
    require_integer(metrics, "cached_input_tokens", minimum=0)
    require_optional_number(metrics, "cache_ratio", minimum=0)
    require_optional_number(metrics, "tokens_per_command", minimum=0)
    if "max_concurrent_agents" in metrics:
        require_integer(metrics, "max_concurrent_agents", minimum=0)
    require_optional_number(metrics, "parallel_efficiency", minimum=0)
    require_optional_number(metrics, "main_wait_blocked_ms", minimum=0)
    validate_quality_counts(metrics, "metrics")
    require_integer(usage, "input_tokens", minimum=0)
    require_integer(usage, "output_tokens", minimum=0)
    require_integer(usage, "cached_input_tokens", minimum=0)
    require_string(telemetry, "state")
    require_string(telemetry, "aggregation")

    if metrics["total_tokens"] != metrics["input_tokens"] + metrics["output_tokens"]:
        raise ContractError("metrics.total_tokens must equal input_tokens + output_tokens")
    if metrics["subagent_count"] != len(subagents):
        raise ContractError("metrics.subagent_count must match subagents length")
    if metrics["command_count"] != len(commands):
        raise ContractError("metrics.command_count must match commands length")
    if int(metrics.get("completed_command_count") or 0) > metrics["command_count"]:
        raise ContractError("metrics.completed_command_count must be <= command_count")
    if metrics["idle_gap_count"] != len(idle_gaps):
        raise ContractError("metrics.idle_gap_count must match idle_gaps length")
    if metrics["actor_count"] != len(actors):
        raise ContractError("metrics.actor_count must match actors length")
    if int(payload.get("events") or 0) != run["event_count"]:
        raise ContractError("legacy events field must match run.event_count")
    if int(payload.get("turns") or 0) != run["turn_count"]:
        raise ContractError("legacy turns field must match run.turn_count")
    if usage["input_tokens"] + usage["output_tokens"] != metrics["total_tokens"]:
        raise ContractError("usage tokens must match metrics.total_tokens")
    if telemetry.get("state") != run["usage_state"]:
        raise ContractError("usage_telemetry.state must match run.usage_state")
    if payload.get("lifecycle_state") != run["lifecycle_state"]:
        raise ContractError("legacy lifecycle_state field must match run.lifecycle_state")
    for index, subagent in enumerate(subagents):
        validate_performance_subagent(subagent, index)


def validate_comparison(payload: JsonObject) -> None:
    require_string(payload, "generated_at")
    rows = require_array(payload, "rows")
    totals = require_object(payload, "totals")
    leaders = require_object(payload, "leaders")
    run_count = require_integer(payload, "run_count", minimum=0)
    if run_count != len(rows):
        raise ContractError("run_count must match rows length")

    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ContractError(f"rows[{index}] must be an object")
        validate_comparison_row(row, index)

    expected_totals = comparison_totals(rows)
    for key, expected in expected_totals.items():
        optional_total_keys = OPTIONAL_COMPARISON_LIFECYCLE_KEYS | OPTIONAL_COMPARISON_PARALLEL_WRITE_KEYS
        if key in optional_total_keys and key not in totals:
            if not any(isinstance(row, dict) and key in row for row in rows):
                continue
        actual = totals.get(key)
        if actual != expected:
            raise ContractError(f"totals.{key} must be {expected!r}, got {actual!r}")
    if "flagged_runs" in totals:
        flagged_runs = require_integer(totals, "flagged_runs", "totals", minimum=0)
        expected_flagged_runs = sum(1 for row in rows if isinstance(row, dict) and isinstance(row.get("flags"), list) and len(row["flags"]) > 0)
        if flagged_runs != expected_flagged_runs:
            raise ContractError(f"totals.flagged_runs must be {expected_flagged_runs!r}, got {flagged_runs!r}")
    if "flag_counts" in totals:
        flag_counts = require_count_map(totals["flag_counts"], "totals.flag_counts")
        expected_flag_counts = comparison_flag_counts(rows)
        if flag_counts != expected_flag_counts:
            raise ContractError(f"totals.flag_counts must be {expected_flag_counts!r}, got {flag_counts!r}")

    for leader_name, field in {
        "longest_duration": "duration_ms",
        "most_tokens": "total_tokens",
        "most_subagents": "subagent_count",
        "most_commands": "command_count",
    }.items():
        validate_leader(leaders.get(leader_name), rows, field, leader_name)


def validate_trends(payload: JsonObject) -> None:
    require_string(payload, "generated_at")
    snapshots = require_array(payload, "snapshots")
    summary = require_object(payload, "summary")
    snapshot_count = require_integer(payload, "snapshot_count", minimum=0)
    if snapshot_count != len(snapshots):
        raise ContractError("snapshot_count must match snapshots length")

    previous: JsonObject | None = None
    for index, snapshot in enumerate(snapshots):
        if not isinstance(snapshot, dict):
            raise ContractError(f"snapshots[{index}] must be an object")
        validate_trend_snapshot(snapshot, previous, index)
        previous = snapshot

    validate_trend_summary(summary, snapshots)


def validate_trend_snapshot(snapshot: JsonObject, previous: JsonObject | None, index: int) -> None:
    prefix = f"snapshots[{index}]"
    require_string(snapshot, "id", prefix)
    require_string(snapshot, "source", prefix)
    require_string(snapshot, "generated_at", prefix)
    for key in (
        "run_count",
        "duration_ms",
        "total_tokens",
        "input_tokens",
        "output_tokens",
        "cached_input_tokens",
        "subagent_count",
        "command_count",
        "completed_command_count",
        "reported_usage_runs",
        "pending_usage_runs",
        "missing_usage_runs",
    ):
        require_integer(snapshot, key, prefix, minimum=0)
    require_optional_number(snapshot, "tokens_per_command", prefix, minimum=0)
    require_optional_number(snapshot, "estimated_spawn_overhead_tokens", prefix, minimum=0)
    require_integer(snapshot, "spawn_overhead_sample_count", prefix, minimum=0)
    if "flagged_runs" in snapshot:
        require_integer(snapshot, "flagged_runs", prefix, minimum=0)
    if "flag_counts" in snapshot:
        require_count_map(snapshot["flag_counts"], f"{prefix}.flag_counts")
    for key in ("longest_duration_id", "most_tokens_id", "most_subagents_id", "most_commands_id"):
        require_text(snapshot, key, prefix)
    delta = require_object(snapshot, "delta", prefix)
    expected = {
        "run_count": 0 if previous is None else snapshot["run_count"] - previous["run_count"],
        "duration_ms": 0 if previous is None else snapshot["duration_ms"] - previous["duration_ms"],
        "total_tokens": 0 if previous is None else snapshot["total_tokens"] - previous["total_tokens"],
        "subagent_count": 0 if previous is None else snapshot["subagent_count"] - previous["subagent_count"],
        "command_count": 0 if previous is None else snapshot["command_count"] - previous["command_count"],
        "completed_command_count": 0 if previous is None else snapshot["completed_command_count"] - previous["completed_command_count"],
    }
    if "flagged_runs" in snapshot:
        expected["flagged_runs"] = 0 if previous is None else snapshot["flagged_runs"] - int(previous.get("flagged_runs") or 0)
    if "flag_counts" in snapshot or (isinstance(previous, dict) and "flag_counts" in previous):
        current_counts = require_count_map(snapshot.get("flag_counts", {}), f"{prefix}.flag_counts")
        previous_counts = require_count_map(previous.get("flag_counts", {}) if isinstance(previous, dict) else {}, f"{prefix}.previous.flag_counts")
        expected_flag_counts = count_map_delta(previous_counts, current_counts) if previous is not None else {}
        actual_flag_counts = require_count_map(delta.get("flag_counts", {}), f"{prefix}.delta.flag_counts", allow_negative=True)
        if actual_flag_counts != expected_flag_counts:
            raise ContractError(f"{prefix}.delta.flag_counts must be {expected_flag_counts!r}, got {actual_flag_counts!r}")
    for key, expected_value in expected.items():
        require_integer(delta, key, f"{prefix}.delta")
        if delta[key] != expected_value:
            raise ContractError(f"{prefix}.delta.{key} must be {expected_value!r}, got {delta[key]!r}")


def validate_trend_summary(summary: JsonObject, snapshots: list[Any]) -> None:
    if not snapshots:
        if summary.get("first_snapshot") is not None or summary.get("latest_snapshot") is not None:
            raise ContractError("empty trend summary snapshots must be null")
        first = latest = None
    else:
        first = snapshots[0]
        latest = snapshots[-1]
        if summary.get("first_snapshot") != first["id"]:
            raise ContractError("summary.first_snapshot must match first snapshot id")
        if summary.get("latest_snapshot") != latest["id"]:
            raise ContractError("summary.latest_snapshot must match latest snapshot id")
    expected = {
        "run_count_delta": 0 if not snapshots else latest["run_count"] - first["run_count"],
        "duration_ms_delta": 0 if not snapshots else latest["duration_ms"] - first["duration_ms"],
        "total_tokens_delta": 0 if not snapshots else latest["total_tokens"] - first["total_tokens"],
        "subagent_count_delta": 0 if not snapshots else latest["subagent_count"] - first["subagent_count"],
        "command_count_delta": 0 if not snapshots else latest["command_count"] - first["command_count"],
        "completed_command_count_delta": 0 if not snapshots else latest["completed_command_count"] - first["completed_command_count"],
    }
    require_optional_number(summary, "estimated_spawn_overhead_tokens", minimum=0)
    if "spawn_overhead_sample_count" in summary:
        require_integer(summary, "spawn_overhead_sample_count", minimum=0)
    if any(isinstance(snapshot, dict) and "flagged_runs" in snapshot for snapshot in snapshots):
        expected["flagged_runs_delta"] = 0 if not snapshots else int(latest.get("flagged_runs") or 0) - int(first.get("flagged_runs") or 0)
    if any(isinstance(snapshot, dict) and "flag_counts" in snapshot for snapshot in snapshots) or "flag_counts_delta" in summary:
        first_counts = require_count_map(first.get("flag_counts", {}) if isinstance(first, dict) else {}, "summary.first.flag_counts")
        latest_counts = require_count_map(latest.get("flag_counts", {}) if isinstance(latest, dict) else {}, "summary.latest.flag_counts")
        expected_flag_delta = count_map_delta(first_counts, latest_counts) if snapshots else {}
        actual_flag_delta = require_count_map(summary.get("flag_counts_delta", {}), "summary.flag_counts_delta", allow_negative=True)
        if actual_flag_delta != expected_flag_delta:
            raise ContractError(f"summary.flag_counts_delta must be {expected_flag_delta!r}, got {actual_flag_delta!r}")
    for key, expected_value in expected.items():
        require_integer(summary, key)
        if summary[key] != expected_value:
            raise ContractError(f"summary.{key} must be {expected_value!r}, got {summary[key]!r}")


def validate_comparison_row(row: JsonObject, index: int) -> None:
    prefix = f"rows[{index}]"
    require_string(row, "id", prefix)
    require_string(row, "label", prefix)
    require_string(row, "source", prefix)
    require_optional_number(row, "duration_ms", prefix, minimum=0)
    required_integer_keys = (
        "event_count",
        "turn_count",
        "actor_count",
        "subagent_count",
        "command_count",
        "completed_command_count",
        "idle_gap_count",
        "max_concurrent_agents",
        "total_tokens",
        "input_tokens",
        "output_tokens",
        "cached_input_tokens",
    )
    for key in required_integer_keys:
        require_integer(row, key, prefix, minimum=0)
    for key in OPTIONAL_COMPARISON_LIFECYCLE_KEYS:
        if key in row:
            require_integer(row, key, prefix, minimum=0)
    for key in OPTIONAL_COMPARISON_PARALLEL_WRITE_KEYS:
        if row.get(key) is not None:
            require_integer(row, key, prefix, minimum=0)
    validate_parallel_write_counts(row, prefix)
    for key in OPTIONAL_COMPARISON_DELEGATION_PROTOCOL_COUNTER_KEYS:
        if row.get(key) is not None:
            require_integer(row, key, prefix, minimum=0)
    for key in OPTIONAL_COMPARISON_TOKEN_SPLIT_KEYS:
        if row.get(key) is not None:
            require_optional_number(row, key, prefix, minimum=0)
    if isinstance(row.get("model_token_totals"), dict):
        require_number_map(row["model_token_totals"], f"{prefix}.model_token_totals")
    for key in OPTIONAL_COMPARISON_DELEGATION_PROTOCOL_TEXT_KEYS:
        if row.get(key) is not None:
            value = require_text(row, key, prefix)
            if key == "delegation_policy" and value not in DELEGATION_POLICY_SET:
                raise ContractError(f"{prefix}.delegation_policy is not a known delegation policy")
            if key == "work_package_source" and value not in WORK_PACKAGE_SOURCE_SET:
                raise ContractError(f"{prefix}.work_package_source is not a known work-package source")
    if row.get("scout_draft_count") is not None and row.get("scout_draft_accepted_count") is not None:
        if int(row["scout_draft_accepted_count"]) > int(row["scout_draft_count"]):
            raise ContractError(f"{prefix}.scout_draft_accepted_count must be <= scout_draft_count")
    require_optional_number(row, "cache_ratio", prefix, minimum=0)
    require_optional_number(row, "tokens_per_command", prefix, minimum=0)
    require_optional_number(row, "parallel_efficiency", prefix, minimum=0)
    require_optional_number(row, "main_wait_blocked_ms", prefix, minimum=0)
    require_optional_number(row, "file_touch_count", prefix, minimum=0)
    require_optional_number(row, "read_breadth_count", prefix, minimum=0)
    if "coordination_mode" in row:
        mode = require_string(row, "coordination_mode", prefix)
        if mode not in COORDINATION_MODE_SET:
            raise ContractError(f"{prefix}.coordination_mode is not a known coordination mode")
    validate_quality_counts(row, prefix)
    require_string(row, "usage_state", prefix)
    require_string(row, "lifecycle_state", prefix)
    if row["total_tokens"] != row["input_tokens"] + row["output_tokens"]:
        raise ContractError(f"{prefix}.total_tokens must equal input_tokens + output_tokens")
    validate_slow_path(row, prefix)
    validate_comparison_flags(row, prefix)


def validate_performance_subagent(subagent: Any, index: int) -> None:
    prefix = f"subagents[{index}]"
    if not isinstance(subagent, dict):
        raise ContractError(f"{prefix} must be an object")
    duration_ms = require_optional_number(subagent, "duration_ms", prefix, minimum=0)
    run_ms = require_optional_number(subagent, "run_ms", prefix, minimum=0)
    close_lag_ms = require_optional_number(subagent, "close_lag_ms", prefix, minimum=0)
    if "lifecycle_state" in subagent:
        lifecycle_state = require_string(subagent, "lifecycle_state", prefix)
        if lifecycle_state not in {"completed_closed", "completed_open", "orphaned", "closed_unwaited", "unknown"}:
            raise ContractError(f"{prefix}.lifecycle_state is not a known subagent lifecycle state")
    if duration_ms is not None and run_ms is not None and close_lag_ms is not None:
        if run_ms + close_lag_ms != duration_ms:
            raise ContractError(f"{prefix}.run_ms + close_lag_ms must equal duration_ms")


def validate_quality_counts(payload: JsonObject, prefix: str) -> None:
    reviewer_keys = [
        "reviewer_accept_count",
        "reviewer_fix_required_count",
        "reviewer_reject_count",
        "reviewer_unknown_count",
    ]
    verification_keys = [
        "delegated_verification_pass_count",
        "delegated_verification_fail_count",
        "delegated_verification_unknown_count",
    ]
    for key in ["reviewer_outcome_count", *reviewer_keys, "delegated_verification_count", *verification_keys]:
        if key in payload:
            require_integer(payload, key, prefix, minimum=0)
    if "reviewer_outcome_count" in payload:
        total = sum(int(payload.get(key) or 0) for key in reviewer_keys)
        if int(payload.get("reviewer_outcome_count") or 0) != total:
            raise ContractError(f"{prefix}.reviewer_outcome_count must equal reviewer outcome buckets")
    if "delegated_verification_count" in payload:
        total = sum(int(payload.get(key) or 0) for key in verification_keys)
        if int(payload.get("delegated_verification_count") or 0) != total:
            raise ContractError(f"{prefix}.delegated_verification_count must equal delegated verification buckets")


def validate_slow_path(row: JsonObject, prefix: str) -> None:
    if "slow_path" not in row or row["slow_path"] is None:
        return
    slow_path = row["slow_path"]
    if not isinstance(slow_path, dict):
        raise ContractError(f"{prefix}.slow_path must be an object or null")
    require_string(slow_path, "kind", f"{prefix}.slow_path")
    require_text(slow_path, "label", f"{prefix}.slow_path")
    require_text(slow_path, "detail", f"{prefix}.slow_path")
    require_optional_number(slow_path, "duration_ms", f"{prefix}.slow_path", minimum=0)
    require_optional_number(slow_path, "target_index", f"{prefix}.slow_path", minimum=0)


def validate_comparison_flags(row: JsonObject, prefix: str) -> None:
    flags = row.get("flags")
    if flags is None:
        return
    if not isinstance(flags, list):
        raise ContractError(f"{prefix}.flags must be an array")
    for index, flag in enumerate(flags):
        flag_prefix = f"{prefix}.flags[{index}]"
        if not isinstance(flag, dict):
            raise ContractError(f"{flag_prefix} must be an object")
        require_string(flag, "code", flag_prefix)
        require_string(flag, "label", flag_prefix)
        severity = require_string(flag, "severity", flag_prefix)
        if severity not in {"info", "warning", "critical"}:
            raise ContractError(f"{flag_prefix}.severity must be info, warning, or critical")
        if "evidence" in flag:
            require_text(flag, "evidence", flag_prefix)
        if "target_index" in flag:
            require_optional_number(flag, "target_index", flag_prefix, minimum=0)


def comparison_totals(rows: list[Any]) -> JsonObject:
    typed_rows = [row for row in rows if isinstance(row, dict)]
    totals = {
        "duration_ms": sum(row["duration_ms"] or 0 for row in typed_rows),
        "event_count": sum(row["event_count"] for row in typed_rows),
        "turn_count": sum(row["turn_count"] for row in typed_rows),
        "subagent_count": sum(row["subagent_count"] for row in typed_rows),
        "command_count": sum(row["command_count"] for row in typed_rows),
        "completed_command_count": sum(row["completed_command_count"] for row in typed_rows),
        "idle_gap_count": sum(row["idle_gap_count"] for row in typed_rows),
        "completed_closed_agent_count": sum(int(row.get("completed_closed_agent_count") or 0) for row in typed_rows),
        "completed_open_agent_count": sum(int(row.get("completed_open_agent_count") or 0) for row in typed_rows),
        "orphaned_agent_count": sum(int(row.get("orphaned_agent_count") or 0) for row in typed_rows),
        "closed_unwaited_agent_count": sum(int(row.get("closed_unwaited_agent_count") or 0) for row in typed_rows),
        "close_lagged_agent_count": sum(int(row.get("close_lagged_agent_count") or 0) for row in typed_rows),
        "subagent_close_lag_count": sum(int(row.get("subagent_close_lag_count") or 0) for row in typed_rows),
        "subagent_close_lag_total_ms": sum(int(row.get("subagent_close_lag_total_ms") or 0) for row in typed_rows),
        "total_tokens": sum(row["total_tokens"] for row in typed_rows),
        "input_tokens": sum(row["input_tokens"] for row in typed_rows),
        "output_tokens": sum(row["output_tokens"] for row in typed_rows),
        "cached_input_tokens": sum(row["cached_input_tokens"] for row in typed_rows),
        "reported_usage_runs": sum(1 for row in typed_rows if row["usage_state"] in {"reported", "partial"}),
        "pending_usage_runs": sum(1 for row in typed_rows if row["usage_state"] == "pending"),
        "missing_usage_runs": sum(1 for row in typed_rows if row["usage_state"] == "missing"),
        "tokens_per_command": (sum(row["total_tokens"] for row in typed_rows) / sum(row["completed_command_count"] for row in typed_rows)) if sum(row["completed_command_count"] for row in typed_rows) else None,
    }
    totals.update({key: optional_total_sum(typed_rows, key) for key in OPTIONAL_COMPARISON_PARALLEL_WRITE_KEYS})
    return totals


def optional_total_sum(rows: list[JsonObject], key: str) -> int | None:
    values = [int(row[key]) for row in rows if isinstance(row.get(key), (int, float)) and not isinstance(row.get(key), bool)]
    return sum(values) if values else None


def comparison_flag_counts(rows: list[Any]) -> JsonObject:
    counts: dict[str, int] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        for flag in row.get("flags") or []:
            if not isinstance(flag, dict):
                continue
            code = str(flag.get("code") or "")
            if not code:
                continue
            counts[code] = counts.get(code, 0) + 1
    return sort_count_map(counts)


def require_count_map(value: Any, prefix: str, allow_negative: bool = False) -> JsonObject:
    if not isinstance(value, dict):
        raise ContractError(f"{prefix} must be an object")
    counts: dict[str, int] = {}
    for code, count in value.items():
        code_text = str(code)
        if not code_text:
            raise ContractError(f"{prefix} keys must be non-empty strings")
        if isinstance(count, bool) or not isinstance(count, int):
            raise ContractError(f"{prefix}.{code_text} must be an integer")
        if not allow_negative and count < 0:
            raise ContractError(f"{prefix}.{code_text} must be >= 0")
        if count != 0:
            counts[code_text] = count
    return sort_count_map(counts, absolute=allow_negative)


def require_number_map(value: Any, prefix: str) -> JsonObject:
    if not isinstance(value, dict):
        raise ContractError(f"{prefix} must be an object")
    values: dict[str, int | float] = {}
    for key, number in value.items():
        text = str(key)
        if not text:
            raise ContractError(f"{prefix} keys must be non-empty strings")
        if isinstance(number, bool) or not isinstance(number, (int, float)):
            raise ContractError(f"{prefix}.{text} must be a number")
        if number < 0:
            raise ContractError(f"{prefix}.{text} must be >= 0")
        values[text] = number
    return dict(sorted(values.items()))


def require_enum_count_map(value: Any, prefix: str, allowed: set[str]) -> JsonObject:
    counts = require_count_map(value, prefix)
    unknown = sorted(set(counts) - set(allowed))
    if unknown:
        raise ContractError(f"{prefix} contains unknown aggregate key(s): {', '.join(unknown)}")
    return counts


def count_map_delta(previous: JsonObject, current: JsonObject) -> JsonObject:
    keys = sorted(set(previous) | set(current))
    return sort_count_map({key: int(current.get(key) or 0) - int(previous.get(key) or 0) for key in keys}, absolute=True)


def sort_count_map(counts: JsonObject, absolute: bool = False) -> JsonObject:
    items = ((str(code), int(count)) for code, count in counts.items() if int(count) != 0)
    if absolute:
        return {code: count for code, count in sorted(items, key=lambda item: (-abs(item[1]), item[0]))}
    return {code: count for code, count in sorted(items, key=lambda item: (-item[1], item[0]))}


def validate_leader(leader: Any, rows: list[Any], field: str, name: str) -> None:
    if not rows:
        if leader is not None:
            raise ContractError(f"leaders.{name} must be null when there are no rows")
        return
    if not isinstance(leader, dict):
        raise ContractError(f"leaders.{name} must be an object")
    expected = sorted(rows, key=lambda row: (-(row.get(field) or 0), str(row.get("id") or "")))[0]
    for key in ("id", "label", "source"):
        if leader.get(key) != expected.get(key):
            raise ContractError(f"leaders.{name}.{key} must match selected row")
    if leader.get("value") != expected.get(field):
        raise ContractError(f"leaders.{name}.value must match {field}")


def require_object(payload: JsonObject, key: str, prefix: str = "") -> JsonObject:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise ContractError(f"{field_name(prefix, key)} must be an object")
    return value


def require_array(payload: JsonObject, key: str, prefix: str = "") -> list[Any]:
    value = payload.get(key)
    if not isinstance(value, list):
        raise ContractError(f"{field_name(prefix, key)} must be an array")
    return value


def require_string_array(payload: JsonObject, key: str, prefix: str = "", min_items: int = 0) -> list[str]:
    value = require_array(payload, key, prefix)
    if len(value) < min_items:
        raise ContractError(f"{field_name(prefix, key)} must contain at least {min_items} item(s)")
    strings: list[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, str) or not item:
            raise ContractError(f"{field_name(prefix, key)}[{index}] must be a non-empty string")
        strings.append(item)
    return strings


def require_string(payload: JsonObject, key: str, prefix: str = "") -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise ContractError(f"{field_name(prefix, key)} must be a non-empty string")
    return value


def require_text(payload: JsonObject, key: str, prefix: str = "") -> str:
    value = payload.get(key)
    if not isinstance(value, str):
        raise ContractError(f"{field_name(prefix, key)} must be a string")
    return value


def require_integer(payload: JsonObject, key: str, prefix: str = "", minimum: int | None = None) -> int:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ContractError(f"{field_name(prefix, key)} must be an integer")
    if minimum is not None and value < minimum:
        raise ContractError(f"{field_name(prefix, key)} must be >= {minimum}")
    return value


def require_optional_number(payload: JsonObject, key: str, prefix: str = "", minimum: int | float | None = None) -> int | float | None:
    value = payload.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContractError(f"{field_name(prefix, key)} must be a number or null")
    if minimum is not None and value < minimum:
        raise ContractError(f"{field_name(prefix, key)} must be >= {minimum}")
    return value


def field_name(prefix: str, key: str) -> str:
    return f"{prefix}.{key}" if prefix else key


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs="+", help="JSON contract files to validate.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    failures: list[str] = []
    for path in args.paths:
        try:
            validate_payload(load_payload(path))
        except ContractError as error:
            failures.append(f"{path}: {error}")
        else:
            print(f"ok {path}")
    if failures:
        for failure in failures:
            print(f"error {failure}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
