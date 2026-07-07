import json
import pathlib
import tempfile
import unittest

from codex_trace_lens.analysis import compare
from codex_trace_lens.analysis import trends

ROOT = pathlib.Path(__file__).resolve().parents[1]


FAST_JSONL = """\
{"type":"thread.started","_captured_at":"2026-07-02T10:00:00Z"}
{"type":"item.completed","item":{"id":"cmd_1","type":"command_execution","command":"node --check app.js","exit_code":0,"status":"completed"},"_captured_at":"2026-07-02T10:00:05Z"}
{"type":"turn.completed","usage":{"input_tokens":500,"output_tokens":50},"_captured_at":"2026-07-02T10:00:08Z"}
"""

SLOW_JSONL = """\
{"type":"thread.started","_captured_at":"2026-07-02T11:00:00Z"}
{"type":"item.completed","item":{"id":"spawn_1","type":"collab_tool_call","tool":"spawn_agent","receiver_thread_ids":["review"],"status":"completed"},"_captured_at":"2026-07-02T11:00:10Z"}
{"type":"turn.completed","usage":{"input_tokens":1500,"output_tokens":300},"_captured_at":"2026-07-02T11:02:30Z"}
"""


class SummarizeCodexTraceTrendsTests(unittest.TestCase):
    def test_build_trends_reports_snapshot_deltas(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            fast = root / "fast.jsonl"
            slow = root / "slow.jsonl"
            first = root / "2026-07-01-comparison.json"
            second = root / "2026-07-02-comparison.json"
            fast.write_text(FAST_JSONL, encoding="utf-8")
            slow.write_text(SLOW_JSONL, encoding="utf-8")
            first_payload = compare.compare([fast])
            first_payload["generated_at"] = "2026-07-01T00:00:00+00:00"
            second_payload = compare.compare([fast, slow])
            second_payload["generated_at"] = "2026-07-02T00:00:00+00:00"
            first.write_text(json.dumps(first_payload, ensure_ascii=False), encoding="utf-8")
            second.write_text(json.dumps(second_payload, ensure_ascii=False), encoding="utf-8")

            payload = trends.build_trends([second, first])

        self.assertEqual(payload["schema_version"], trends.SCHEMA_VERSION)
        self.assertEqual(payload["snapshot_count"], 2)
        self.assertEqual([row["id"] for row in payload["snapshots"]], ["2026-07-01-comparison", "2026-07-02-comparison"])
        self.assertEqual(payload["snapshots"][0]["delta"]["total_tokens"], 0)
        self.assertEqual(payload["snapshots"][1]["delta"]["total_tokens"], 1800)
        self.assertEqual(payload["snapshots"][1]["flagged_runs"], 1)
        self.assertEqual(payload["snapshots"][1]["flag_counts"], {"orphaned-agent": 1, "slow": 1, "small-task-delegated": 1})
        self.assertEqual(payload["snapshots"][1]["delta"]["flagged_runs"], 1)
        self.assertEqual(payload["snapshots"][1]["delta"]["flag_counts"], {"orphaned-agent": 1, "slow": 1, "small-task-delegated": 1})
        self.assertEqual(payload["snapshots"][1]["run_count"], 2)
        self.assertEqual(payload["snapshots"][1]["completed_command_count"], 1)
        self.assertEqual(payload["snapshots"][1]["tokens_per_command"], 2350)
        self.assertEqual(payload["snapshots"][1]["estimated_spawn_overhead_tokens"], 1250)
        self.assertEqual(payload["snapshots"][1]["spawn_overhead_sample_count"], 2)
        self.assertEqual(payload["summary"]["latest_snapshot"], "2026-07-02-comparison")
        self.assertEqual(payload["summary"]["total_tokens_delta"], 1800)
        self.assertEqual(payload["summary"]["completed_command_count_delta"], 0)
        self.assertEqual(payload["summary"]["estimated_spawn_overhead_tokens"], 1250)
        self.assertEqual(payload["summary"]["spawn_overhead_sample_count"], 2)
        self.assertEqual(payload["summary"]["flagged_runs_delta"], 1)
        self.assertEqual(payload["summary"]["flag_counts_delta"], {"orphaned-agent": 1, "slow": 1, "small-task-delegated": 1})

    def test_render_table_is_compact(self):
        payload = {
            "snapshots": [
                {
                    "id": "first",
                    "comparison_generated_at": "2026-07-01T00:00:00+00:00",
                    "run_count": 1,
                    "duration_ms": 8000,
                    "total_tokens": 550,
                    "tokens_per_command": 550,
                    "estimated_spawn_overhead_tokens": None,
                    "flagged_runs": 1,
                    "flag_counts": {"slow": 1},
                    "subagent_count": 0,
                    "command_count": 1,
                    "delta": {"total_tokens": 0, "duration_ms": 0, "flagged_runs": 0},
                }
            ]
        }

        table = trends.render_table(payload)

        self.assertIn("snapshot\tgenerated_at\truns\tduration_ms\ttokens\ttokens_per_command\tspawn_overhead_tokens\tflagged", table)
        self.assertIn("first\t2026-07-01T00:00:00+00:00\t1\t8000\t550\t550\t\t1\tslow:1", table)


if __name__ == "__main__":
    unittest.main()
