import importlib.util
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


def load_module(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


visualize = load_module("visualize_codex_jsonl", ROOT / "scripts" / "visualize_codex_jsonl.py")
renderer = load_module("render_codex_trace_ui", ROOT / "scripts" / "render_codex_trace_ui.py")
analyzer = load_module("analyze_codex_trace_performance", ROOT / "scripts" / "analyze_codex_trace_performance.py")
compare = load_module("compare_codex_trace_performance", ROOT / "scripts" / "compare_codex_trace_performance.py")
contracts = load_module("validate_codex_trace_contracts", ROOT / "scripts" / "validate_codex_trace_contracts.py")


FIXTURES = ROOT / "examples" / "fixtures"
IN_PROGRESS = FIXTURES / "in-progress-run.jsonl"
MALFORMED = FIXTURES / "malformed-partial-run.jsonl"
CONCURRENT_DUAL = FIXTURES / "concurrent-dual-explorer.jsonl"
CONCURRENT_MIXED = FIXTURES / "concurrent-mixed-review.jsonl"


class FixtureTraceShapesTests(unittest.TestCase):
    def test_malformed_fixture_preserves_parse_errors_without_crashing_reports(self):
        events = visualize.load_events(MALFORMED)
        event_types = [visualize.event_type(event) for event in events]

        self.assertIn("parse_error", event_types)
        self.assertIn("non_object_json", event_types)

        report = visualize.build_report(events, MALFORMED, max_events=20)
        html = renderer.build_html(renderer.load_events(MALFORMED), MALFORMED)

        self.assertIn("parse_error", report)
        self.assertIn("non_object_json", report)
        self.assertIn("Malformed Partial Run", html)
        self.assertIn("parse_error", html)

    def test_in_progress_fixture_is_pending_not_failed(self):
        summary = analyzer.summarize(IN_PROGRESS)

        contracts.validate_payload(summary)
        self.assertEqual(summary["schema_version"], analyzer.SCHEMA_VERSION)
        self.assertEqual(summary["run"]["usage_state"], "pending")
        self.assertEqual(summary["metrics"]["total_tokens"], 0)
        self.assertEqual(summary["usage"]["cached_input_tokens"], 0)
        self.assertEqual(summary["duration_ms"], 20000)

    def test_fixture_comparison_contract_counts_reported_and_pending_usage(self):
        payload = compare.compare([IN_PROGRESS, MALFORMED])

        contracts.validate_payload(payload)
        self.assertEqual(payload["schema_version"], compare.SCHEMA_VERSION)
        self.assertEqual(payload["run_count"], 2)
        self.assertEqual(payload["totals"]["pending_usage_runs"], 1)
        self.assertEqual(payload["totals"]["reported_usage_runs"], 1)
        self.assertEqual(payload["totals"]["total_tokens"], 820)
        self.assertEqual(payload["leaders"]["most_tokens"]["id"], "malformed-partial-run")

    def test_concurrent_fixtures_preserve_thread_identity_and_metrics(self):
        dual = analyzer.summarize(CONCURRENT_DUAL)
        mixed = analyzer.summarize(CONCURRENT_MIXED)
        comparison = compare.compare([CONCURRENT_DUAL, CONCURRENT_MIXED])

        contracts.validate_payload(dual)
        contracts.validate_payload(mixed)
        contracts.validate_payload(comparison)
        self.assertEqual(dual["metrics"]["subagent_count"], 2)
        self.assertEqual(mixed["metrics"]["subagent_count"], 3)
        self.assertEqual({span["thread_id"] for span in dual["subagents"]}, {"thread-agent-1", "thread-agent-2"})
        self.assertGreaterEqual(dual["metrics"]["max_concurrent_agents"], 2)
        self.assertGreater(mixed["metrics"]["parallel_efficiency"], 1.0)
        self.assertGreater(mixed["metrics"]["main_wait_blocked_ms"], 0)
        self.assertGreaterEqual(comparison["rows"][0]["max_concurrent_agents"], 2)
        self.assertGreater(comparison["rows"][1]["parallel_efficiency"], 1.0)


if __name__ == "__main__":
    unittest.main()
