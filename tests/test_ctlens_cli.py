import json
import os
import socket
import contextlib
import io
import tempfile
import time
import tomllib
import unittest
from pathlib import Path
from unittest import mock

import codex_trace_lens
from codex_trace_lens import cli
from codex_trace_lens import cli_paths


class TraceLensCliTests(unittest.TestCase):
    def test_package_version_matches_project_metadata(self):
        metadata = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8"))

        self.assertEqual(codex_trace_lens.__version__, metadata["project"]["version"])

    def test_data_home_prefers_environment(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"CODEX_TRACE_LENS_HOME": tmp}):
            self.assertEqual(cli.data_home(), Path(tmp).resolve())

    def test_runs_dir_can_be_overridden(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"CODEX_TRACE_LENS_RUNS_DIR": tmp}):
            self.assertEqual(cli.runs_dir(Path("ignored")), Path(tmp).resolve())

    def test_health_identity_requires_trace_lens_server(self):
        self.assertTrue(cli.is_trace_lens_server({"server": "codex-trace-lens"}))
        self.assertFalse(cli.is_trace_lens_server({"server": "other"}))
        self.assertFalse(cli.is_trace_lens_server(None))

    def test_compatible_server_requires_matching_logs_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp) / "runs"
            other = Path(tmp) / "other"
            runs.mkdir()
            other.mkdir()

            self.assertTrue(cli.is_compatible_trace_server({"server": "codex-trace-lens", "logsDir": str(runs)}, runs))
            self.assertFalse(cli.is_compatible_trace_server({"server": "codex-trace-lens", "logsDir": str(other)}, runs))

    def test_first_available_port_skips_occupied_port(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            occupied = sock.getsockname()[1]

            self.assertGreater(cli.first_available_port(occupied), occupied)

    def test_is_port_available_rejects_listening_server(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            sock.listen(1)
            occupied = sock.getsockname()[1]

            self.assertFalse(cli.is_port_available(occupied))

    def test_prune_defaults_to_dry_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            runs = home / "runs"
            runs.mkdir()
            old_file = runs / "codex-run-old.jsonl"
            old_file.write_text("{}", encoding="utf-8")
            os.utime(old_file, (1, 1))

            exit_code = cli.main(["--home", str(home), "prune", "--keep-days", "1"])

            self.assertEqual(exit_code, 0)
            self.assertTrue(old_file.exists())

    def test_newest_new_trace_source_prefers_new_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp)
            older = runs / "codex-run-old.jsonl"
            newer = runs / "codex-run-new.jsonl"
            older.write_text("{}", encoding="utf-8")
            newer.write_text("{}", encoding="utf-8")
            os.utime(older, (1, 1))
            os.utime(newer, (2, 2))

            self.assertEqual(cli.newest_new_trace_source(runs, {older.name}), newer.name)

    def test_export_metrics_runs_aggregate_bundle_builder(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            trace = Path(tmp) / "run.jsonl"
            output = Path(tmp) / "metrics.json"
            trace.write_text("{}", encoding="utf-8")

            with mock.patch.object(cli.subprocess, "run") as run:
                run.return_value.returncode = 0
                exit_code = cli.main(["--home", str(home), "export-metrics", str(trace), "-o", str(output)])

            self.assertEqual(exit_code, 0)
            command = run.call_args.args[0]
            self.assertIn("build_metrics_bundle.py", command[1])
            self.assertIn(str(trace.resolve()), command)
            self.assertIn(str(output.resolve()), command)
            self.assertIn("--privacy-level", command)
            self.assertIn("aggregate", command)
            self.assertIn("--install-kind", command)

    def test_export_metrics_can_include_recent_codex_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            runs = home / "runs"
            sessions = Path(tmp) / "sessions"
            runs.mkdir(parents=True)
            sessions.mkdir()
            run = runs / "codex-run-recent.jsonl"
            recent_session = sessions / "rollout-recent.jsonl"
            old_session = sessions / "rollout-old.jsonl"
            output = Path(tmp) / "metrics.json"
            for path in [run, recent_session, old_session]:
                path.write_text("{}\n", encoding="utf-8")
            old_time = time.time() - 10 * 24 * 60 * 60
            os.utime(old_session, (old_time, old_time))

            with mock.patch.dict(os.environ, {"CODEX_TRACE_LENS_SESSIONS_DIR": str(sessions)}), mock.patch.object(cli.subprocess, "run") as run_cmd:
                run_cmd.return_value.returncode = 0
                exit_code = cli.main(["--home", str(home), "export-metrics", "--include-codex-sessions", "--since-days", "7", "-o", str(output)])

            self.assertEqual(exit_code, 0)
            command = run_cmd.call_args.args[0]
            self.assertIn(str(run.resolve()), command)
            self.assertIn(str(recent_session.resolve()), command)
            self.assertNotIn(str(old_session.resolve()), command)

    def test_providers_configure_local_writes_private_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            key_file = Path(tmp) / "openai-key.txt"
            key_file.write_text("secret-value", encoding="utf-8")

            exit_code = cli.main(["--home", str(home), "providers", "configure-local", "--openai-key-file", str(key_file)])

            self.assertEqual(exit_code, 0)
            raw = (home / "providers.local.json").read_text(encoding="utf-8")
            data = json.loads(raw)
            self.assertEqual(data["providers"]["openai"]["api_key_file"], str(key_file.resolve()))
            self.assertNotIn("secret-value", raw)

    def test_providers_configure_local_accepts_generic_provider_key_file_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            key_file = Path(tmp) / "custom-key.txt"
            key_file.write_text("secret-value", encoding="utf-8")

            exit_code = cli.main(
                [
                    "--home",
                    str(home),
                    "providers",
                    "configure-local",
                    "--provider",
                    "localai",
                    "--api-key-file",
                    str(key_file),
                ]
            )

            self.assertEqual(exit_code, 0)
            raw = (home / "providers.local.json").read_text(encoding="utf-8")
            data = json.loads(raw)
            self.assertEqual(data["providers"]["localai"]["api_key_file"], str(key_file.resolve()))
            self.assertNotIn("secret-value", raw)

    def test_providers_configure_local_rejects_unpaired_generic_key_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"

            with self.assertRaises(SystemExit):
                cli.main(["--home", str(home), "providers", "configure-local", "--provider", "localai"])

    def test_providers_unknown_provider_reports_user_error_without_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            stderr = io.StringIO()

            with contextlib.redirect_stderr(stderr):
                exit_code = cli.main(["--home", str(home), "providers", "probe", "--provider", "typo-provider"])

            self.assertEqual(exit_code, 2)
            self.assertIn("provider error: unknown provider", stderr.getvalue())
            self.assertNotIn("Traceback", stderr.getvalue())

    def test_providers_call_unknown_provider_reports_user_error_without_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            stderr = io.StringIO()

            with contextlib.redirect_stderr(stderr):
                exit_code = cli.main(["--home", str(home), "providers", "call", "--provider", "typo-provider", "--prompt", "hi"])

            self.assertEqual(exit_code, 2)
            self.assertIn("provider error: unknown provider", stderr.getvalue())
            self.assertNotIn("Traceback", stderr.getvalue())

    def test_doctor_reports_install_resources(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            sessions = Path(tmp) / "sessions"

            with mock.patch.dict(os.environ, {"CODEX_TRACE_LENS_SESSIONS_DIR": str(sessions)}):
                payload = cli.doctor_payload(home, cli.DEFAULT_PORT)

            self.assertTrue(payload["ok"])
            self.assertTrue(payload["checks"]["serveScript"])
            self.assertTrue(payload["checks"]["viewerIndex"])
            self.assertTrue(payload["checks"]["viewerStyles"])
            self.assertTrue(payload["checks"]["timelineModel"])
            self.assertTrue(payload["checks"]["viewerState"])
            self.assertTrue(payload["checks"]["viewerSelectors"])
            self.assertTrue(payload["checks"]["viewerRender"])
            self.assertTrue(payload["checks"]["roleRules"])
            self.assertTrue(payload["writability"]["home"])
            self.assertTrue(payload["writability"]["runsDir"])
            self.assertIn("traceLensRuns", payload)
            self.assertIn("rolloutFormatCanary", payload)
            self.assertEqual(payload["resourceRootKind"], "source-checkout")
            self.assertEqual(payload["home"], "[local path]/home")
            self.assertTrue(payload["pathsRedacted"])
            self.assertIn("dependencies", payload)
            self.assertIn("providers", payload)

    def test_doctor_can_show_full_paths_when_requested(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            sessions = Path(tmp) / "sessions"

            with mock.patch.dict(os.environ, {"CODEX_TRACE_LENS_SESSIONS_DIR": str(sessions)}):
                payload = cli.doctor_payload(home, cli.DEFAULT_PORT, show_paths=True)

            self.assertEqual(payload["home"], str(home.resolve()))
            self.assertEqual(payload["codexSessions"]["path"], str(sessions.resolve()))
            self.assertFalse(payload["pathsRedacted"])

    def test_doctor_reports_missing_or_empty_codex_sessions_with_actionable_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            sessions = Path(tmp) / "sessions"

            with mock.patch.dict(os.environ, {"CODEX_TRACE_LENS_SESSIONS_DIR": str(sessions)}):
                missing = cli.doctor_payload(home, cli.DEFAULT_PORT)
                sessions.mkdir()
                empty = cli.doctor_payload(home, cli.DEFAULT_PORT)
                (sessions / "session.jsonl").write_text("{}\n", encoding="utf-8")
                populated = cli.doctor_payload(home, cli.DEFAULT_PORT)

            self.assertTrue(missing["ok"])
            self.assertFalse(missing["codexSessions"]["exists"])
            self.assertEqual(missing["codexSessions"]["jsonlLimit"], 1000)
            self.assertFalse(missing["codexSessions"]["jsonlLimitReached"])
            self.assertIn("sessions directory was not found", "\n".join(missing["warnings"]))
            self.assertTrue(empty["codexSessions"]["exists"])
            self.assertFalse(empty["codexSessions"]["hasSessions"])
            self.assertIn("sessions directory is empty", "\n".join(empty["warnings"]))
            self.assertTrue(populated["codexSessions"]["hasSessions"])
            self.assertEqual(populated["codexSessions"]["jsonlCount"], 1)
            self.assertFalse(populated["codexSessions"]["jsonlLimitReached"])

    def test_codex_sessions_summary_reports_bounded_scan_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            sessions = Path(tmp) / "sessions"
            sessions.mkdir()
            for index in range(3):
                (sessions / f"session-{index}.jsonl").write_text("{}\n", encoding="utf-8")

            with mock.patch.dict(os.environ, {"CODEX_TRACE_LENS_SESSIONS_DIR": str(sessions)}):
                summary = cli.codex_sessions_summary(scan_limit=2)

            self.assertEqual(summary["jsonlCount"], 2)
            self.assertTrue(summary["jsonlLimitReached"])

    def test_doctor_reports_run_counts_and_rollout_format_canary(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            runs = home / "runs"
            sessions = Path(tmp) / "sessions"
            runs.mkdir(parents=True)
            sessions.mkdir()
            (runs / "codex-run-one.jsonl").write_text("{}\n", encoding="utf-8")
            (sessions / "rollout-one.jsonl").write_text(
                "\n".join(
                    [
                        json.dumps({"type": "session_meta", "payload": {"id": "thread-1"}}),
                        json.dumps({"type": "turn_context", "payload": {"turn_id": "turn-1"}}),
                        json.dumps({"type": "response_item", "payload": {"type": "message"}}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            with mock.patch.dict(os.environ, {"CODEX_TRACE_LENS_SESSIONS_DIR": str(sessions)}):
                payload = cli.doctor_payload(home, cli.DEFAULT_PORT)

            self.assertEqual(payload["traceLensRuns"]["jsonlCount"], 1)
            self.assertTrue(payload["traceLensRuns"]["hasRuns"])
            self.assertEqual(payload["rolloutFormatCanary"]["status"], "ok")
            self.assertTrue(payload["rolloutFormatCanary"]["sessionMetaFound"])
            self.assertTrue(payload["rolloutFormatCanary"]["turnContextFound"])

    def test_doctor_warns_when_optional_dependencies_are_missing(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(cli.shutil, "which", return_value=None):
            home = Path(tmp) / "home"
            sessions = Path(tmp) / "sessions"

            with mock.patch.dict(os.environ, {"CODEX_TRACE_LENS_SESSIONS_DIR": str(sessions)}):
                payload = cli.doctor_payload(home, cli.DEFAULT_PORT)

            self.assertTrue(payload["ok"])
            self.assertFalse(payload["dependencies"]["codexCli"]["found"])
            self.assertFalse(payload["dependencies"]["node"]["found"])
            self.assertIn("codex CLI not found", "\n".join(payload["warnings"]))
            self.assertIn("node not found", "\n".join(payload["warnings"]))

    def test_doctor_fails_when_runtime_store_is_not_writable(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            sessions = Path(tmp) / "sessions"

            def fake_writable(path: Path) -> bool:
                return path != home

            with (
                mock.patch.dict(os.environ, {"CODEX_TRACE_LENS_SESSIONS_DIR": str(sessions)}),
                mock.patch.object(cli, "directory_writable", side_effect=fake_writable),
            ):
                payload = cli.doctor_payload(home, cli.DEFAULT_PORT)

            self.assertFalse(payload["ok"])
            self.assertFalse(payload["writability"]["home"])
            self.assertIn("writable Trace Lens home", payload["hint"])

    def test_bundled_resource_root_uses_wheel_data_files(self):
        class FakePackageFile:
            def __init__(self, relative: str, absolute: Path):
                self.relative = relative
                self.absolute = absolute

            def __str__(self) -> str:
                return self.relative

            def locate(self) -> Path:
                return self.absolute

        with tempfile.TemporaryDirectory() as tmp:
            data_root = Path(tmp) / "venv" / "codex_trace_lens_data"
            config = data_root / "config"
            scripts = data_root / "scripts"
            viewer = data_root / "tools" / "codex-trace-viewer"
            config.mkdir(parents=True)
            scripts.mkdir(parents=True)
            viewer.mkdir(parents=True)
            (config / "role-inference-rules.json").write_text("{}", encoding="utf-8")
            (scripts / "serve_codex_trace_ui.py").write_text("", encoding="utf-8")
            (scripts / "invoke_codex_traced.py").write_text("", encoding="utf-8")
            (viewer / "index.html").write_text("", encoding="utf-8")
            (viewer / "app.js").write_text("", encoding="utf-8")
            (viewer / "styles.css").write_text("", encoding="utf-8")
            (viewer / "timeline-model.js").write_text("", encoding="utf-8")
            (viewer / "viewer-state.js").write_text("", encoding="utf-8")
            (viewer / "viewer-selectors.js").write_text("", encoding="utf-8")
            (viewer / "viewer-render.js").write_text("", encoding="utf-8")
            (viewer / "viewer-model.js").write_text("", encoding="utf-8")
            (viewer / "viewer-timeline.js").write_text("", encoding="utf-8")
            (viewer / "viewer-live.js").write_text("", encoding="utf-8")
            package_file = FakePackageFile(
                "codex_trace_lens_data/scripts/serve_codex_trace_ui.py",
                scripts / "serve_codex_trace_ui.py",
            )

            with mock.patch.object(cli_paths.metadata, "files", return_value=[package_file]):
                self.assertEqual(cli.bundled_resource_root(), data_root.resolve())


if __name__ == "__main__":
    unittest.main()
