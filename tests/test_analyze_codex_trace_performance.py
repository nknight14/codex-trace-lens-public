import json
import pathlib
import tempfile
import unittest

from codex_trace_lens.analysis import performance as analyze

ROOT = pathlib.Path(__file__).resolve().parents[1]


SAMPLE_JSONL = """\
{"type":"thread.started","thread_id":"main","_captured_at":"2026-07-02T10:00:00Z"}
{"type":"item.completed","item":{"id":"spawn_1","type":"collab_tool_call","tool":"spawn_agent","prompt":"目标：只读检查 repo，找出最佳插入点。","receiver_thread_ids":["exp"],"status":"completed"},"_captured_at":"2026-07-02T10:00:10Z"}
{"type":"item.completed","item":{"id":"wait_1","type":"collab_tool_call","tool":"wait","receiver_thread_ids":["exp"],"status":"completed"},"_captured_at":"2026-07-02T10:00:20Z"}
{"type":"item.started","item":{"id":"cmd_1","type":"command_execution","command":"python -m unittest","status":"in_progress"},"_captured_at":"2026-07-02T10:00:30Z"}
{"type":"item.completed","item":{"id":"cmd_1","type":"command_execution","command":"python -m unittest","exit_code":0,"status":"completed"},"_captured_at":"2026-07-02T10:00:45Z"}
{"type":"item.completed","item":{"id":"close_1","type":"collab_tool_call","tool":"close_agent","receiver_thread_ids":["exp"],"status":"completed"},"_captured_at":"2026-07-02T10:01:00Z"}
{"type":"turn.completed","usage":{"input_tokens":1000,"cached_input_tokens":100,"output_tokens":50},"_captured_at":"2026-07-02T10:01:05Z"}
"""


class AnalyzeCodexTracePerformanceTests(unittest.TestCase):
    def test_summarize_reports_duration_actor_subagent_and_command_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "sample.jsonl"
            path.write_text(SAMPLE_JSONL, encoding="utf-8")

            summary = analyze.summarize(path)

        self.assertEqual(summary["duration_ms"], 65000)
        self.assertEqual(summary["schema_version"], analyze.SCHEMA_VERSION)
        self.assertEqual(summary["run"]["event_count"], 7)
        self.assertEqual(summary["run"]["turn_count"], 1)
        self.assertEqual(summary["run"]["duration_ms"], 65000)
        self.assertEqual(summary["run"]["usage_state"], "reported")
        self.assertEqual(summary["run"]["lifecycle_state"], "completed")
        self.assertEqual(summary["lifecycle_state"], "completed")
        self.assertEqual(summary["metrics"]["duration_ms"], 65000)
        self.assertEqual(summary["metrics"]["actor_count"], 3)
        self.assertEqual(summary["metrics"]["subagent_count"], 1)
        self.assertEqual(summary["metrics"]["command_count"], 1)
        self.assertEqual(summary["metrics"]["completed_command_count"], 1)
        self.assertEqual(summary["metrics"]["total_tokens"], 1050)
        self.assertEqual(summary["metrics"]["cache_ratio"], 0.1)
        self.assertEqual(summary["metrics"]["tokens_per_command"], 1050)
        self.assertEqual(summary["metrics"]["max_concurrent_agents"], 1)
        self.assertEqual(summary["metrics"]["parallel_efficiency"], 1.0)
        self.assertEqual(summary["metrics"]["main_wait_blocked_ms"], 0)
        self.assertEqual(summary["usage_telemetry"]["state"], "reported")
        self.assertEqual(summary["usage_telemetry"]["usage_event_count"], 1)
        self.assertEqual(summary["usage_telemetry"]["aggregation"], "sum_usage_objects")
        self.assertEqual(summary["usage"]["input_tokens"], 1000)
        self.assertEqual(summary["subagents"][0]["role"], "explorer")
        self.assertEqual(summary["subagents"][0]["duration_ms"], 50000)
        self.assertEqual(summary["subagents"][0]["run_ms"], 10000)
        self.assertEqual(summary["subagents"][0]["close_lag_ms"], 40000)
        self.assertEqual(summary["subagents"][0]["lifecycle_state"], "completed_closed")
        self.assertEqual(summary["metrics"]["completed_closed_agent_count"], 1)
        self.assertEqual(summary["metrics"]["completed_open_agent_count"], 0)
        self.assertEqual(summary["metrics"]["orphaned_agent_count"], 0)
        self.assertEqual(summary["metrics"]["subagent_close_lag_total_ms"], 40000)
        self.assertEqual(summary["commands"][0]["duration_ms"], 15000)
        self.assertIn("explorer", {actor["actor"] for actor in summary["actors"]})
        self.assertTrue(summary["idle_gaps"])

    def test_usage_telemetry_reports_pending_and_missing(self):
        pending_events = [
            {"type": "thread.started"},
            {"type": "item.completed", "item": {"type": "agent_message", "text": "still running"}},
        ]
        missing_events = [
            {"type": "thread.started"},
            {"type": "turn.completed"},
        ]

        pending = analyze.usage_telemetry(pending_events, {})
        missing = analyze.usage_telemetry(missing_events, {})

        self.assertEqual(pending["state"], "pending")
        self.assertIn("No usage object", pending["detail"])
        self.assertEqual(missing["state"], "missing")
        self.assertIn("terminal event", missing["detail"])

    def test_planner_artifact_feeds_parallel_write_metrics(self):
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
                "summary": "Split a refactor into two writable packages.",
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
        lines = [
            {"type": "thread.started", "_captured_at": "2026-07-02T10:00:00Z"},
            {"timestamp": "2026-07-02T10:00:02Z", "type": "planner_artifact", "payload": planner_artifact},
            {"type": "turn.completed", "usage": {"input_tokens": 10, "output_tokens": 2}, "_captured_at": "2026-07-02T10:00:04Z"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "planner.jsonl"
            path.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")

            summary = analyze.summarize(path)

        metrics = summary["metrics"]
        self.assertEqual(metrics["work_package_plan_count"], 2)
        self.assertEqual(metrics["write_lease_count"], 2)
        self.assertEqual(metrics["parallel_write_package_count"], 1)
        self.assertEqual(metrics["write_conflict_count"], 0)
        self.assertEqual(metrics["main_unplanned_edit_count"], 0)
        self.assertEqual(metrics["review_after_parallel_write_count"], 1)

    def test_lifecycle_state_reports_static_run_state(self):
        self.assertEqual(analyze.lifecycle_state([]), "waiting")
        self.assertEqual(analyze.lifecycle_state([{"type": "thread.started"}]), "waiting")
        self.assertEqual(analyze.lifecycle_state([{"type": "thread.started", "_captured_at": "2026-07-02T10:00:00Z"}]), "running")
        self.assertEqual(analyze.lifecycle_state([{"type": "item.failed"}]), "failed")
        self.assertEqual(analyze.lifecycle_state([{"type": "turn.completed"}]), "completed")

    def test_command_durations_include_pending_commands_without_id_collision(self):
        events = [
            {
                "type": "item.started",
                "_line_number": 1,
                "_captured_at": "2026-07-02T10:00:00Z",
                "item": {"type": "command_execution", "command": "pytest -q", "status": "in_progress"},
            },
            {
                "type": "item.started",
                "_line_number": 2,
                "_captured_at": "2026-07-02T10:00:05Z",
                "item": {"type": "command_execution", "status": "in_progress"},
            },
            {"type": "item.completed", "_captured_at": "2026-07-02T10:00:20Z", "item": {"type": "agent_message", "text": "still running"}},
        ]

        commands = analyze.command_durations(events)

        self.assertEqual(len(commands), 2)
        self.assertEqual({command["id"] for command in commands}, {"pytest -q", "cmd-2"})
        self.assertTrue(all(command["pending"] for command in commands))
        self.assertEqual(commands[0]["duration_ms"], 20000)
        self.assertEqual(commands[1]["duration_ms"], 15000)

    def test_batch_wait_does_not_complete_every_receiver(self):
        events = [
            {
                "type": "item.completed",
                "_captured_at": "2026-07-02T10:00:00Z",
                "item": {"type": "collab_tool_call", "tool": "spawn_agent", "receiver_thread_ids": ["a"], "status": "completed"},
            },
            {
                "type": "item.completed",
                "_captured_at": "2026-07-02T10:00:05Z",
                "item": {"type": "collab_tool_call", "tool": "spawn_agent", "receiver_thread_ids": ["b"], "status": "completed"},
            },
            {
                "type": "item.started",
                "_captured_at": "2026-07-02T10:00:10Z",
                "item": {"type": "collab_tool_call", "tool": "wait", "receiver_thread_ids": ["a", "b"], "status": "in_progress"},
            },
            {
                "type": "item.completed",
                "_captured_at": "2026-07-02T10:00:20Z",
                "item": {
                    "type": "collab_tool_call",
                    "tool": "wait",
                    "receiver_thread_ids": ["a"],
                    "agents_states": {"a": {"status": "completed", "message": "done"}},
                    "status": "completed",
                },
            },
        ]

        spans = {span["thread_id"]: span for span in analyze.subagent_spans(events, {})}

        self.assertEqual(spans["a"]["run_ms"], 20000)
        self.assertIsNone(spans["b"]["run_ms"])
        self.assertEqual(spans["a"]["wait_scope"], "batch")
        self.assertEqual(spans["b"]["wait_scope"], "batch")
        self.assertEqual(spans["a"]["lifecycle_state"], "completed_open")
        self.assertEqual(spans["b"]["lifecycle_state"], "orphaned")

    def test_subagent_lifecycle_metrics_count_open_and_orphaned_agents(self):
        events = [
            {
                "type": "item.completed",
                "_captured_at": "2026-07-02T10:00:00Z",
                "item": {"type": "collab_tool_call", "tool": "spawn_agent", "receiver_thread_ids": ["open"], "status": "completed"},
            },
            {
                "type": "item.completed",
                "_captured_at": "2026-07-02T10:00:05Z",
                "item": {"type": "collab_tool_call", "tool": "wait", "receiver_thread_ids": ["open"], "status": "completed"},
            },
            {
                "type": "item.completed",
                "_captured_at": "2026-07-02T10:00:10Z",
                "item": {"type": "collab_tool_call", "tool": "spawn_agent", "receiver_thread_ids": ["orphan"], "status": "completed"},
            },
        ]

        subagents = analyze.subagent_spans(events, {})
        metrics = analyze.subagent_lifecycle_metrics(subagents)

        self.assertEqual({item["thread_id"]: item["lifecycle_state"] for item in subagents}, {"open": "completed_open", "orphan": "orphaned"})
        self.assertEqual(metrics["completed_open_agent_count"], 1)
        self.assertEqual(metrics["orphaned_agent_count"], 1)
        self.assertEqual(metrics["completed_closed_agent_count"], 0)

    def test_closed_unwaited_agent_does_not_count_as_parallel_runtime(self):
        events = [
            {
                "type": "item.completed",
                "_captured_at": "2026-07-02T10:00:00Z",
                "item": {"type": "collab_tool_call", "tool": "spawn_agent", "receiver_thread_ids": ["review"], "status": "completed"},
            },
            {
                "type": "item.completed",
                "_captured_at": "2026-07-02T10:00:30Z",
                "item": {"type": "collab_tool_call", "tool": "close_agent", "receiver_thread_ids": ["review"], "status": "completed"},
            },
        ]

        subagents = analyze.subagent_spans(events, {})
        metrics = analyze.performance_metrics(None, {}, [], subagents, [], [], events)

        self.assertEqual(subagents[0]["lifecycle_state"], "closed_unwaited")
        self.assertEqual(subagents[0]["duration_ms"], 30000)
        self.assertIsNone(subagents[0]["run_ms"])
        self.assertEqual(metrics["closed_unwaited_agent_count"], 1)
        self.assertEqual(metrics["max_concurrent_agents"], 0)
        self.assertIsNone(metrics["parallel_efficiency"])

    def test_close_only_reviewer_does_not_create_quality_outcome(self):
        events = [
            {
                "type": "item.completed",
                "_captured_at": "2026-07-02T10:00:00Z",
                "item": {
                    "type": "collab_tool_call",
                    "tool": "spawn_agent",
                    "prompt": "请 review 本次改动。",
                    "receiver_thread_ids": ["review"],
                    "status": "completed",
                },
            },
            {
                "type": "item.completed",
                "_captured_at": "2026-07-02T10:00:30Z",
                "item": {"type": "collab_tool_call", "tool": "close_agent", "receiver_thread_ids": ["review"], "status": "completed"},
            },
        ]
        roles = analyze.trace.collab_thread_roles(events)

        metrics = analyze.delegation_quality_metrics(events, roles)
        subagents = analyze.subagent_spans(events, roles)
        lifecycle = analyze.subagent_lifecycle_metrics(subagents)

        self.assertEqual(metrics["reviewer_outcome_count"], 0)
        self.assertEqual(metrics["delegated_verification_count"], 0)
        self.assertEqual(subagents[0]["lifecycle_state"], "closed_unwaited")
        self.assertEqual(lifecycle["closed_unwaited_agent_count"], 1)

    def test_verification_marker_overrides_loose_message_heuristics(self):
        self.assertEqual(analyze.delegated_verification_from_message("Tests failed earlier.\nVERIFICATION: PASS - python -m unittest"), "pass")
        self.assertEqual(analyze.delegated_verification_from_message("Quality gate passed earlier.\nVERIFICATION: FAIL - missing fixture"), "fail")

    def test_verification_marker_uses_final_marker_when_repeated(self):
        message = "VERIFICATION: PASS - old run\nnotes\nVERIFICATION: FAIL - final run failed"
        self.assertEqual(analyze.delegated_verification_from_message(message), "fail")

    def test_delegation_quality_metrics_uses_final_verification_marker(self):
        events = [
            {
                "type": "item.completed",
                "_captured_at": "2026-07-02T10:00:00Z",
                "item": {
                    "type": "collab_tool_call",
                    "tool": "spawn_agent",
                    "prompt": "Definition of Done 明确，做最小修改。",
                    "receiver_thread_ids": ["mech"],
                    "status": "completed",
                },
            },
            {
                "type": "item.completed",
                "_captured_at": "2026-07-02T10:00:20Z",
                "item": {
                    "type": "collab_tool_call",
                    "tool": "wait",
                    "receiver_thread_ids": ["mech"],
                    "agents_states": {
                        "mech": {
                            "status": "completed",
                            "message": "VERIFICATION: PASS - old run\nnotes\nVERIFICATION: FAIL - final run failed",
                        },
                    },
                    "status": "completed",
                },
            },
        ]
        roles = analyze.trace.collab_thread_roles(events)

        metrics = analyze.delegation_quality_metrics(events, roles)

        self.assertEqual(metrics["delegated_verification_count"], 1)
        self.assertEqual(metrics["delegated_verification_fail_count"], 1)
        self.assertEqual(metrics["delegated_verification_pass_count"], 0)

    def test_delegation_quality_metrics_extract_reviewer_and_verification_results(self):
        events = [
            {
                "type": "item.completed",
                "_captured_at": "2026-07-02T10:00:00Z",
                "item": {"type": "collab_tool_call", "tool": "spawn_agent", "prompt": "请 review 本次改动。", "receiver_thread_ids": ["review"], "status": "completed"},
            },
            {
                "type": "item.completed",
                "_captured_at": "2026-07-02T10:00:05Z",
                "item": {"type": "collab_tool_call", "tool": "spawn_agent", "prompt": "Definition of Done 明确，做最小修改。", "receiver_thread_ids": ["mech"], "status": "completed"},
            },
            {
                "type": "item.completed",
                "_captured_at": "2026-07-02T10:00:20Z",
                "item": {
                    "type": "collab_tool_call",
                    "tool": "wait",
                    "receiver_thread_ids": ["review"],
                    "agents_states": {"review": {"status": "completed", "message": "fix-required\n\n- Missing focused test."}},
                    "status": "completed",
                },
            },
            {
                "type": "item.completed",
                "_captured_at": "2026-07-02T10:00:30Z",
                "item": {
                    "type": "collab_tool_call",
                    "tool": "wait",
                    "receiver_thread_ids": ["mech"],
                    "agents_states": {"mech": {"status": "completed", "message": "Patch applied; validation passed."}},
                    "status": "completed",
                },
            },
        ]
        roles = analyze.trace.collab_thread_roles(events)

        metrics = analyze.delegation_quality_metrics(events, roles)

        self.assertEqual(metrics["reviewer_outcome_count"], 1)
        self.assertEqual(metrics["reviewer_fix_required_count"], 1)
        self.assertEqual(metrics["reviewer_accept_count"], 0)
        self.assertEqual(metrics["delegated_verification_count"], 2)
        self.assertEqual(metrics["delegated_verification_pass_count"], 1)
        self.assertEqual(metrics["delegated_verification_unknown_count"], 1)

    def test_desktop_multi_agent_function_calls_feed_delegation_metrics(self):
        rows = [
            {
                "timestamp": "2026-07-02T10:00:00Z",
                "type": "response_item",
                "payload": {
                    "type": "function_call",
                    "namespace": "multi_agent_v1",
                    "name": "spawn_agent",
                    "call_id": "spawn-call",
                    "arguments": json.dumps({"agent_type": "reviewer", "items": [{"type": "text", "text": "Review the diff."}]}),
                },
            },
            {
                "timestamp": "2026-07-02T10:00:01Z",
                "type": "response_item",
                "payload": {
                    "type": "function_call_output",
                    "call_id": "spawn-call",
                    "output": json.dumps({"agent_id": "agent-review"}),
                },
            },
            {
                "timestamp": "2026-07-02T10:00:10Z",
                "type": "response_item",
                "payload": {
                    "type": "function_call",
                    "namespace": "multi_agent_v1",
                    "name": "wait_agent",
                    "call_id": "wait-call",
                    "arguments": json.dumps({"targets": ["agent-review"], "timeout_ms": 60000}),
                },
            },
            {
                "timestamp": "2026-07-02T10:00:20Z",
                "type": "response_item",
                "payload": {
                    "type": "function_call_output",
                    "call_id": "wait-call",
                    "output": json.dumps({"status": {"agent-review": {"completed": "fix-required\n\n- Missing test."}}, "timed_out": False}),
                },
            },
            {"type": "turn.completed", "usage": {"input_tokens": 20, "output_tokens": 5}, "_captured_at": "2026-07-02T10:00:25Z"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "desktop.jsonl"
            path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")

            summary = analyze.summarize(path)

        self.assertEqual(summary["metrics"]["subagent_count"], 1)
        self.assertEqual(summary["subagents"][0]["thread_id"], "agent-review")
        self.assertEqual(summary["subagents"][0]["role"], "reviewer")
        self.assertEqual(summary["metrics"]["reviewer_outcome_count"], 1)
        self.assertEqual(summary["metrics"]["reviewer_fix_required_count"], 1)
        self.assertEqual(summary["metrics"]["delegated_verification_unknown_count"], 1)

    def test_desktop_close_completed_previous_status_counts_completed_closed(self):
        rows = [
            {
                "timestamp": "2026-07-02T10:00:00Z",
                "type": "response_item",
                "payload": {
                    "type": "function_call",
                    "namespace": "multi_agent_v1",
                    "name": "spawn_agent",
                    "call_id": "spawn-call",
                    "arguments": json.dumps({"agent_type": "reviewer"}),
                },
            },
            {
                "timestamp": "2026-07-02T10:00:01Z",
                "type": "response_item",
                "payload": {"type": "function_call_output", "call_id": "spawn-call", "output": json.dumps({"agent_id": "agent-review"})},
            },
            {
                "timestamp": "2026-07-02T10:00:10Z",
                "type": "response_item",
                "payload": {
                    "type": "function_call",
                    "namespace": "multi_agent_v1",
                    "name": "close_agent",
                    "call_id": "close-call",
                    "arguments": json.dumps({"target": "agent-review"}),
                },
            },
            {
                "timestamp": "2026-07-02T10:00:11Z",
                "type": "response_item",
                "payload": {
                    "type": "function_call_output",
                    "call_id": "close-call",
                    "output": json.dumps({"previous_status": {"completed": "accept"}}),
                },
            },
        ]

        events = analyze.with_desktop_multi_agent_events(rows)
        roles = analyze.trace.collab_thread_roles(events)
        subagents = analyze.subagent_spans(events, roles)
        lifecycle = analyze.subagent_lifecycle_metrics(subagents)

        self.assertEqual(subagents[0]["lifecycle_state"], "completed_closed")
        self.assertEqual(lifecycle["completed_closed_agent_count"], 1)
        self.assertEqual(lifecycle["closed_unwaited_agent_count"], 0)

    def test_desktop_close_running_previous_status_counts_closed_unwaited(self):
        rows = [
            {
                "timestamp": "2026-07-02T10:00:00Z",
                "type": "response_item",
                "payload": {
                    "type": "function_call",
                    "namespace": "multi_agent_v1",
                    "name": "spawn_agent",
                    "call_id": "spawn-call",
                    "arguments": json.dumps({"agent_type": "reviewer"}),
                },
            },
            {
                "timestamp": "2026-07-02T10:00:01Z",
                "type": "response_item",
                "payload": {"type": "function_call_output", "call_id": "spawn-call", "output": json.dumps({"agent_id": "agent-review"})},
            },
            {
                "timestamp": "2026-07-02T10:00:10Z",
                "type": "response_item",
                "payload": {
                    "type": "function_call",
                    "namespace": "multi_agent_v1",
                    "name": "close_agent",
                    "call_id": "close-call",
                    "arguments": json.dumps({"target": "agent-review"}),
                },
            },
            {
                "timestamp": "2026-07-02T10:00:11Z",
                "type": "response_item",
                "payload": {
                    "type": "function_call_output",
                    "call_id": "close-call",
                    "output": json.dumps({"previous_status": "running"}),
                },
            },
        ]

        events = analyze.with_desktop_multi_agent_events(rows)
        roles = analyze.trace.collab_thread_roles(events)
        subagents = analyze.subagent_spans(events, roles)
        lifecycle = analyze.subagent_lifecycle_metrics(subagents)

        self.assertEqual(subagents[0]["lifecycle_state"], "closed_unwaited")
        self.assertEqual(lifecycle["completed_closed_agent_count"], 0)
        self.assertEqual(lifecycle["closed_unwaited_agent_count"], 1)


if __name__ == "__main__":
    unittest.main()
