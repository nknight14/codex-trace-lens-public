import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = ROOT / "examples" / "fixtures" / "codex-sessions-rollout"


def read_jsonl(path: Path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


class CodexSessionsRolloutFixtureTest(unittest.TestCase):
    def test_fixture_preserves_subagent_parentage_and_token_shape(self):
        main = read_jsonl(FIXTURE_DIR / "main.jsonl")
        agent_1 = read_jsonl(FIXTURE_DIR / "agent-explorer-herschel.jsonl")
        agent_2 = read_jsonl(FIXTURE_DIR / "agent-explorer-archimedes.jsonl")

        main_meta = main[0]["payload"]
        self.assertEqual(main_meta["id"], "thread-main-1")
        self.assertEqual(main_meta["thread_source"], "user")
        self.assertEqual(main_meta["cwd"], "<repo>")

        for agent, nickname in [(agent_1, "Herschel"), (agent_2, "Archimedes")]:
            meta = agent[0]["payload"]
            spawn = meta["source"]["subagent"]["thread_spawn"]
            self.assertEqual(meta["thread_source"], "subagent")
            self.assertEqual(spawn["parent_thread_id"], "thread-main-1")
            self.assertEqual(spawn["agent_role"], "explorer")
            self.assertEqual(spawn["agent_nickname"], nickname)

            token_event = agent[-1]["payload"]
            self.assertEqual(token_event["type"], "token_count")
            info = token_event["info"]
            self.assertIn("total_token_usage", info)
            self.assertIn("last_token_usage", info)
            self.assertGreater(info["total_token_usage"]["total_tokens"], info["last_token_usage"]["total_tokens"])


if __name__ == "__main__":
    unittest.main()
