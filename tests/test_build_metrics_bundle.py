import json
import pathlib
import tempfile
import unittest

from codex_trace_lens import contract_validation as validator
from codex_trace_lens.analysis import compare
from codex_trace_lens.analysis import metrics_bundle as metrics_builder

ROOT = pathlib.Path(__file__).resolve().parents[1]


TRACE_JSONL = """\
{"type":"thread.started","_captured_at":"2026-07-02T10:00:00Z"}
{"type":"item.completed","item":{"id":"spawn_1","type":"collab_tool_call","tool":"spawn_agent","receiver_thread_ids":["worker"],"status":"completed"},"_captured_at":"2026-07-02T10:00:10Z"}
{"type":"item.completed","item":{"id":"wait_1","type":"collab_tool_call","tool":"wait","receiver_thread_ids":["worker"],"agents_states":{"worker":{"status":"completed","message":"Done."}},"status":"completed"},"_captured_at":"2026-07-02T10:00:20Z"}
{"type":"turn.completed","usage":{"input_tokens":500,"output_tokens":50},"_captured_at":"2026-07-02T10:01:00Z"}
"""

CLOSED_UNWAITED_JSONL = """\
{"type":"thread.started","_captured_at":"2026-07-02T10:00:00Z"}
{"type":"item.completed","item":{"id":"spawn_1","type":"collab_tool_call","tool":"spawn_agent","receiver_thread_ids":["review"],"status":"completed"},"_captured_at":"2026-07-02T10:00:10Z"}
{"type":"item.completed","item":{"id":"close_1","type":"collab_tool_call","tool":"close_agent","receiver_thread_ids":["review"],"status":"completed"},"_captured_at":"2026-07-02T10:00:30Z"}
{"type":"turn.completed","usage":{"input_tokens":500,"output_tokens":50},"_captured_at":"2026-07-02T10:01:00Z"}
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
                "id": "private-protocol-run",
                "label": "private label",
                "source": "private-source",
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


class BuildMetricsBundleTests(unittest.TestCase):
    def test_builds_aggregate_bundle_without_row_level_or_raw_trace_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "private-thread-name.jsonl"
            trace.write_text(TRACE_JSONL, encoding="utf-8")
            payload = metrics_builder.build_metrics_bundle([trace], tool_version="test-version")

        validator.validate_payload(payload)
        raw = json.dumps(payload, ensure_ascii=False)
        self.assertEqual(payload["schema_version"], "codex.trace.metrics_bundle.v1")
        self.assertEqual(payload["privacy_level"], "aggregate")
        self.assertFalse(payload["source"]["contains_raw_trace"])
        self.assertFalse(payload["source"]["contains_row_level_data"])
        self.assertEqual(payload["sample"]["run_count"], 1)
        self.assertEqual(payload["metrics"]["delegated_run_count"], 1)
        self.assertNotIn("private-thread-name", raw)
        self.assertNotIn("Done.", raw)

    def test_recommendations_flag_unknown_delegated_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "run.jsonl"
            trace.write_text(TRACE_JSONL, encoding="utf-8")
            payload = metrics_builder.build_metrics_bundle([trace])

        codes = {item["code"] for item in payload["recommendations"]}
        self.assertIn("verification-contract", codes)

    def test_closed_unwaited_lifecycle_flag_survives_aggregate_bundle_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "closed-unwaited.jsonl"
            trace.write_text(CLOSED_UNWAITED_JSONL, encoding="utf-8")
            payload = metrics_builder.build_metrics_bundle([trace])

        validator.validate_payload(payload)
        self.assertEqual(payload["metrics"]["closed_unwaited_agent_count"], 1)
        self.assertEqual(payload["metrics"]["parallel_efficiency_p50"], None)
        self.assertEqual(payload["metrics"]["flag_counts"], {"closed-unwaited": 1, "small-task-delegated": 1})

    def test_delegation_fit_opportunities_are_aggregate_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "private-heavy-thread.jsonl"
            trace.write_text(MAIN_HEAVY_JSONL, encoding="utf-8")
            payload = metrics_builder.build_metrics_bundle([trace])

        validator.validate_payload(payload)
        self.assertEqual(payload["metrics"]["main_thread_delegation_opportunity_count"], 1)
        self.assertEqual(payload["metrics"]["review_gate_missing_candidate_count"], 1)
        self.assertEqual(payload["metrics"]["delegation_fit_underdelegation_candidate_count"], 1)
        self.assertEqual(payload["metrics"]["flag_counts"], {"review-gate-missing-candidate": 1, "slow": 1, "token-heavy": 1})
        codes = {item["code"] for item in payload["recommendations"]}
        self.assertIn("main-thread-review-candidates", codes)
        self.assertNotIn("private-heavy-thread", json.dumps(payload, ensure_ascii=False))

    def test_delegation_protocol_metrics_are_aggregate_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "protocol-comparison.json"
            path.write_text(json.dumps(protocol_comparison_payload()), encoding="utf-8")
            payload = metrics_builder.build_metrics_bundle([path])

        validator.validate_payload(payload)
        self.assertEqual(payload["metrics"]["delegation_policy_counts"], {"delegation-heavy-dogfood": 1})
        self.assertEqual(payload["metrics"]["work_package_source_counts"], {"scout_drafted": 1})
        self.assertEqual(payload["metrics"]["delegation_protocol_scout_draft_count"], 1)
        self.assertEqual(payload["metrics"]["delegation_protocol_scout_draft_accepted_count"], 1)
        self.assertNotIn("private-protocol-run", json.dumps(payload, ensure_ascii=False))
        self.assertNotIn("private-source", json.dumps(payload, ensure_ascii=False))

    def test_delegation_protocol_metrics_bucket_unknown_values_as_other(self):
        comparison_payload = protocol_comparison_payload()
        comparison_payload["rows"][0]["delegation_policy"] = "secret-project-alpha"
        comparison_payload["rows"][0]["work_package_source"] = "custom-source-alice"
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "protocol-comparison.json"
            path.write_text(json.dumps(comparison_payload), encoding="utf-8")
            payload = metrics_builder.build_metrics_bundle([path])

        validator.validate_payload(payload)
        dumped = json.dumps(payload, ensure_ascii=False)
        self.assertEqual(payload["metrics"]["delegation_policy_counts"], {"other": 1})
        self.assertEqual(payload["metrics"]["work_package_source_counts"], {"other": 1})
        self.assertNotIn("secret-project-alpha", dumped)
        self.assertNotIn("custom-source-alice", dumped)

    def test_validator_rejects_impossible_delegation_opportunity_counts(self):
        payload = metrics_builder.build_metrics_bundle([])
        payload["metrics"]["main_thread_delegation_opportunity_count"] = 1
        payload["metrics"]["delegation_fit_underdelegation_candidate_count"] = 1

        with self.assertRaisesRegex(validator.ContractError, "main_thread_delegation_opportunity_count"):
            validator.validate_payload(payload)

        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "main-heavy.jsonl"
            trace.write_text(MAIN_HEAVY_JSONL, encoding="utf-8")
            payload = metrics_builder.build_metrics_bundle([trace])

        payload["metrics"]["heavy_main_only_run_count"] = 0

        with self.assertRaisesRegex(validator.ContractError, "review_gate_missing_candidate_count"):
            validator.validate_payload(payload)

    def test_metrics_bundle_recommends_small_task_batching(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "delegated.jsonl"
            trace.write_text(TRACE_JSONL, encoding="utf-8")
            payload = metrics_builder.build_metrics_bundle([trace])

        self.assertEqual(payload["metrics"]["small_task_delegated_count"], 1)
        self.assertEqual(payload["metrics"]["delegation_fit_overdelegation_candidate_count"], 1)
        codes = {item["code"] for item in payload["recommendations"]}
        self.assertIn("small-task-delegation", codes)

    def test_metrics_bundle_reports_parallel_write_discipline_as_aggregate_only(self):
        comparison_payload = {
            "schema_version": "codex.trace.performance.compare.v1",
            "generated_at": "2026-07-07T00:00:00Z",
            "run_count": 1,
            "rows": [
                {
                    "id": "private-parallel-run",
                    "label": "private label",
                    "source": "private-source",
                    "duration_ms": 1,
                    "started_ms": None,
                    "ended_ms": None,
                    "event_count": 1,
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
                    "completed_closed_agent_count": 1,
                    "completed_open_agent_count": 0,
                    "orphaned_agent_count": 0,
                    "closed_unwaited_agent_count": 0,
                    "close_lagged_agent_count": 0,
                    "subagent_close_lag_count": 0,
                    "subagent_close_lag_total_ms": 0,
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
            comparison = pathlib.Path(tmp) / "comparison.json"
            comparison.write_text(json.dumps(comparison_payload, ensure_ascii=False), encoding="utf-8")
            payload = metrics_builder.build_metrics_bundle([comparison])

        validator.validate_payload(payload)
        self.assertEqual(payload["metrics"]["parallel_write_package_count"], 2)
        self.assertEqual(payload["metrics"]["write_conflict_count"], 1)
        self.assertEqual(payload["metrics"]["main_unplanned_edit_count"], 1)
        self.assertEqual(payload["metrics"]["review_after_parallel_write_rate"], 0.5)
        self.assertIn("parallel-write-discipline", {item["code"] for item in payload["recommendations"]})
        raw = json.dumps(payload, ensure_ascii=False)
        self.assertNotIn("private-parallel-run", raw)
        self.assertNotIn("private-source", raw)

    def test_empty_input_still_builds_valid_aggregate_bundle(self):
        payload = metrics_builder.build_metrics_bundle([], install_kind="source-checkout")

        validator.validate_payload(payload)
        self.assertEqual(payload["sample"]["run_count"], 0)
        self.assertEqual(payload["environment"]["install_kind"], "source-checkout")
        self.assertEqual(payload["recommendations"], [])

    def test_validator_accepts_legacy_v1_bundle_without_delegation_fit_metrics(self):
        payload = metrics_builder.build_metrics_bundle([])
        for key in [
            "delegation_fit_overdelegation_candidate_count",
            "delegation_fit_underdelegation_candidate_count",
            "main_thread_delegation_opportunity_count",
            "review_gate_missing_candidate_count",
            "scout_missing_candidate_count",
            "small_task_delegated_count",
            "heavy_main_only_run_count",
            "work_package_plan_count",
            "write_lease_count",
            "parallel_write_package_count",
            "write_conflict_count",
            "main_unplanned_edit_count",
            "review_after_parallel_write_count",
            "review_after_parallel_write_rate",
        ]:
            payload["metrics"].pop(key, None)

        validator.validate_payload(payload)

    def test_polluted_count_keys_do_not_escape_aggregate_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            comparison = pathlib.Path(tmp) / "comparison.json"
            comparison.write_text(
                json.dumps(
                    {
                        "schema_version": "codex.trace.performance.compare.v1",
                        "generated_at": "2026-07-07T00:00:00Z",
                        "run_count": 1,
                        "rows": [
                            {
                                "id": "private-row-id",
                                "label": "private label",
                                "source": "private-source",
                                "duration_ms": 1,
                                "started_ms": None,
                                "ended_ms": None,
                                "event_count": 1,
                                "turn_count": 1,
                                "coordination_mode": "private coordination text",
                                "actor_count": 1,
                                "subagent_count": 0,
                                "command_count": 0,
                                "completed_command_count": 0,
                                "idle_gap_count": 0,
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
                                "total_tokens": 0,
                                "input_tokens": 0,
                                "output_tokens": 0,
                                "cached_input_tokens": 0,
                                "cache_ratio": None,
                                "tokens_per_command": None,
                                "usage_state": "private usage text",
                                "lifecycle_state": "private lifecycle text",
                                "slow_path": None,
                                "flags": [{"code": "private flag code", "label": "Private", "severity": "warning", "evidence": "secret"}],
                            }
                        ],
                        "totals": {"flag_counts": {"private flag code": 1}},
                        "leaders": {},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            payload = metrics_builder.build_metrics_bundle([comparison])

        validator.validate_payload(payload)
        raw = json.dumps(payload, ensure_ascii=False)
        self.assertNotIn("private coordination text", raw)
        self.assertNotIn("private usage text", raw)
        self.assertNotIn("private lifecycle text", raw)
        self.assertNotIn("private flag code", raw)
        self.assertEqual(payload["metrics"]["coordination_mode_counts"], {"main-only": 1})
        self.assertEqual(payload["metrics"]["usage_state_counts"], {"unknown": 1})
        self.assertEqual(payload["metrics"]["lifecycle_state_counts"], {"unknown": 1})
        self.assertEqual(payload["metrics"]["flag_counts"], {})

    def test_validator_rejects_unknown_aggregate_count_keys(self):
        payload = metrics_builder.build_metrics_bundle([])
        payload["metrics"]["usage_state_counts"] = {"private usage text": 1}

        with self.assertRaisesRegex(validator.ContractError, "unknown aggregate key"):
            validator.validate_payload(payload)


if __name__ == "__main__":
    unittest.main()
