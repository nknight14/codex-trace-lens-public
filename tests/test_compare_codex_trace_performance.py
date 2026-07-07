import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

from codex_trace_lens.analysis import compare

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "compare_codex_trace_performance.py"


FAST_JSONL = """\
{"type":"thread.started","_captured_at":"2026-07-02T10:00:00Z"}
{"type":"item.started","item":{"id":"cmd_1","type":"command_execution","command":"node --check app.js","status":"in_progress"},"_captured_at":"2026-07-02T10:00:02Z"}
{"type":"item.completed","item":{"id":"cmd_1","type":"command_execution","command":"node --check app.js","exit_code":0,"status":"completed"},"_captured_at":"2026-07-02T10:00:05Z"}
{"type":"turn.completed","usage":{"input_tokens":500,"output_tokens":50},"_captured_at":"2026-07-02T10:00:08Z"}
"""

SLOW_JSONL = """\
{"type":"thread.started","_captured_at":"2026-07-02T11:00:00Z"}
{"type":"item.completed","item":{"id":"spawn_1","type":"collab_tool_call","tool":"spawn_agent","prompt":"请 review 本次改动。","receiver_thread_ids":["review"],"status":"completed"},"_captured_at":"2026-07-02T11:00:10Z"}
{"type":"item.completed","item":{"id":"wait_1","type":"collab_tool_call","tool":"wait","receiver_thread_ids":["review"],"status":"completed"},"_captured_at":"2026-07-02T11:00:40Z"}
{"type":"turn.completed","usage":{"input_tokens":1500,"output_tokens":300},"_captured_at":"2026-07-02T11:02:30Z"}
"""

SUBAGENT_DOMINANT_JSONL = """\
{"type":"thread.started","_captured_at":"2026-07-02T12:00:00Z"}
{"type":"item.completed","item":{"id":"spawn_1","type":"collab_tool_call","tool":"spawn_agent","prompt":"请 review 本次改动。","receiver_thread_ids":["review"],"status":"completed"},"_captured_at":"2026-07-02T12:00:10Z"}
{"type":"item.completed","item":{"id":"wait_1","type":"collab_tool_call","tool":"wait","receiver_thread_ids":["review"],"status":"completed"},"_captured_at":"2026-07-02T12:02:30Z"}
{"type":"item.completed","item":{"id":"close_1","type":"collab_tool_call","tool":"close_agent","receiver_thread_ids":["review"],"status":"completed"},"_captured_at":"2026-07-02T12:02:50Z"}
{"type":"turn.completed","usage":{"input_tokens":1500,"output_tokens":300},"_captured_at":"2026-07-02T12:03:00Z"}
"""

CLOSED_UNWAITED_JSONL = """\
{"type":"thread.started","_captured_at":"2026-07-02T12:30:00Z"}
{"type":"item.completed","item":{"id":"spawn_1","type":"collab_tool_call","tool":"spawn_agent","prompt":"请 review 本次改动。","receiver_thread_ids":["review"],"status":"completed"},"_captured_at":"2026-07-02T12:30:10Z"}
{"type":"item.completed","item":{"id":"close_1","type":"collab_tool_call","tool":"close_agent","receiver_thread_ids":["review"],"status":"completed"},"_captured_at":"2026-07-02T12:30:50Z"}
{"type":"turn.completed","usage":{"input_tokens":1500,"output_tokens":300},"_captured_at":"2026-07-02T12:31:00Z"}
"""

RUNNING_JSONL = """\
{"type":"thread.started","_captured_at":"2026-07-02T13:00:00Z"}
{"type":"item.completed","item":{"type":"agent_message","text":"still running"},"_captured_at":"2026-07-02T13:00:10Z"}
"""

MAIN_HEAVY_JSONL = """\
{"type":"thread.started","_captured_at":"2026-07-02T14:00:00Z"}
{"type":"turn.completed","usage":{"input_tokens":100000,"output_tokens":1},"_captured_at":"2026-07-02T14:03:00Z"}
"""

MAIN_HEAVY_REVIEWED_JSONL = """\
{"type":"thread.started","_captured_at":"2026-07-02T14:00:00Z"}
{"type":"item.completed","item":{"id":"spawn_1","type":"collab_tool_call","tool":"spawn_agent","prompt":"Review the result.","receiver_thread_ids":["review"],"status":"completed"},"_captured_at":"2026-07-02T14:00:10Z"}
{"type":"item.completed","item":{"id":"wait_1","type":"collab_tool_call","tool":"wait","receiver_thread_ids":["review"],"agents_states":{"review":{"status":"completed","message":"accept\\nNo issues."}},"status":"completed"},"_captured_at":"2026-07-02T14:00:20Z"}
{"type":"turn.completed","usage":{"input_tokens":100000,"output_tokens":1},"_captured_at":"2026-07-02T14:03:00Z"}
"""


class CompareCodexTracePerformanceTests(unittest.TestCase):
    def test_compare_mixes_jsonl_and_performance_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            fast = root / "fast.jsonl"
            slow = root / "slow.jsonl"
            slow_summary = root / "slow-performance.json"
            fast.write_text(FAST_JSONL, encoding="utf-8")
            slow.write_text(SLOW_JSONL, encoding="utf-8")
            slow_summary.write_text(
                json.dumps(compare.analyzer.summarize(slow), ensure_ascii=False),
                encoding="utf-8",
            )

            payload = compare.compare([fast, slow_summary])

        self.assertEqual(payload["schema_version"], compare.SCHEMA_VERSION)
        self.assertEqual(payload["run_count"], 2)
        self.assertEqual([row["id"] for row in payload["rows"]], ["fast", "slow"])
        self.assertEqual(payload["totals"]["total_tokens"], 2350)
        self.assertEqual(payload["totals"]["cached_input_tokens"], 0)
        self.assertEqual(payload["totals"]["completed_command_count"], 1)
        self.assertEqual(payload["totals"]["completed_open_agent_count"], 1)
        self.assertEqual(payload["totals"]["completed_closed_agent_count"], 0)
        self.assertEqual(payload["totals"]["orphaned_agent_count"], 0)
        self.assertEqual(payload["totals"]["tokens_per_command"], 2350)
        self.assertEqual(payload["totals"]["reported_usage_runs"], 2)
        self.assertEqual(payload["totals"]["flagged_runs"], 1)
        self.assertEqual(payload["totals"]["flag_counts"], {"completed-open": 1, "slow": 1, "small-task-delegated": 1})
        self.assertEqual(payload["rows"][0]["lifecycle_state"], "completed")
        self.assertEqual(payload["rows"][0]["coordination_mode"], "main-only")
        self.assertEqual(payload["rows"][1]["coordination_mode"], "critic-only")
        self.assertEqual(payload["leaders"]["longest_duration"]["id"], "slow")
        self.assertEqual(payload["leaders"]["longest_duration"]["label"], "slow")
        self.assertEqual(payload["leaders"]["most_tokens"]["value"], 1800)
        self.assertEqual(payload["rows"][1]["subagent_count"], 1)
        self.assertEqual(payload["rows"][1]["completed_open_agent_count"], 1)
        self.assertEqual(payload["rows"][1]["completed_closed_agent_count"], 0)
        self.assertEqual(payload["rows"][1]["max_concurrent_agents"], 1)
        self.assertEqual(payload["rows"][1]["parallel_efficiency"], 1.0)
        self.assertIsNone(payload["rows"][1]["tokens_per_command"])
        self.assertEqual(payload["rows"][1]["flags"][0]["code"], "slow")
        self.assertIn("duration_ms", payload["rows"][1]["flags"][0]["evidence"])
        self.assertIn("largest segment", payload["rows"][1]["flags"][0]["evidence"])
        self.assertEqual(payload["rows"][1]["slow_path"]["kind"], "idle_gap")

    def test_compare_reconsumes_comparison_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            fast = root / "fast.jsonl"
            slow = root / "slow.jsonl"
            comparison_json = root / "comparison.json"
            fast.write_text(FAST_JSONL, encoding="utf-8")
            slow.write_text(SLOW_JSONL, encoding="utf-8")
            first_payload = compare.compare([fast, slow])
            comparison_json.write_text(json.dumps(first_payload, ensure_ascii=False), encoding="utf-8")

            payload = compare.compare([comparison_json])

        self.assertEqual(payload["schema_version"], compare.SCHEMA_VERSION)
        self.assertEqual(payload["run_count"], 2)
        self.assertEqual([row["id"] for row in payload["rows"]], ["fast", "slow"])
        self.assertEqual(payload["totals"]["total_tokens"], 2350)
        self.assertEqual(payload["totals"]["flag_counts"], first_payload["totals"]["flag_counts"])
        self.assertEqual(payload["leaders"]["most_tokens"]["source"], first_payload["rows"][1]["source"])
        self.assertEqual(payload["rows"][1]["flags"][0]["code"], "slow")
        self.assertIn("duration_ms", payload["rows"][1]["flags"][0]["evidence"])
        self.assertEqual(payload["rows"][1]["flags"][0]["evidence"], first_payload["rows"][1]["flags"][0]["evidence"])
        self.assertEqual(payload["rows"][1]["slow_path"], first_payload["rows"][1]["slow_path"])
        self.assertEqual(payload["rows"][1]["max_concurrent_agents"], first_payload["rows"][1]["max_concurrent_agents"])
        self.assertEqual(payload["rows"][1]["parallel_efficiency"], first_payload["rows"][1]["parallel_efficiency"])
        self.assertEqual(payload["rows"][1]["coordination_mode"], first_payload["rows"][1]["coordination_mode"])
        self.assertEqual(payload["rows"][0]["tokens_per_command"], first_payload["rows"][0]["tokens_per_command"])

    def test_comparison_row_infers_multi_round_coordination_mode(self):
        payload = compare.compare([ROOT / "examples" / "demo-subagent-run.jsonl"])

        self.assertEqual(payload["rows"][0]["coordination_mode"], "multi-round")

    def test_closed_unwaited_agents_are_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "closed-unwaited.jsonl"
            path.write_text(CLOSED_UNWAITED_JSONL, encoding="utf-8")

            payload = compare.compare([path])

        row = payload["rows"][0]
        self.assertEqual(row["closed_unwaited_agent_count"], 1)
        self.assertIsNone(row["parallel_efficiency"])
        self.assertIn("closed-unwaited", {flag["code"] for flag in row["flags"]})
        self.assertEqual(payload["totals"]["flag_counts"]["closed-unwaited"], 1)

    def test_subagent_slow_path_preserves_phase_detail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            trace = root / "subagent.jsonl"
            trace.write_text(SUBAGENT_DOMINANT_JSONL, encoding="utf-8")

            payload = compare.compare([trace])

        self.assertEqual(payload["rows"][0]["slow_path"]["kind"], "subagent")
        self.assertIn("run 02:20", payload["rows"][0]["slow_path"]["detail"])
        self.assertIn("completed closed", payload["rows"][0]["slow_path"]["detail"])
        self.assertIn("close lag 00:20", payload["rows"][0]["slow_path"]["detail"])

    def test_compare_flags_static_stale_running_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            trace = root / "running.jsonl"
            trace.write_text(RUNNING_JSONL, encoding="utf-8")
            now_ms = compare.analyzer.parse_time_ms("2026-07-02T13:05:00Z")

            payload = compare.compare([trace], stale_after_ms=120_000, now_ms=now_ms)

        row = payload["rows"][0]
        self.assertEqual(row["lifecycle_state"], "stale")
        self.assertEqual(row["stale_after_ms"], 120_000)
        self.assertEqual(row["flags"][0]["code"], "stale")
        self.assertIn("stale_after_ms", row["flags"][0]["evidence"])

    def test_main_thread_review_gate_candidate_is_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = pathlib.Path(tmp) / "main-heavy.jsonl"
            trace.write_text(MAIN_HEAVY_JSONL, encoding="utf-8")

            payload = compare.compare([trace])

        row = payload["rows"][0]
        codes = {flag["code"] for flag in row["flags"]}
        self.assertIn("review-gate-missing-candidate", codes)
        self.assertEqual(payload["totals"]["flag_counts"]["review-gate-missing-candidate"], 1)

    def test_review_gate_candidate_skips_delegated_or_reviewed_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            reviewed = root / "main-heavy-reviewed.jsonl"
            delegated = root / "subagent-heavy.jsonl"
            reviewed.write_text(MAIN_HEAVY_REVIEWED_JSONL, encoding="utf-8")
            delegated.write_text(SUBAGENT_DOMINANT_JSONL.replace("1500", "100000", 1), encoding="utf-8")

            payload = compare.compare([reviewed, delegated])

        for row in payload["rows"]:
            self.assertNotIn("review-gate-missing-candidate", {flag["code"] for flag in row["flags"]})
        self.assertNotIn("review-gate-missing-candidate", payload["totals"]["flag_counts"])

    def test_delegation_fit_candidate_flags_cover_small_and_scout_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            delegated = root / "delegated.jsonl"
            comparison_json = root / "comparison.json"
            delegated.write_text(SUBAGENT_DOMINANT_JSONL, encoding="utf-8")
            payload = compare.compare([delegated])
            payload["rows"].append(
                {
                    **payload["rows"][0],
                    "id": "main-read-heavy",
                    "label": "main-read-heavy",
                    "source": "main-read-heavy",
                    "duration_ms": 1000,
                    "event_count": 5,
                    "turn_count": 1,
                    "coordination_mode": "main-only",
                    "subagent_count": 0,
                    "completed_command_count": 0,
                    "file_touch_count": 4,
                    "total_tokens": 10,
                    "input_tokens": 9,
                    "output_tokens": 1,
                    "flags": [],
                }
            )
            comparison_json.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

            rebuilt = compare.compare([comparison_json])

        by_id = {row["id"]: {flag["code"] for flag in row["flags"]} for row in rebuilt["rows"]}
        self.assertIn("small-task-delegated", by_id["delegated"])
        self.assertIn("scout-missing-candidate", by_id["main-read-heavy"])

    def test_planner_artifact_parallel_write_metrics_reach_comparison_rows(self):
        planner_artifact = {
            "schema_version": "codex.trace.planner_artifact.v1",
            "generated_at": "2026-07-02T10:00:02Z",
            "matrix_version": "2026-07",
            "source": {
                "project": "<repo>",
                "thread_id": "thread-main",
                "turn_id": "turn-1",
                "origin": "planner",
            },
            "declared": {
                "source_layer": "declared",
                "summary": "Split a refactor into leased packages.",
                "planner_role": "planner",
                "scheduler_profile": "balanced",
                "work_packages": [
                    {
                        "id": "wp-a",
                        "title": "Patch module A.",
                        "kind": "execute",
                        "owner_hint": "mech-executor",
                        "allowed_paths": ["a.py"],
                        "forbidden_paths": ["b.py"],
                        "depends_on": [],
                        "risk": "medium",
                        "dod": ["Test A passes."],
                        "verification": ["python -m unittest tests.test_a"],
                        "stop_conditions": ["Stop on repeated failure."],
                    },
                    {
                        "id": "wp-review",
                        "title": "Review the diff.",
                        "kind": "review",
                        "owner_hint": "reviewer",
                        "allowed_paths": [],
                        "depends_on": ["wp-a"],
                        "risk": "medium",
                        "dod": ["Return accept/fix-required/reject."],
                        "verification": [],
                        "stop_conditions": ["Stop if no diff is available."],
                    },
                ],
                "write_leases": [
                    {"package_id": "wp-a", "owner": "mech-executor", "paths": ["a.py"], "forbidden_paths": ["b.py"]},
                    {"package_id": "wp-review", "owner": "reviewer", "paths": ["review"]},
                ],
                "parallel_write": {
                    "work_package_plan_count": 2,
                    "write_lease_count": 2,
                    "parallel_write_package_count": 1,
                    "write_conflict_count": 0,
                    "main_unplanned_edit_count": 0,
                    "review_after_parallel_write_count": 1,
                },
                "waves": [{"id": "wave-1", "profile": "balanced", "work_packages": ["wp-a", "wp-review"]}],
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "planner.jsonl"
            path.write_text(
                "\n".join(
                    [
                        json.dumps({"type": "thread.started", "_captured_at": "2026-07-02T10:00:00Z"}),
                        json.dumps({"timestamp": "2026-07-02T10:00:02Z", "type": "planner_artifact", "payload": planner_artifact}),
                        json.dumps({"type": "turn.completed", "usage": {"input_tokens": 10, "output_tokens": 2}, "_captured_at": "2026-07-02T10:00:04Z"}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            payload = compare.compare([path])

        row = payload["rows"][0]
        self.assertEqual(row["work_package_plan_count"], 2)
        self.assertEqual(row["write_lease_count"], 2)
        self.assertEqual(row["parallel_write_package_count"], 1)
        self.assertEqual(row["review_after_parallel_write_count"], 1)
        self.assertEqual(payload["totals"]["work_package_plan_count"], 2)
        self.assertEqual(payload["totals"]["parallel_write_package_count"], 1)

    def test_compare_rejects_unknown_json_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            trends = root / "trends.json"
            trends.write_text(
                json.dumps({"schema_version": "codex.trace.performance.trends.v1", "snapshots": []}),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "unsupported JSON schema"):
                compare.compare([trends])

            completed = subprocess.run(
                [sys.executable, str(SCRIPT), str(trends)],
                capture_output=True,
                encoding="utf-8",
                text=True,
            )

        self.assertEqual(completed.returncode, 2)
        self.assertIn("unsupported JSON schema", completed.stderr)

    def test_render_table_is_compact_and_stable(self):
        payload = {
            "rows": [
                {
                    "id": "fast",
                    "duration_ms": 8000,
                    "total_tokens": 550,
                    "tokens_per_command": 550,
                    "subagent_count": 0,
                    "command_count": 1,
                    "completed_command_count": 1,
                    "usage_state": "reported",
                    "slow_path": {"kind": "idle_gap", "label": "A -> B", "detail": "gap", "duration_ms": 5000},
                    "flags": [{"code": "slow", "label": "Slow", "severity": "warning", "evidence": "duration_ms 8000 >= 120000"}],
                }
            ]
        }

        table = compare.render_table(payload)

        self.assertIn("run\tduration_ms\ttokens\ttokens_per_command\tsubagents\tcommands\tusage\tflags", table)
        self.assertIn("fast\t8000\t550\t550\t0\t1\treported\tslow", table)


if __name__ == "__main__":
    unittest.main()
