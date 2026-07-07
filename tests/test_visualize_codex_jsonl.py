import pathlib
import tempfile
import unittest

from codex_trace_lens.analysis import trace_report as visualize

ROOT = pathlib.Path(__file__).resolve().parents[1]


SAMPLE_JSONL = """\
{"type":"thread.started","thread_id":"thread-main"}
{"type":"turn.started"}
{"type":"SubagentStart","subagent_type":"explorer","thread_id":"thread-exp"}
{"type":"item.started","item":{"id":"item_1","type":"command_execution","command":"rg subagent","status":"in_progress"}}
{"type":"item.completed","item":{"id":"item_1","type":"command_execution","command":"rg subagent","status":"completed"}}
{"type":"SubagentStop","subagent_type":"explorer","thread_id":"thread-exp"}
{"type":"turn.completed","usage":{"input_tokens":100,"cached_input_tokens":25,"output_tokens":12,"reasoning_output_tokens":3}}
"""

COLLAB_JSONL = """\
{"type":"thread.started","thread_id":"thread-main"}
{"type":"item.completed","item":{"id":"spawn_1","type":"collab_tool_call","tool":"spawn_agent","prompt":"目标：只读检查 repo，找出最佳插入点。","receiver_thread_ids":["thread-exp"],"status":"completed"}}
{"type":"item.completed","item":{"id":"wait_1","type":"collab_tool_call","tool":"wait","receiver_thread_ids":["thread-exp"],"status":"completed"}}
{"type":"item.completed","item":{"id":"spawn_2","type":"collab_tool_call","tool":"spawn_agent","prompt":"任务：做最小 docs-only edit；Definition of Done 明确。","receiver_thread_ids":["thread-mech"],"status":"completed"}}
{"type":"item.completed","item":{"id":"spawn_3","type":"collab_tool_call","tool":"spawn_agent","prompt":"请 review 本次 docs-only 改动。","receiver_thread_ids":["thread-review"],"status":"completed"}}
{"type":"turn.completed","usage":{"input_tokens":1000,"output_tokens":50}}
"""


class VisualizeCodexJsonlTests(unittest.TestCase):
    def test_load_events_preserves_valid_objects(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "run.jsonl"
            path.write_text(SAMPLE_JSONL, encoding="utf-8")
            events = visualize.load_events(path)

        self.assertEqual(len(events), 7)
        self.assertEqual(events[0]["_line_number"], 1)
        self.assertEqual(visualize.token_usage(events)["input_tokens"], 100)

    def test_report_contains_subagent_actor_usage_and_mermaid(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "run.jsonl"
            path.write_text(SAMPLE_JSONL, encoding="utf-8")
            events = visualize.load_events(path)

        report = visualize.build_report(events, path, max_events=20)

        self.assertIn("# Codex Run Trace", report)
        self.assertIn("explorer", report)
        self.assertIn("input_tokens", report)
        self.assertIn("command_execution", report)
        self.assertIn("```mermaid", report)

    def test_invalid_json_becomes_parse_error_event(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "bad.jsonl"
            path.write_text('{"type":"ok"}\nnot-json\n', encoding="utf-8")
            events = visualize.load_events(path)

        self.assertEqual(visualize.event_type(events[1]), "parse_error")

    def test_collab_tool_calls_are_reported_as_subagent_actors(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "collab.jsonl"
            path.write_text(COLLAB_JSONL, encoding="utf-8")
            events = visualize.load_events(path)

        report = visualize.build_report(events, path, max_events=20)

        self.assertIn("| explorer |", report)
        self.assertIn("| mech-executor |", report)
        self.assertIn("| reviewer |", report)
        self.assertIn("Agent wait explorer", report)
        self.assertIn("reviewer: item.completed: Agent spawn reviewer", report)

    def test_virtual_role_declaration_is_inferred_from_prompt(self):
        payload = """\
{"type":"thread.started","thread_id":"thread-main"}
{"type":"item.completed","item":{"id":"spawn_1","type":"collab_tool_call","tool":"spawn_agent","prompt":"role: analyst\\nCompute summaries and metric hypotheses for the scorecard sample.","receiver_thread_ids":["thread-analyst"],"status":"completed"}}
{"type":"turn.completed","usage":{"input_tokens":1000,"output_tokens":50}}
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "virtual-role.jsonl"
            path.write_text(payload, encoding="utf-8")
            events = visualize.load_events(path)

        report = visualize.build_report(events, path, max_events=20)

        self.assertIn("| analyst |", report)
        self.assertIn("analyst: item.completed: Agent spawn analyst", report)

    def test_virtual_role_inference_requires_explicit_role_line(self):
        payload = """\
{"type":"thread.started","thread_id":"thread-main"}
{"type":"item.completed","item":{"id":"spawn_1","type":"collab_tool_call","tool":"spawn_agent","prompt":"Use the word editor in the report title only. Mention an analyst summary as plain prose.","receiver_thread_ids":["thread-generic"],"status":"completed"}}
{"type":"turn.completed","usage":{"input_tokens":1000,"output_tokens":50}}
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "plain-role-words.jsonl"
            path.write_text(payload, encoding="utf-8")
            events = visualize.load_events(path)

        report = visualize.build_report(events, path, max_events=20)

        self.assertIn("| subagent |", report)
        self.assertNotIn("| editor |", report)
        self.assertNotIn("| analyst |", report)


if __name__ == "__main__":
    unittest.main()
