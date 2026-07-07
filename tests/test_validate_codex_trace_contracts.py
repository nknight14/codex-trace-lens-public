import json
import pathlib
import tempfile
import unittest

from codex_trace_lens import contract_validation as validator
from codex_trace_lens.analysis import compare
from codex_trace_lens.analysis import performance as analyzer
from codex_trace_lens.analysis import scorecard
from codex_trace_lens.analysis import trends

ROOT = pathlib.Path(__file__).resolve().parents[1]


TRACE_JSONL = """\
{"type":"thread.started","_captured_at":"2026-07-02T10:00:00Z"}
{"type":"item.completed","item":{"id":"cmd_1","type":"command_execution","command":"node --check app.js","exit_code":0,"status":"completed"},"_captured_at":"2026-07-02T10:00:05Z"}
{"type":"turn.completed","usage":{"input_tokens":500,"output_tokens":50},"_captured_at":"2026-07-02T10:00:08Z"}
"""

SUBAGENT_JSONL = """\
{"type":"thread.started","_captured_at":"2026-07-02T10:00:00Z"}
{"type":"item.completed","item":{"id":"spawn_1","type":"collab_tool_call","tool":"spawn_agent","receiver_thread_ids":["exp"],"status":"completed"},"_captured_at":"2026-07-02T10:00:10Z"}
{"type":"item.completed","item":{"id":"wait_1","type":"collab_tool_call","tool":"wait","receiver_thread_ids":["exp"],"status":"completed"},"_captured_at":"2026-07-02T10:00:20Z"}
{"type":"item.completed","item":{"id":"close_1","type":"collab_tool_call","tool":"close_agent","receiver_thread_ids":["exp"],"status":"completed"},"_captured_at":"2026-07-02T10:01:00Z"}
{"type":"turn.completed","usage":{"input_tokens":500,"output_tokens":50},"_captured_at":"2026-07-02T10:01:05Z"}
"""

QUALITY_JSONL = """\
{"type":"thread.started","_captured_at":"2026-07-02T11:00:00Z"}
{"type":"item.completed","item":{"id":"spawn_1","type":"collab_tool_call","tool":"spawn_agent","prompt":"请 review 本次改动。","receiver_thread_ids":["review"],"status":"completed"},"_captured_at":"2026-07-02T11:00:10Z"}
{"type":"item.completed","item":{"id":"wait_1","type":"collab_tool_call","tool":"wait","receiver_thread_ids":["review"],"agents_states":{"review":{"status":"completed","message":"fix-required\\n\\n- Missing focused test."}},"status":"completed"},"_captured_at":"2026-07-02T11:00:20Z"}
{"type":"item.completed","item":{"id":"spawn_2","type":"collab_tool_call","tool":"spawn_agent","prompt":"Definition of Done 明确，做最小修改。","receiver_thread_ids":["mech"],"status":"completed"},"_captured_at":"2026-07-02T11:00:30Z"}
{"type":"item.completed","item":{"id":"wait_2","type":"collab_tool_call","tool":"wait","receiver_thread_ids":["mech"],"agents_states":{"mech":{"status":"completed","message":"Patch applied; validation passed."}},"status":"completed"},"_captured_at":"2026-07-02T11:00:40Z"}
{"type":"turn.completed","usage":{"input_tokens":500,"output_tokens":50},"_captured_at":"2026-07-02T11:01:05Z"}
"""

MAIN_HEAVY_JSONL = """\
{"type":"thread.started","_captured_at":"2026-07-02T14:00:00Z"}
{"type":"turn.completed","usage":{"input_tokens":100000,"output_tokens":1},"_captured_at":"2026-07-02T14:03:00Z"}
"""


def protocol_comparison_payload() -> dict:
    return {
        "schema_version": compare.SCHEMA_VERSION,
        "generated_at": "2026-07-07T00:00:00Z",
        "run_count": 1,
        "rows": [
            {
                "id": "protocol-run",
                "label": "protocol-run",
                "source": "protocol-source",
                "duration_ms": 1000,
                "event_count": 1,
                "turn_count": 1,
                "coordination_mode": "scout-only",
                "actor_count": 2,
                "subagent_count": 1,
                "command_count": 0,
                "completed_command_count": 0,
                "idle_gap_count": 0,
                "max_concurrent_agents": 1,
                "parallel_efficiency": None,
                "main_wait_blocked_ms": None,
                "reviewer_outcome_count": 0,
                "reviewer_accept_count": 0,
                "reviewer_fix_required_count": 0,
                "reviewer_reject_count": 0,
                "reviewer_unknown_count": 0,
                "delegated_verification_count": 0,
                "delegated_verification_pass_count": 0,
                "delegated_verification_fail_count": 0,
                "delegated_verification_unknown_count": 0,
                "delegation_policy": "delegation-heavy-dogfood",
                "work_package_source": "scout_drafted",
                "delegation_reason": "scout_needed",
                "scout_draft_count": 1,
                "scout_draft_accepted_count": 1,
                "total_tokens": 100,
                "input_tokens": 80,
                "output_tokens": 20,
                "cached_input_tokens": 0,
                "usage_state": "reported",
                "lifecycle_state": "completed",
                "flags": [],
            }
        ],
    }


def planner_artifact_payload() -> dict:
    return {
        "schema_version": "codex.trace.planner_artifact.v1",
        "generated_at": "2026-07-06T08:00:00Z",
        "matrix_version": "2026-07",
        "source": {
            "project": "demo-project",
            "thread_id": "thread-demo",
            "turn_id": "turn-1",
            "origin": "planner",
        },
        "declared": {
            "source_layer": "declared",
            "summary": "Plan a bounded implementation pass.",
            "planner_role": "planner",
            "scheduler_profile": "packed",
            "work_packages": [
                {
                    "id": "wp-scout",
                    "title": "Inspect relevant files.",
                    "kind": "scout",
                    "owner_hint": "explorer",
                    "allowed_paths": ["codex_trace_lens/analysis"],
                    "forbidden_paths": ["tools/codex-trace-viewer/app.js"],
                    "depends_on": [],
                    "risk": "low",
                    "dod": ["Return concrete file references."],
                    "verification": [],
                    "stop_conditions": ["Stop if the target module is missing."],
                },
                {
                    "id": "wp-implement",
                    "title": "Apply the scoped change.",
                    "kind": "execute",
                    "owner_hint": "mech-executor",
                    "allowed_paths": ["codex_trace_lens/analysis/scorecard.py"],
                    "forbidden_paths": ["docs/DELEGATION_PLAYBOOK.md"],
                    "depends_on": ["wp-scout"],
                    "risk": "medium",
                    "dod": ["Patch only the allowed files."],
                    "verification": ["python scripts/check.py --level quick"],
                    "stop_conditions": ["Stop after repeated test failure."],
                },
            ],
            "write_leases": [
                {"package_id": "wp-scout", "owner": "explorer", "paths": ["codex_trace_lens/analysis"]},
                {
                    "package_id": "wp-implement",
                    "owner": "mech-executor",
                    "paths": ["codex_trace_lens/analysis/scorecard.py"],
                    "forbidden_paths": ["docs/DELEGATION_PLAYBOOK.md"],
                },
            ],
            "parallel_write": {
                "work_package_plan_count": 2,
                "write_lease_count": 2,
                "parallel_write_package_count": 1,
                "write_conflict_count": 0,
                "main_unplanned_edit_count": 0,
                "review_after_parallel_write_count": 0,
            },
            "waves": [
                {"id": "wave-1", "profile": "serial", "work_packages": ["wp-scout"]},
                {"id": "wave-2", "profile": "packed", "work_packages": ["wp-implement"]},
            ],
        },
    }


class ValidateCodexTraceContractsTests(unittest.TestCase):
    def test_validates_generated_performance_and_comparison_payloads(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "run.jsonl"
            trace.write_text(TRACE_JSONL, encoding="utf-8")
            performance = analyzer.summarize(trace)
            comparison = compare.compare([trace])
            comparison_path = pathlib.Path(tmp) / "comparison.json"
            comparison_path.write_text(json.dumps(comparison, ensure_ascii=False), encoding="utf-8")
            trend_payload = trends.build_trends([comparison_path])

        validator.validate_payload(performance)
        validator.validate_payload(comparison)
        validator.validate_payload(trend_payload)

    def test_accepts_older_v1_payloads_without_lifecycle_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "run.jsonl"
            trace.write_text(SUBAGENT_JSONL, encoding="utf-8")
            performance = analyzer.summarize(trace)
            comparison = compare.compare([trace])

        for subagent in performance["subagents"]:
            subagent.pop("lifecycle_state", None)
        for row in comparison["rows"]:
            for key in validator.OPTIONAL_COMPARISON_LIFECYCLE_KEYS:
                row.pop(key, None)
        for key in validator.OPTIONAL_COMPARISON_LIFECYCLE_KEYS:
            comparison["totals"].pop(key, None)

        validator.validate_payload(performance)
        validator.validate_payload(comparison)

    def test_validates_planner_artifact_payload(self):
        validator.validate_payload(planner_artifact_payload())

    def test_rejects_planner_artifact_with_unknown_dependency(self):
        payload = planner_artifact_payload()
        payload["declared"]["work_packages"][1]["depends_on"] = ["missing-package"]

        with self.assertRaisesRegex(validator.ContractError, "unknown package"):
            validator.validate_payload(payload)

    def test_rejects_planner_artifact_with_unknown_write_lease_package(self):
        payload = planner_artifact_payload()
        payload["declared"]["write_leases"][1]["package_id"] = "missing-package"

        with self.assertRaisesRegex(validator.ContractError, "write_leases.*unknown package"):
            validator.validate_payload(payload)

    def test_rejects_planner_artifact_with_impossible_parallel_write_count(self):
        payload = planner_artifact_payload()
        payload["declared"]["parallel_write"]["parallel_write_package_count"] = 3

        with self.assertRaisesRegex(validator.ContractError, "parallel_write_package_count"):
            validator.validate_payload(payload)

    def test_validates_delegation_scorecard_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            main_trace = pathlib.Path(tmp) / "main.jsonl"
            delegated_trace = pathlib.Path(tmp) / "delegated.jsonl"
            quality_trace = pathlib.Path(tmp) / "quality.jsonl"
            main_trace.write_text(TRACE_JSONL, encoding="utf-8")
            delegated_trace.write_text(SUBAGENT_JSONL, encoding="utf-8")
            quality_trace.write_text(QUALITY_JSONL, encoding="utf-8")
            payload = scorecard.build_scorecard([main_trace, delegated_trace, quality_trace])

        validator.validate_payload(payload)
        self.assertEqual(payload["schema_version"], "codex.trace.delegation_scorecard.v1")
        self.assertEqual(payload["run_count"], 3)
        self.assertEqual(payload["groups"]["delegation_economics"]["delegated_run_count"], 2)
        self.assertEqual(payload["groups"]["delegation_economics"]["delegation_rate"], 0.6667)
        quality = payload["groups"]["quality_gates"]
        self.assertEqual(quality["reviewer_fix_required_count"], 1)
        self.assertEqual(quality["reviewer_fix_required_rate"], 1.0)
        self.assertEqual(quality["delegated_verification_pass_count"], 1)
        self.assertEqual(quality["delegated_verification_pass_rate"], 1.0)
        self.assertEqual(quality["premature_close_count"], 0)
        lifecycle = payload["groups"]["lifecycle_hygiene"]
        self.assertEqual(lifecycle["completed_closed_agent_count"], 1)
        self.assertEqual(lifecycle["completed_open_agent_count"], 2)
        self.assertEqual(lifecycle["hygiene_issue_count"], 2)
        parallel = payload["groups"]["parallel_effectiveness"]
        self.assertIsNone(parallel["main_thread_token_share"])
        self.assertIn("wrapper traces may remain aggregate-only", parallel["main_thread_token_share_missing_reason"])
        quota = payload["groups"]["quota_economics"]
        self.assertEqual(quota["mode"], "subscription_quota")
        self.assertEqual(quota["cash_claim"], "not_estimated")
        self.assertIsNone(quota["token_mix"]["main_thread_token_share"])
        self.assertIsNone(quota["token_mix"]["expensive_model_token_share"])
        self.assertIsNone(quota["quota_estimate"]["estimated_quota_burn"])
        self.assertIn("role-level token split", quota["token_mix"]["missing_reason"])
        self.assertIn("not provided", quota["quota_estimate"]["missing_reason"])
        parallel_write = payload["groups"]["parallel_write"]
        self.assertIsNone(parallel_write["parallel_write_package_count"])
        self.assertIn("work-package plans", parallel_write["missing_reason"])
        fit = payload["groups"]["delegation_fit"]
        self.assertEqual(fit["underdelegation_candidate_count"], 0)
        self.assertEqual(fit["overdelegation_candidate_count"], 2)
        self.assertIsNone(fit["scout_missing_candidate_count"])
        protocol = payload["groups"]["delegation_protocol"]
        self.assertIsNone(protocol["active_policy"])
        self.assertIsNone(protocol["delegation_policy_counts"])
        self.assertIn("delegation policy", protocol["missing_reason"])
        payload["groups"]["parallel_effectiveness"]["average_parallel_efficiency"] = 1.25
        validator.validate_payload(payload)

    def test_scorecard_reports_delegation_heavy_protocol_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "comparison.json"
            path.write_text(json.dumps(protocol_comparison_payload()), encoding="utf-8")
            payload = scorecard.build_scorecard([path], delegation_policy="delegation-heavy-dogfood")

        validator.validate_payload(payload)
        protocol = payload["groups"]["delegation_protocol"]
        self.assertEqual(protocol["active_policy"], "delegation-heavy-dogfood")
        self.assertEqual(protocol["delegation_policy_counts"], {"delegation-heavy-dogfood": 1})
        self.assertEqual(protocol["work_package_source_counts"], {"scout_drafted": 1})
        self.assertEqual(protocol["scout_draft_count"], 1)
        self.assertEqual(protocol["scout_draft_accepted_count"], 1)
        self.assertEqual(protocol["missing_reason"], "")

    def test_scorecard_quota_economics_uses_optional_token_split_and_weights(self):
        payload = protocol_comparison_payload()
        row = payload["rows"][0]
        row.update(
            {
                "total_tokens": 1000,
                "input_tokens": 900,
                "output_tokens": 100,
                "main_thread_tokens": 700,
                "subagent_tokens": 300,
                "reviewer_tokens": 200,
                "executor_tokens": 100,
                "model_token_totals": {
                    "gpt-5.5": 600,
                    "gpt-5.4-mini": 400,
                },
            }
        )
        weights = {
            "version": "test-local-weights",
            "weights": {
                "gpt-5.5": 1.0,
                "gpt-5.4-mini": 0.2,
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "comparison.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            score = scorecard.build_scorecard([path], quota_weights=weights)

        validator.validate_payload(score)
        parallel = score["groups"]["parallel_effectiveness"]
        quota = score["groups"]["quota_economics"]
        token_mix = quota["token_mix"]
        estimate = quota["quota_estimate"]
        risks = quota["cost_risks"]
        self.assertEqual(parallel["main_thread_token_share"], 0.7)
        self.assertEqual(token_mix["main_thread_tokens"], 700)
        self.assertEqual(token_mix["subagent_tokens"], 300)
        self.assertEqual(token_mix["rows_with_role_token_split"], 1)
        self.assertEqual(token_mix["rows_with_model_token_totals"], 1)
        self.assertEqual(token_mix["expensive_model_tokens"], 600)
        self.assertEqual(token_mix["main_thread_token_share"], 0.7)
        self.assertEqual(token_mix["expensive_model_token_share"], 0.6)
        self.assertEqual(token_mix["reviewer_token_ratio"], 2.0)
        self.assertEqual(token_mix["missing_reason"], "")
        self.assertEqual(estimate["weight_version"], "test-local-weights")
        self.assertEqual(estimate["estimated_quota_burn"], 680.0)
        self.assertEqual(estimate["weighted_tokens_by_model"], {"gpt-5.4-mini": 80.0, "gpt-5.5": 600.0})
        self.assertEqual(estimate["missing_reason"], "")
        self.assertTrue(risks["reviewer_cost_center_candidate"])
        self.assertIsNone(risks["main_rework_cost_candidate"])
        self.assertIn("main-thread rework", risks["missing_reason"])

    def test_scorecard_quota_economics_keeps_mixed_token_coverage_nullable(self):
        payload = protocol_comparison_payload()
        first = payload["rows"][0]
        first.update(
            {
                "total_tokens": 1000,
                "input_tokens": 900,
                "output_tokens": 100,
                "main_thread_tokens": 700,
                "subagent_tokens": 300,
                "reviewer_tokens": 200,
                "executor_tokens": 100,
                "model_token_totals": {"gpt-5.5": 1000},
            }
        )
        second = dict(first)
        second.update(
            {
                "id": "aggregate-only",
                "label": "aggregate-only",
                "source": "aggregate-only",
                "main_thread_tokens": None,
                "subagent_tokens": None,
                "reviewer_tokens": None,
                "executor_tokens": None,
                "model_token_totals": None,
            }
        )
        payload["rows"] = [first, second]
        payload["run_count"] = 2
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "comparison.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            score = scorecard.build_scorecard(
                [path],
                quota_weights={"version": "test", "weights": {"gpt-5.5": 1.0}},
            )

        validator.validate_payload(score)
        quota = score["groups"]["quota_economics"]
        token_mix = quota["token_mix"]
        estimate = quota["quota_estimate"]
        self.assertEqual(token_mix["rows_with_role_token_split"], 1)
        self.assertEqual(token_mix["rows_with_model_token_totals"], 1)
        self.assertIsNone(token_mix["main_thread_token_share"])
        self.assertIsNone(token_mix["expensive_model_token_share"])
        self.assertIsNone(estimate["estimated_quota_burn"])
        self.assertIn("coverage 1/2", token_mix["missing_reason"])
        self.assertIn("coverage 1/2", estimate["missing_reason"])

    def test_scorecard_active_policy_does_not_claim_row_protocol_evidence(self):
        payload = scorecard.build_scorecard([], delegation_policy="secret-project-alpha")

        validator.validate_payload(payload)
        protocol = payload["groups"]["delegation_protocol"]
        self.assertEqual(protocol["active_policy"], "other")
        self.assertIsNone(protocol["delegation_policy_counts"])
        self.assertIsNone(protocol["work_package_source_counts"])
        self.assertIn("comparison rows do not yet expose", protocol["missing_reason"])

    def test_scorecard_rejects_impossible_scout_draft_protocol_count(self):
        payload = {
            "schema_version": "codex.trace.delegation_scorecard.v1",
            "generated_at": "2026-07-07T00:00:00Z",
            "matrix_version": "2026-07",
            "source": {"kind": "comparison_rows", "input_count": 0, "comparison_run_count": 0},
            "run_count": 0,
            "groups": scorecard.build_scorecard([])["groups"],
        }
        payload["groups"]["delegation_protocol"]["scout_draft_count"] = 1
        payload["groups"]["delegation_protocol"]["scout_draft_accepted_count"] = 2

        with self.assertRaisesRegex(validator.ContractError, "scout_draft_accepted_count"):
            validator.validate_payload(payload)

    def test_scorecard_rejects_unknown_protocol_count_keys(self):
        payload = scorecard.build_scorecard([])
        payload["groups"]["delegation_protocol"]["delegation_policy_counts"] = {"secret-project-alpha": 1}

        with self.assertRaisesRegex(validator.ContractError, "unknown aggregate key"):
            validator.validate_payload(payload)

    def test_old_comparison_rows_round_trip_without_protocol_fields(self):
        payload = protocol_comparison_payload()
        for key in ("delegation_policy", "delegation_reason", "not_delegated_reason", "work_package_source"):
            payload["rows"][0].pop(key, None)
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "comparison.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            roundtrip = compare.compare([path])

        validator.validate_payload(roundtrip)
        self.assertIsNone(roundtrip["rows"][0]["delegation_policy"])
        self.assertIsNone(roundtrip["rows"][0]["work_package_source"])

    def test_scorecard_rejects_impossible_parallel_write_partial_counts(self):
        payload = scorecard.build_scorecard([])
        payload["groups"]["parallel_write"]["review_after_parallel_write_count"] = 1

        with self.assertRaisesRegex(validator.ContractError, "parallel_write_package_count"):
            validator.validate_payload(payload)

    def test_comparison_rejects_bad_parallel_write_totals(self):
        payload = protocol_comparison_payload()
        row = payload["rows"][0]
        row.update(
            {
                "work_package_plan_count": 3,
                "write_lease_count": 3,
                "parallel_write_package_count": 2,
                "write_conflict_count": 1,
                "main_unplanned_edit_count": 1,
                "review_after_parallel_write_count": 1,
            }
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "comparison.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            roundtrip = compare.compare([path])

        validator.validate_payload(roundtrip)
        roundtrip["totals"]["parallel_write_package_count"] = 999
        with self.assertRaisesRegex(validator.ContractError, "parallel_write_package_count"):
            validator.validate_payload(roundtrip)

    def test_comparison_rejects_unknown_protocol_row_values(self):
        payload = protocol_comparison_payload()
        payload["rows"][0]["delegation_policy"] = "secret-project-alpha"

        with self.assertRaisesRegex(validator.ContractError, "delegation_policy"):
            validator.validate_comparison_row(payload["rows"][0], 0)

    def test_scorecard_reports_delegation_fit_candidates(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "main-heavy.jsonl"
            trace.write_text(MAIN_HEAVY_JSONL, encoding="utf-8")
            payload = scorecard.build_scorecard([trace])

        validator.validate_payload(payload)
        fit = payload["groups"]["delegation_fit"]
        self.assertEqual(fit["underdelegation_candidate_count"], 1)
        self.assertEqual(fit["review_gate_missing_candidate_count"], 1)
        self.assertEqual(fit["heavy_main_only_run_count"], 1)
        self.assertEqual(fit["overdelegation_candidate_count"], 0)
        self.assertIn("file-touch or read-breadth counts", fit["missing_reason"])

    def test_scorecard_delegation_fit_missing_reason_tracks_scout_evidence(self):
        payload = {
            "schema_version": compare.SCHEMA_VERSION,
            "generated_at": "2026-07-06T08:00:00Z",
            "run_count": 1,
            "rows": [
                {
                    "id": "read-heavy",
                    "label": "read-heavy",
                    "source": "read-heavy",
                    "duration_ms": 1000,
                    "event_count": 4,
                    "turn_count": 1,
                    "coordination_mode": "main-only",
                    "actor_count": 1,
                    "subagent_count": 0,
                    "command_count": 0,
                    "completed_command_count": 0,
                    "idle_gap_count": 0,
                    "file_touch_count": 4,
                    "read_breadth_count": None,
                    "max_concurrent_agents": 0,
                    "parallel_efficiency": None,
                    "main_wait_blocked_ms": None,
                    "reviewer_outcome_count": 0,
                    "reviewer_accept_count": 0,
                    "reviewer_fix_required_count": 0,
                    "reviewer_reject_count": 0,
                    "reviewer_unknown_count": 0,
                    "delegated_verification_count": 0,
                    "delegated_verification_pass_count": 0,
                    "delegated_verification_fail_count": 0,
                    "delegated_verification_unknown_count": 0,
                    "total_tokens": 10,
                    "input_tokens": 9,
                    "output_tokens": 1,
                    "cached_input_tokens": 0,
                    "cache_ratio": None,
                    "tokens_per_command": None,
                    "usage_state": "reported",
                    "lifecycle_state": "completed",
                    "slow_path": None,
                    "flags": [],
                }
            ],
            "totals": {},
            "leaders": {},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "comparison.json"
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            score = scorecard.build_scorecard([path])

        fit = score["groups"]["delegation_fit"]
        self.assertEqual(fit["scout_missing_candidate_count"], 1)
        self.assertNotIn("scout opportunities stay null", fit["missing_reason"])

    def test_scorecard_parallel_write_group_aggregates_optional_row_counters(self):
        payload = {
            "schema_version": compare.SCHEMA_VERSION,
            "generated_at": "2026-07-06T08:00:00Z",
            "run_count": 1,
            "rows": [
                {
                    "id": "parallel-refactor",
                    "label": "parallel-refactor",
                    "source": "parallel-refactor",
                    "duration_ms": 1000,
                    "event_count": 4,
                    "turn_count": 1,
                    "coordination_mode": "execute-review",
                    "actor_count": 2,
                    "subagent_count": 1,
                    "command_count": 1,
                    "completed_command_count": 1,
                    "idle_gap_count": 0,
                    "file_touch_count": None,
                    "read_breadth_count": None,
                    "work_package_plan_count": 3,
                    "write_lease_count": 3,
                    "parallel_write_package_count": 2,
                    "write_conflict_count": 1,
                    "main_unplanned_edit_count": 1,
                    "review_after_parallel_write_count": 1,
                    "max_concurrent_agents": 1,
                    "parallel_efficiency": None,
                    "main_wait_blocked_ms": None,
                    "reviewer_outcome_count": 1,
                    "reviewer_accept_count": 1,
                    "reviewer_fix_required_count": 0,
                    "reviewer_reject_count": 0,
                    "reviewer_unknown_count": 0,
                    "delegated_verification_count": 0,
                    "delegated_verification_pass_count": 0,
                    "delegated_verification_fail_count": 0,
                    "delegated_verification_unknown_count": 0,
                    "total_tokens": 10,
                    "input_tokens": 9,
                    "output_tokens": 1,
                    "cached_input_tokens": 0,
                    "cache_ratio": None,
                    "tokens_per_command": 10,
                    "usage_state": "reported",
                    "lifecycle_state": "completed",
                    "slow_path": None,
                    "flags": [],
                }
            ],
            "totals": {},
            "leaders": {},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "comparison.json"
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            score = scorecard.build_scorecard([path])

        validator.validate_payload(score)
        parallel_write = score["groups"]["parallel_write"]
        self.assertEqual(parallel_write["work_package_plan_count"], 3)
        self.assertEqual(parallel_write["write_lease_count"], 3)
        self.assertEqual(parallel_write["parallel_write_package_count"], 2)
        self.assertEqual(parallel_write["write_conflict_count"], 1)
        self.assertEqual(parallel_write["main_unplanned_edit_count"], 1)
        self.assertEqual(parallel_write["review_after_parallel_write_count"], 1)
        self.assertEqual(parallel_write["review_after_parallel_write_rate"], 0.5)
        self.assertEqual(parallel_write["missing_reason"], "")

        score["groups"]["parallel_write"]["review_after_parallel_write_count"] = 3
        with self.assertRaisesRegex(validator.ContractError, "review_after_parallel_write_count"):
            validator.validate_payload(score)

    def test_rejects_delegation_scorecard_with_bad_quality_buckets(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "quality.jsonl"
            trace.write_text(QUALITY_JSONL, encoding="utf-8")
            payload = scorecard.build_scorecard([trace])

        payload["groups"]["quality_gates"]["reviewer_outcome_count"] += 1

        with self.assertRaisesRegex(validator.ContractError, "reviewer_outcome_count"):
            validator.validate_payload(payload)

    def test_rejects_delegation_scorecard_with_bad_lifecycle_hygiene_issue_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "delegated.jsonl"
            trace.write_text(SUBAGENT_JSONL, encoding="utf-8")
            payload = scorecard.build_scorecard([trace])

        payload["groups"]["lifecycle_hygiene"]["closed_unwaited_agent_count"] += 1

        with self.assertRaisesRegex(validator.ContractError, "hygiene_issue_count"):
            validator.validate_payload(payload)

    def test_rejects_delegation_scorecard_with_mismatched_premature_close_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "delegated.jsonl"
            trace.write_text(SUBAGENT_JSONL, encoding="utf-8")
            payload = scorecard.build_scorecard([trace])

        payload["groups"]["quality_gates"]["premature_close_count"] += 1

        with self.assertRaisesRegex(validator.ContractError, "premature_close_count"):
            validator.validate_payload(payload)

    def test_rejects_delegation_scorecard_with_bad_rate(self):
        payload = {
            "schema_version": "codex.trace.delegation_scorecard.v1",
            "generated_at": "2026-07-06T08:00:00Z",
            "matrix_version": "2026-07",
            "source": {"kind": "comparison_rows", "input_count": 1},
            "run_count": 1,
            "groups": {
                "delegation_economics": {
                    "delegated_run_count": 1,
                    "delegation_rate": 2,
                    "small_task_delegated_run_count": 0,
                    "estimated_spawn_overhead_tokens": None,
                    "spawn_overhead_sample_count": 1,
                },
                "parallel_effectiveness": {
                    "rows_with_parallel_efficiency": 0,
                    "average_parallel_efficiency": None,
                    "total_main_wait_blocked_ms": None,
                    "average_main_wait_blocked_ms": None,
                    "high_blocked_run_count": 0,
                    "main_thread_token_share": None,
                    "main_thread_token_share_missing_reason": "comparison rows do not yet expose token split",
                },
                "quality_gates": {
                    "reviewer_fix_required_rate": None,
                    "delegated_verification_pass_rate": None,
                    "repair_round_count": None,
                    "premature_close_count": 0,
                    "missing_reason": "",
                },
                "lifecycle_hygiene": {
                    "completed_closed_agent_count": 0,
                    "completed_open_agent_count": 0,
                    "orphaned_agent_count": 0,
                    "closed_unwaited_agent_count": 0,
                    "close_lagged_agent_count": 0,
                    "close_lag_threshold_ms": 60000,
                    "subagent_close_lag_count": 0,
                    "subagent_close_lag_total_ms": 0,
                    "average_close_lag_ms": None,
                    "hygiene_issue_count": 0,
                    "missing_reason": "",
                },
                "calibration_and_drift": {
                    "matrix_version": "2026-07",
                    "matrix_deviation_count": None,
                    "planner_drift_count": None,
                    "missing_reason": "",
                },
            },
        }

        with self.assertRaisesRegex(validator.ContractError, "delegation_rate"):
            validator.validate_payload(payload)

    def test_rejects_delegation_scorecard_with_bad_coordination_share(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "delegated.jsonl"
            trace.write_text(SUBAGENT_JSONL, encoding="utf-8")
            payload = scorecard.build_scorecard([trace])

        payload["groups"]["parallel_effectiveness"]["main_thread_token_share"] = 1.1

        with self.assertRaisesRegex(validator.ContractError, "main_thread_token_share"):
            validator.validate_payload(payload)

    def test_accepts_legacy_scorecard_without_coordination_share(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "delegated.jsonl"
            trace.write_text(SUBAGENT_JSONL, encoding="utf-8")
            payload = scorecard.build_scorecard([trace])

        parallel = payload["groups"]["parallel_effectiveness"]
        del parallel["main_thread_token_share"]
        del parallel["main_thread_token_share_missing_reason"]

        validator.validate_payload(payload)

    def test_rejects_bad_coordination_share_missing_reason_type(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "delegated.jsonl"
            trace.write_text(SUBAGENT_JSONL, encoding="utf-8")
            payload = scorecard.build_scorecard([trace])

        payload["groups"]["parallel_effectiveness"]["main_thread_token_share_missing_reason"] = 123

        with self.assertRaisesRegex(validator.ContractError, "main_thread_token_share_missing_reason"):
            validator.validate_payload(payload)

    def test_rejects_comparison_with_bad_totals(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "run.jsonl"
            trace.write_text(TRACE_JSONL, encoding="utf-8")
            comparison = compare.compare([trace])
        comparison["totals"]["total_tokens"] += 1

        with self.assertRaisesRegex(validator.ContractError, "totals.total_tokens"):
            validator.validate_payload(comparison)

    def test_rejects_comparison_with_bad_flagged_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "run.jsonl"
            trace.write_text(TRACE_JSONL, encoding="utf-8")
            comparison = compare.compare([trace])
        comparison["totals"]["flagged_runs"] += 1

        with self.assertRaisesRegex(validator.ContractError, "totals.flagged_runs"):
            validator.validate_payload(comparison)

    def test_rejects_comparison_with_bad_flag_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "run.jsonl"
            trace.write_text(TRACE_JSONL, encoding="utf-8")
            comparison = compare.compare([trace])
        comparison["totals"]["flag_counts"] = {"slow": 1}

        with self.assertRaisesRegex(validator.ContractError, "totals.flag_counts"):
            validator.validate_payload(comparison)

    def test_rejects_comparison_with_unknown_coordination_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "run.jsonl"
            trace.write_text(TRACE_JSONL, encoding="utf-8")
            comparison = compare.compare([trace])
        comparison["rows"][0]["coordination_mode"] = "matrix-oracle"

        with self.assertRaisesRegex(validator.ContractError, "coordination_mode"):
            validator.validate_payload(comparison)

    def test_rejects_performance_with_bad_subagent_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "run.jsonl"
            trace.write_text(SUBAGENT_JSONL, encoding="utf-8")
            performance = analyzer.summarize(trace)
        performance["subagents"][0]["close_lag_ms"] += 1

        with self.assertRaisesRegex(validator.ContractError, "close_lag_ms"):
            validator.validate_payload(performance)

    def test_rejects_comparison_with_bad_flag_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "run.jsonl"
            trace.write_text(TRACE_JSONL, encoding="utf-8")
            comparison = compare.compare([trace])
        comparison["rows"][0]["flags"] = [{"code": "slow", "label": "Slow", "severity": "warning", "evidence": 120000}]
        comparison["totals"]["flagged_runs"] = 1

        with self.assertRaisesRegex(validator.ContractError, r"flags\[0\]\.evidence"):
            validator.validate_payload(comparison)

    def test_rejects_comparison_with_bad_slow_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "run.jsonl"
            trace.write_text(TRACE_JSONL, encoding="utf-8")
            comparison = compare.compare([trace])
        comparison["rows"][0]["slow_path"] = "slow"

        with self.assertRaisesRegex(validator.ContractError, "slow_path"):
            validator.validate_payload(comparison)

    def test_rejects_trend_with_bad_flagged_delta(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "run.jsonl"
            trace.write_text(TRACE_JSONL, encoding="utf-8")
            comparison = compare.compare([trace])
            comparison_path = pathlib.Path(tmp) / "comparison.json"
            comparison_path.write_text(json.dumps(comparison, ensure_ascii=False), encoding="utf-8")
            trend_payload = trends.build_trends([comparison_path])
        trend_payload["summary"]["flagged_runs_delta"] += 1

        with self.assertRaisesRegex(validator.ContractError, "summary.flagged_runs_delta"):
            validator.validate_payload(trend_payload)

    def test_rejects_unknown_schema(self):
        with self.assertRaisesRegex(validator.ContractError, "unsupported schema_version"):
            validator.validate_payload({"schema_version": "example.unknown"})

    def test_rejects_non_object_json_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "array.json"
            path.write_text("[]", encoding="utf-8")

            with self.assertRaisesRegex(validator.ContractError, "top-level JSON value"):
                validator.load_payload(path)


if __name__ == "__main__":
    unittest.main()
