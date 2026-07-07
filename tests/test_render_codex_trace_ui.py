import importlib.util
import os
import pathlib
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "render_codex_trace_ui.py"
SPEC = importlib.util.spec_from_file_location("render_codex_trace_ui", SCRIPT)
renderer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(renderer)


class RenderCodexTraceUiTests(unittest.TestCase):
    def test_build_html_embeds_events_and_app_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = pathlib.Path(tmp) / "sample.jsonl"
            source.write_text('{"type":"thread.started","thread_id":"t1"}\n', encoding="utf-8")
            events = renderer.load_events(source)

        html = renderer.build_html(events, source)

        self.assertIn("Codex Trace Viewer", html)
        self.assertIn("window.__TRACE_VIEWER_EMBEDDED__", html)
        self.assertIn('"viewerVersion": "0.3.0"', html)
        self.assertIn('"parserVersion": "collab-v2"', html)
        self.assertIn('"assetHash"', html)
        self.assertIn('"thresholds"', html)
        self.assertIn('"comparisonSlowRunMs": 120000', html)
        self.assertIn('"roleInference"', html)
        self.assertIn('"fallbackRole": "subagent"', html)
        self.assertIn("thread.started", html)
        self.assertIn(".app-shell", html)
        self.assertIn("TraceViewerTimelineModel", html)
        self.assertIn("window.TraceViewer", html)
        self.assertNotIn('<script src="./timeline-model.js"', html)
        self.assertNotIn('<script src="./app.js"', html)
        self.assertIn("Sample", html)
        self.assertIn('"source": "sample.jsonl"', html)

    def test_build_html_for_runs_embeds_multiple_sessions(self):
        runs = [
            {"name": "first-run", "label": "First Run", "events": [{"type": "thread.started"}]},
            {"name": "second-run", "label": "Second Run", "events": [{"type": "turn.completed"}]},
        ]

        html = renderer.build_html_for_runs(runs)

        self.assertIn('"runs"', html)
        self.assertIn("First Run", html)
        self.assertIn("Second Run", html)

    def test_build_html_for_runs_embeds_agent_profiles(self):
        runs = [{"name": "sample", "label": "Sample", "events": [{"type": "thread.started"}]}]

        html = renderer.build_html_for_runs(
            runs,
            agent_profiles={
                "explorer": {
                    "model": "gpt-5.4-mini",
                    "reasoning": "low",
                    "source": "config",
                }
            },
        )

        self.assertIn("agentProfiles", html)
        self.assertIn("gpt-5.4-mini", html)
        self.assertIn("explorer", html)

    def test_build_html_for_runs_embeds_live_viewer_meta(self):
        runs = [{"name": "sample", "label": "Sample", "events": [{"type": "thread.started"}]}]

        html = renderer.build_html_for_runs(
            runs,
            viewer_meta={
                "live": True,
                "generatedAt": "2026-07-02T00:00:00+00:00",
                "refreshIntervalMs": 2000,
                "runCount": 1,
                "liveEndpoint": "/events",
            },
        )

        self.assertIn("window.__TRACE_VIEWER_META__", html)
        self.assertIn('"live": true', html)
        self.assertIn('"refreshIntervalMs": 2000', html)
        self.assertIn('"liveEndpoint": "/events"', html)
        self.assertIn('"viewerVersion": "0.3.0"', html)
        self.assertIn('"parserVersion": "collab-v2"', html)
        self.assertIn('"assetHash"', html)

    def test_load_agent_profiles_uses_repo_config_over_home_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            home = root / "home"
            repo = root / "repo"
            (home / ".codex").mkdir(parents=True)
            (repo / ".codex").mkdir(parents=True)
            (home / ".codex" / "config.toml").write_text(
                'model = "gpt-home"\nmodel_reasoning_effort = "medium"\n',
                encoding="utf-8",
            )
            (repo / ".codex" / "config.toml").write_text('model = "gpt-repo"\n', encoding="utf-8")

            profiles = renderer.load_agent_profiles(home=home, root=repo)

        self.assertEqual(profiles["main"]["model"], "gpt-repo")
        self.assertEqual(profiles["main"]["reasoning"], "medium")

    def test_limit_runs_keeps_newest_window_and_reports_truncation(self):
        runs = [{"name": f"run-{index}", "events": []} for index in range(3)]

        limited, truncated = renderer.limit_runs(runs, 2)

        self.assertEqual([run["name"] for run in limited], ["run-0", "run-1"])
        self.assertEqual(truncated, 1)

    def test_build_html_escapes_script_closing_sequence_in_embedded_events(self):
        payload = '</script><img src=x onerror=alert(1)>'
        runs = [
            {
                "name": "xss-run",
                "label": "XSS Run",
                "events": [{"type": "item.completed", "item": {"type": "agent_message", "text": payload}}],
            }
        ]

        html = renderer.build_html_for_runs(runs)
        embedded_script = html.split("window.__TRACE_VIEWER_EMBEDDED__ = ", 1)[1].split("</script>", 1)[0]

        self.assertNotIn(payload, embedded_script)
        self.assertIn('<\\/script><img src=x onerror=alert(1)>', embedded_script)

    def test_build_html_escapes_script_closing_sequence_in_viewer_meta(self):
        payload = '</script><img src=x onerror=alert(1)>'
        runs = [{"name": "sample", "label": "Sample", "events": [{"type": "thread.started"}]}]

        html = renderer.build_html_for_runs(runs, viewer_meta={"liveEndpoint": payload})
        meta_script = html.split("window.__TRACE_VIEWER_META__ = ", 1)[1].split("</script>", 1)[0]

        self.assertNotIn(payload, meta_script)
        self.assertIn('<\\/script><img src=x onerror=alert(1)>', meta_script)

    def test_expand_sources_sorts_globs_newest_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            older = root / "codex-run-older.jsonl"
            newer = root / "codex-run-newer.jsonl"
            older.write_text('{"type":"thread.started"}\n', encoding="utf-8")
            newer.write_text('{"type":"thread.started"}\n', encoding="utf-8")
            os.utime(older, (1, 1))
            os.utime(newer, (2, 2))

            sources = renderer.expand_sources([root / "codex-run-*.jsonl"])

        self.assertEqual([source.name for source in sources], ["codex-run-newer.jsonl", "codex-run-older.jsonl"])


if __name__ == "__main__":
    unittest.main()
