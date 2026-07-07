import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock


ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "invoke_codex_traced.py"
SPEC = importlib.util.spec_from_file_location("invoke_codex_traced", SCRIPT)
invoke = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(invoke)


class InvokeCodexTracedTests(unittest.TestCase):
    def test_select_effective_sandbox_uses_native_profiles_off_windows(self):
        with mock.patch.object(invoke.platform, "system", return_value="Linux"):
            self.assertEqual(invoke.select_effective_sandbox("inspect")["sandbox"], "read-only")
            self.assertEqual(invoke.select_effective_sandbox("edit")["sandbox"], "workspace-write")
            self.assertEqual(invoke.select_effective_sandbox("full")["sandbox"], "danger-full-access")

    def test_select_effective_sandbox_uses_windows_advisory_profiles(self):
        with mock.patch.object(invoke.platform, "system", return_value="Windows"):
            selected = invoke.select_effective_sandbox("inspect")

        self.assertEqual(selected["sandbox"], "danger-full-access")
        self.assertEqual(selected["source"], "windows-advisory-profile")

    def test_explicit_sandbox_overrides_profile(self):
        with mock.patch.object(invoke.platform, "system", return_value="Windows"):
            selected = invoke.select_effective_sandbox("inspect", "read-only")

        self.assertEqual(selected["sandbox"], "read-only")
        self.assertEqual(selected["source"], "explicit")

    def test_codex_executable_prefers_cmd_on_windows(self):
        def fake_which(name):
            return {"codex.cmd": r"C:\tools\codex.cmd", "codex": r"C:\tools\codex"}.get(name)

        with mock.patch.object(invoke.platform, "system", return_value="Windows"), mock.patch.object(invoke.shutil, "which", side_effect=fake_which):
            self.assertEqual(invoke.codex_executable(), r"C:\tools\codex.cmd")

    def test_add_capture_timestamp_preserves_json_event(self):
        line = invoke.add_capture_timestamp('{"type":"thread.started"}')
        event = json.loads(line)

        self.assertEqual(event["type"], "thread.started")
        self.assertIn("_captured_at", event)

    def test_add_capture_timestamp_leaves_non_json_line_unchanged(self):
        self.assertEqual(invoke.add_capture_timestamp("not json"), "not json")

    def test_dry_run_outputs_artifact_contract_without_running_codex(self):
        with tempfile.TemporaryDirectory() as tmp:
            completed = subprocess.run(
                [sys.executable, str(SCRIPT), "--prompt", "Inspect only.", "--output-dir", tmp, "--dry-run"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=True,
            )

        payload = json.loads(completed.stdout)
        self.assertEqual(payload["permission_profile"], "inspect")
        self.assertIn(payload["effective_sandbox"], {"read-only", "danger-full-access"})
        self.assertTrue(payload["jsonl_path"].endswith(".jsonl"))
        self.assertIn("codex", payload["codex_command"][0])
        self.assertEqual(payload["codex_command"][-1], "-")
        self.assertEqual(payload["prompt_transport"], "stdin")
        self.assertTrue(payload["workdir"])

    def test_trace_lens_meta_records_workdir_and_permission_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            jsonl_path = pathlib.Path(tmp) / "run.jsonl"
            session_index = pathlib.Path(tmp) / "session_index.jsonl"
            session_index.write_text(
                json.dumps({"id": "thread-parent", "thread_name": "Demo parent thread"}) + "\n",
                encoding="utf-8",
            )
            with (
                mock.patch.object(invoke, "codex_version", return_value="codex test"),
                mock.patch.dict(
                    os.environ,
                    {
                        "CODEX_THREAD_ID": "thread-parent",
                        "CODEX_TRACE_LENS_CODEX_SESSION_INDEX": str(session_index),
                    },
                    clear=False,
                ),
            ):
                invoke.write_trace_lens_meta(
                    jsonl_path,
                    pathlib.Path(tmp),
                    "inspect",
                    "danger-full-access",
                    "windows-advisory-profile",
                    "gpt-test",
                    "low",
                )

            event = json.loads(jsonl_path.read_text(encoding="utf-8"))

        self.assertEqual(event["type"], "trace_lens.meta")
        self.assertEqual(event["payload"]["schema_version"], "codex.trace_lens.meta.v1")
        self.assertEqual(event["payload"]["permission_profile"], "inspect")
        self.assertEqual(event["payload"]["model"], "gpt-test")
        self.assertEqual(event["payload"]["capture_kind"], "controlled-run")
        self.assertEqual(event["payload"]["parent_thread_id"], "thread-parent")
        self.assertEqual(event["payload"]["parent_thread_title"], "Demo parent thread")

    def test_probe_sandbox_uses_cache_keyed_by_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = pathlib.Path(tmp) / "probe.json"
            completed = subprocess.CompletedProcess(["codex"], 0, stdout="ok", stderr="")
            with (
                mock.patch.object(invoke, "PROBE_CACHE_PATH", cache_path),
                mock.patch.object(invoke, "codex_version", return_value="codex test"),
                mock.patch.object(invoke, "codex_executable", return_value="codex"),
                mock.patch.object(invoke.subprocess, "run", return_value=completed) as run_mock,
            ):
                first = invoke.probe_sandbox("read-only", skip_git_repo_check=False, use_cache=True)
                second = invoke.probe_sandbox("read-only", skip_git_repo_check=False, use_cache=True)

        self.assertTrue(first["ok"])
        self.assertTrue(second["ok"])
        self.assertTrue(second["cached"])
        self.assertEqual(run_mock.call_count, 1)

    def test_live_index_renderer_skips_when_previous_render_is_running(self):
        started = threading.Event()
        release = threading.Event()
        calls = []

        def slow_render(output_dir, index_path, refresh_seconds):
            calls.append((output_dir, index_path, refresh_seconds))
            started.set()
            release.wait(timeout=2)
            return True

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(invoke, "update_live_trace_index", side_effect=slow_render):
            renderer = invoke.LiveIndexRenderer(pathlib.Path(tmp), pathlib.Path(tmp) / "index.html", 1, disabled=False)
            self.assertTrue(renderer.request())
            self.assertTrue(started.wait(timeout=2))
            self.assertFalse(renderer.request())
            release.set()
            renderer.finish()

        self.assertEqual(len(calls), 1)

    def test_stream_codex_run_terminates_child_on_keyboard_interrupt(self):
        class InterruptingStdout:
            def __init__(self):
                self.index = 0

            def __iter__(self):
                return self

            def __next__(self):
                self.index += 1
                if self.index == 1:
                    return '{"type":"thread.started"}\n'
                raise KeyboardInterrupt()

        class FakeProcess:
            def __init__(self):
                self.stdout = InterruptingStdout()
                self.stdin = mock.Mock()
                self.terminated = False
                self.killed = False

            def poll(self):
                return None if not self.terminated else 130

            def terminate(self):
                self.terminated = True

            def kill(self):
                self.killed = True
                self.terminated = True

            def wait(self, timeout=None):
                return 130

        fake = FakeProcess()
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(invoke, "codex_executable", return_value="codex"),
            mock.patch.object(invoke.subprocess, "Popen", return_value=fake),
            mock.patch("builtins.print"),
        ):
            root = pathlib.Path(tmp)
            jsonl_path = root / "run.jsonl"
            exit_code = invoke.stream_codex_run(["exec", "-"], "hello\nworld", root, jsonl_path, root, root / "index.html", 1, no_live_index=True)
            content = jsonl_path.read_text(encoding="utf-8").strip()

        self.assertEqual(exit_code, 130)
        self.assertTrue(fake.terminated)
        fake.stdin.write.assert_called_once_with("hello\nworld")
        fake.stdin.close.assert_called_once_with()
        event = json.loads(content)
        self.assertEqual(event["type"], "thread.started")
        self.assertIn("_captured_at", event)


if __name__ == "__main__":
    unittest.main()
