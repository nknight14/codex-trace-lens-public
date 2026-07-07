import importlib.util
import json
import os
import pathlib
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request


ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "serve_codex_trace_ui.py"
sys.path.insert(0, str(ROOT / "scripts"))
SPEC = importlib.util.spec_from_file_location("serve_codex_trace_ui", SCRIPT)
server = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(server)


class ServeCodexTraceUiTests(unittest.TestCase):
    def test_health_reports_event_count_and_latest_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            logs_dir = root / "logs"
            sessions_dir = root / "sessions"
            logs_dir.mkdir()
            sessions_dir.mkdir()
            trace_path = logs_dir / "codex-run-demo.jsonl"
            trace_path.write_text(
                '{"type":"thread.started"}\n{"type":"turn.completed","usage":{"input_tokens":1}}\n',
                encoding="utf-8",
            )
            state = server.TraceIndexState(logs_dir, logs_dir / "index.html", refresh_seconds=2)

            changed = state.render_if_changed(force=True)
            health = state.health()
            html = (logs_dir / "index.html").read_text(encoding="utf-8")

        self.assertTrue(changed)
        self.assertTrue(health["ok"])
        self.assertEqual(health["runCount"], 1)
        self.assertEqual(health["totalRunCount"], 1)
        self.assertEqual(health["truncatedRunCount"], 0)
        self.assertEqual(health["eventCount"], 2)
        self.assertEqual(health["latestSource"], "codex-run-demo.jsonl")
        self.assertEqual(health["logsDir"], str(logs_dir))
        self.assertEqual(health["server"], "codex-trace-lens")
        self.assertTrue(health["viewerVersion"])
        self.assertIn('"runsEndpoint": "/api/runs"', html)
        self.assertIn('"threadTurnsEndpoint": "/api/thread-turns/"', html)
        self.assertNotIn('src="./viewer-live.js"', html)
        self.assertNotIn('"source": "codex-run-demo.jsonl"', html)

    def test_max_runs_limits_embedded_runs_and_reports_truncation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            logs_dir = root / "logs"
            logs_dir.mkdir()
            older = logs_dir / "codex-run-older.jsonl"
            middle = logs_dir / "codex-run-middle.jsonl"
            newer = logs_dir / "codex-run-newer.jsonl"
            for path in (older, middle, newer):
                path.write_text('{"type":"thread.started"}\n', encoding="utf-8")
            for stamp, path in enumerate((older, middle, newer), start=1):
                path.touch()
                os.utime(path, (stamp, stamp))
            state = server.TraceIndexState(logs_dir, logs_dir / "index.html", refresh_seconds=2, max_runs=2)

            state.render_if_changed(force=True)
            health = state.health()
            html = (logs_dir / "index.html").read_text(encoding="utf-8")
            payload = state.runs_payload()

        self.assertEqual(health["runCount"], 2)
        self.assertEqual(health["totalRunCount"], 3)
        self.assertEqual(health["truncatedRunCount"], 1)
        self.assertEqual([row["source"] for row in payload["runs"]], ["codex-run-newer.jsonl", "codex-run-middle.jsonl"])
        self.assertNotIn('"source": "codex-run-older.jsonl"', html)
        self.assertIn('"truncatedRunCount": 1', html)

    def test_parse_cache_reuses_unchanged_file_parse(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            logs_dir = root / "logs"
            logs_dir.mkdir()
            trace_path = logs_dir / "codex-run-demo.jsonl"
            trace_path.write_text('{"type":"thread.started"}\n', encoding="utf-8")
            state = server.TraceIndexState(logs_dir, logs_dir / "index.html", refresh_seconds=2)
            original_load_events = server.renderer.load_events
            calls = []
            try:
                def counted(path):
                    calls.append(path.name)
                    return original_load_events(path)

                server.renderer.load_events = counted
                state.render_if_changed(force=True)
                state.render_if_changed(force=True)
                state.run_for_source(trace_path)
                state.run_for_source(trace_path)
                trace_path.write_text('{"type":"thread.started"}\n{"type":"turn.completed"}\n', encoding="utf-8")
                state.run_for_source(trace_path)
            finally:
                server.renderer.load_events = original_load_events

        self.assertEqual(calls, ["codex-run-demo.jsonl", "codex-run-demo.jsonl"])

    def test_health_aliases_are_served_over_http(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            logs_dir = root / "logs"
            logs_dir.mkdir()
            trace_path = logs_dir / "codex-run-demo.jsonl"
            trace_path.write_text('{"type":"thread.started"}\n', encoding="utf-8")
            state = server.TraceIndexState(logs_dir, logs_dir / "index.html", refresh_seconds=2)
            state.render_if_changed(force=True)
            handler = server.make_handler(state)
            handler.log_message = lambda *_args: None
            httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{httpd.server_address[1]}"
                payloads = []
                for path in ("/health", "/api/health"):
                    with urllib.request.urlopen(f"{base}{path}", timeout=3) as response:
                        self.assertEqual(response.status, 200)
                        payloads.append(json.loads(response.read().decode("utf-8")))
            finally:
                httpd.shutdown()
                httpd.server_close()
                thread.join(timeout=3)

        self.assertEqual(payloads[0]["eventCount"], 1)
        self.assertEqual(payloads[1]["eventCount"], 1)
        self.assertEqual(payloads[0]["logsDir"], str(logs_dir))
        self.assertEqual(payloads[1]["logsDir"], str(logs_dir))
        self.assertEqual(payloads[0]["latestSource"], "codex-run-demo.jsonl")
        self.assertEqual(payloads[1]["latestSource"], "codex-run-demo.jsonl")
        self.assertEqual(payloads[0]["server"], "codex-trace-lens")

    def test_viewer_assets_are_served_over_http(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            logs_dir = root / "logs"
            logs_dir.mkdir()
            state = server.TraceIndexState(logs_dir, logs_dir / "index.html", refresh_seconds=2)
            state.render_if_changed(force=True)
            handler = server.make_handler(state)
            handler.log_message = lambda *_args: None
            httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{httpd.server_address[1]}"
                with urllib.request.urlopen(f"{base}/viewer-live.js", timeout=3) as response:
                    self.assertEqual(response.status, 200)
                    content_type = response.headers.get("Content-Type", "")
                    content = response.read().decode("utf-8")
            finally:
                httpd.shutdown()
                httpd.server_close()
                thread.join(timeout=3)

        self.assertIn("TraceViewerLive", content)
        self.assertIn("javascript", content_type)

    def test_run_index_and_detail_are_served_over_http(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            logs_dir = root / "logs"
            logs_dir.mkdir()
            trace_path = logs_dir / "codex-run-demo.jsonl"
            trace_path.write_text(
                '{"type":"trace_lens.meta","payload":{"cwd":"<repo>","permission_profile":"inspect"}}\n'
                '{"type":"thread.started"}\n',
                encoding="utf-8",
            )
            state = server.TraceIndexState(logs_dir, logs_dir / "index.html", refresh_seconds=2)
            state.render_if_changed(force=True)
            handler = server.make_handler(state)
            handler.log_message = lambda *_args: None
            httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{httpd.server_address[1]}"
                with urllib.request.urlopen(f"{base}/api/runs", timeout=3) as response:
                    index_payload = json.loads(response.read().decode("utf-8"))
                with urllib.request.urlopen(f"{base}/api/run/codex-run-demo.jsonl", timeout=3) as response:
                    detail_payload = json.loads(response.read().decode("utf-8"))
            finally:
                httpd.shutdown()
                httpd.server_close()
                thread.join(timeout=3)

        self.assertEqual(index_payload["schema_version"], "codex.trace.runs.index.v1")
        self.assertEqual(index_payload["runs"][0]["source"], "codex-run-demo.jsonl")
        self.assertEqual(index_payload["runs"][0]["eventCount"], 2)
        self.assertEqual(index_payload["runs"][0]["traceMeta"]["permissionProfile"], "inspect")
        self.assertEqual(detail_payload["schema_version"], "codex.trace.run.detail.v1")
        self.assertEqual(len(detail_payload["run"]["events"]), 2)

    def test_run_detail_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            logs_dir = root / "logs"
            logs_dir.mkdir()
            state = server.TraceIndexState(logs_dir, logs_dir / "index.html", refresh_seconds=2)
            self.assertIsNone(state.source_path("../secret.jsonl"))
            self.assertIsNone(state.source_path("nested%2Fsecret.jsonl"))

    def test_sessions_rollout_imports_index_and_auto_loaded_detail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            logs_dir = root / "logs"
            logs_dir.mkdir()
            sessions_dir = ROOT / "examples" / "fixtures" / "codex-sessions-rollout"
            state = server.TraceIndexState(
                logs_dir,
                logs_dir / "index.html",
                refresh_seconds=2,
                sessions_dir=sessions_dir,
                session_days=0,
                codex_state_db=root / "missing-state.sqlite",
            )

            payload = state.runs_payload()
            main_row = next(row for row in payload["runs"] if row["traceMeta"].get("threadId") == "thread-main-1")
            record = state.source_record(main_row["source"])
            detail = state.run_for_record(record)

        self.assertEqual([row["source"] for row in payload["runs"]], ["session:main.jsonl"])
        self.assertEqual(main_row["source"], "session:main.jsonl")
        self.assertEqual(main_row["label"], "Main session · 17:11")
        self.assertEqual(main_row["subtitle"], "<repo> · main · 17:11 · #main-1")
        self.assertEqual(main_row["traceMeta"]["sourceKind"], "codex-session")
        self.assertEqual(main_row["traceMeta"]["taskTitle"], "Main session · 17:11")
        self.assertEqual(main_row["traceMeta"]["subtitle"], "<repo> · main · 17:11 · #main-1")
        self.assertEqual(main_row["traceMeta"]["usageAggregation"], "rollout_latest_total_token_usage")
        child_rollouts = main_row["traceMeta"]["childRollouts"]
        self.assertEqual([child["nickname"] for child in child_rollouts], ["Herschel", "Archimedes"])
        self.assertEqual([child["role"] for child in child_rollouts], ["explorer", "explorer"])
        self.assertEqual([child["usage"]["input_tokens"] for child in child_rollouts], [48993, 48849])
        self.assertEqual(main_row["project"], "<repo>")
        self.assertEqual(main_row["lifecycle"]["state"], "running")
        self.assertEqual(main_row["lifecycle"]["label"], "Active")
        self.assertEqual(main_row["usage"]["input_tokens"], 188047)
        self.assertEqual(detail["traceMeta"]["threadId"], "thread-main-1")
        self.assertEqual(detail["eventCount"], 3)
        self.assertGreater(len(detail["events"]), detail["eventCount"])
        self.assertTrue(any(event["type"] == "trace_lens.meta" for event in detail["events"]))
        self.assertTrue(any(event.get("item", {}).get("type") == "token_count" and event.get("usage", {}).get("input_tokens") == 188047 for event in detail["events"]))
        self.assertTrue(any(event.get("item", {}).get("type") == "token_count" and event.get("token_total_usage", {}).get("input_tokens") == 159705 for event in detail["events"]))
        self.assertTrue(any(event.get("item", {}).get("type") == "token_count" and event.get("token_last_usage", {}).get("input_tokens") == 27515 for event in detail["events"]))
        self.assertTrue(any(event["type"] == "SubagentStart" and event.get("subagent_type") == "explorer" for event in detail["events"]))
        self.assertTrue(any(event["type"] == "SubagentStop" and event.get("usage", {}).get("input_tokens") == 48849 for event in detail["events"]))

    def test_thread_turns_endpoint_returns_summaries_without_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            logs_dir = root / "logs"
            sessions_dir = root / "sessions"
            logs_dir.mkdir()
            sessions_dir.mkdir()
            (sessions_dir / "main.jsonl").write_text(
                "\n".join(
                    [
                        json.dumps({"timestamp": "2026-07-02T10:00:00Z", "type": "session_meta", "payload": {"id": "thread-main", "cwd": "<repo>", "originator": "Codex Desktop", "thread_source": "user"}}),
                        json.dumps({"timestamp": "2026-07-02T10:00:01Z", "type": "response_item", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "请测试 Trace Lens 的 turn summary endpoint。"}]}}),
                        json.dumps({"timestamp": "2026-07-02T10:00:02Z", "type": "event_msg", "payload": {"type": "task_started", "turn_id": "turn-1", "started_at": "2026-07-02T10:00:02Z"}}),
                        json.dumps({"timestamp": "2026-07-02T10:00:03Z", "type": "response_item", "payload": {"type": "function_call", "name": "shell_command", "call_id": "call-1"}}),
                        json.dumps({"timestamp": "2026-07-02T10:00:04Z", "type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": {"input_tokens": 100, "cached_input_tokens": 40, "output_tokens": 5}}}}),
                        json.dumps({"timestamp": "2026-07-02T10:00:05Z", "type": "event_msg", "payload": {"type": "patch_apply_end", "success": True}}),
                        json.dumps({"timestamp": "2026-07-02T10:00:06Z", "type": "event_msg", "payload": {"type": "task_complete", "turn_id": "turn-1", "completed_at": "2026-07-02T10:00:06Z"}}),
                        json.dumps({"timestamp": "2026-07-02T10:00:06Z", "type": "response_item", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "第二轮不应该混入第一轮 detail。"}]}}),
                        json.dumps({"timestamp": "2026-07-02T10:00:06Z", "type": "event_msg", "payload": {"type": "task_started", "turn_id": "turn-2", "started_at": "2026-07-02T10:00:06Z"}}),
                        json.dumps({"timestamp": "2026-07-02T10:00:07Z", "type": "event_msg", "payload": {"type": "task_complete", "turn_id": "turn-2", "completed_at": "2026-07-02T10:00:07Z"}}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            state = server.TraceIndexState(
                logs_dir,
                logs_dir / "index.html",
                refresh_seconds=2,
                sessions_dir=sessions_dir,
                session_days=0,
                codex_state_db=root / "missing-state.sqlite",
            )

            record = state.source_record("session:main.jsonl")
            run = state.thread_turns_for_record(record)
            self.assertTrue((logs_dir.parent / "turn-index").is_dir())
            state.turns_cache.clear()
            original_turn_scan = server.rollout_turn_summaries_from_file
            server.rollout_turn_summaries_from_file = lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("turn summaries should use persisted index"))
            try:
                disk_cached_run = state.thread_turns_for_record(record)
            finally:
                server.rollout_turn_summaries_from_file = original_turn_scan
            handler = server.make_handler(state)
            handler.log_message = lambda *_args: None
            httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{httpd.server_address[1]}"
                with urllib.request.urlopen(f"{base}/api/thread-turns/session%3Amain.jsonl", timeout=3) as response:
                    http_payload = json.loads(response.read().decode("utf-8"))
                http_turn = http_payload["run"]["turnSummaries"][0]
                turn_key = server.rollout_turn_key(http_turn)
                legacy_turn_key = f"{http_turn['number']}:{http_turn['startMs']}:{int(http_turn['endMs']) - 1000}:"
                detail_url = f"{base}/api/turn/session%3Amain.jsonl?turn={urllib.parse.quote(turn_key, safe='')}"
                legacy_detail_url = f"{base}/api/turn/session%3Amain.jsonl?turn={urllib.parse.quote(legacy_turn_key, safe='')}"
                stream_url = f"{base}/api/stream/turn/session%3Amain.jsonl?turn={urllib.parse.quote(turn_key, safe='')}&since_line=5"
                original_full_scan = server.rollout_events_from_file
                server.rollout_events_from_file = lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("turn detail should use line-range reads"))
                try:
                    with urllib.request.urlopen(detail_url, timeout=3) as response:
                        turn_detail_payload = json.loads(response.read().decode("utf-8"))
                    with urllib.request.urlopen(detail_url, timeout=3) as response:
                        cached_turn_detail_payload = json.loads(response.read().decode("utf-8"))
                    with urllib.request.urlopen(legacy_detail_url, timeout=3) as response:
                        legacy_turn_detail_payload = json.loads(response.read().decode("utf-8"))
                    with urllib.request.urlopen(stream_url, timeout=3) as response:
                        turn_stream_text = response.read().decode("utf-8")
                finally:
                    server.rollout_events_from_file = original_full_scan
            finally:
                httpd.shutdown()
                httpd.server_close()
                thread.join(timeout=3)

        self.assertNotIn("events", run)
        self.assertEqual(run["eventCount"], 10)
        self.assertEqual(run["turns"], 2)
        self.assertEqual(disk_cached_run["turns"], 2)
        self.assertEqual(disk_cached_run["turnSummaries"][0]["turnId"], "turn-1")
        self.assertEqual(run["traceMeta"]["turnSummaryContract"], "server_rollout_turn_summaries_v1")
        turn = run["turnSummaries"][0]
        self.assertEqual(turn["turnId"], "turn-1")
        self.assertEqual(turn["startLine"], 3)
        self.assertEqual(turn["endLine"], 7)
        self.assertEqual(turn["title"], "请测试 Trace Lens 的 turn summary endpoint。")
        self.assertEqual(turn["toolCount"], 1)
        self.assertEqual(turn["fileCount"], 1)
        self.assertEqual(turn["subagentRoles"], [])
        self.assertEqual(turn["coordinationMode"], "execute-only")
        self.assertEqual(turn["usage"]["input_tokens"], 100)
        self.assertEqual(http_payload["schema_version"], "codex.trace.thread.turns.v1")
        self.assertEqual(http_payload["run"]["turnSummaries"][0]["turnId"], "turn-1")
        self.assertEqual(http_payload["run"]["turnSummaries"][0]["coordinationMode"], "execute-only")
        self.assertNotIn("events", http_payload["run"])
        self.assertEqual(turn_detail_payload["schema_version"], "codex.trace.thread.turn.detail.v1")
        self.assertEqual(turn_detail_payload["run"]["turns"], 1)
        self.assertEqual(turn_detail_payload["run"]["turnSummaries"][0]["turnId"], "turn-1")
        self.assertEqual(turn_detail_payload["run"]["traceMeta"]["turnDetailContract"], "server_rollout_turn_detail_v1")
        self.assertIn("events", turn_detail_payload["run"])
        self.assertLess(len(turn_detail_payload["run"]["events"]), run["eventCount"])
        self.assertTrue(all(3 <= int(event.get("_line_number") or 0) <= 7 for event in turn_detail_payload["run"]["events"]))
        self.assertNotIn(
            "第二轮",
            json.dumps(turn_detail_payload["run"]["events"], ensure_ascii=False),
        )
        self.assertEqual(cached_turn_detail_payload["run"]["turnSummaries"][0]["turnId"], "turn-1")
        self.assertEqual(legacy_turn_detail_payload["run"]["turnSummaries"][0]["turnId"], "turn-1")
        self.assertIn("event: turn-events", turn_stream_text)
        self.assertIn("event: turn-summary", turn_stream_text)
        self.assertIn("event: turn-closed", turn_stream_text)
        stream_event_payload = json.loads(turn_stream_text.split("event: turn-events", 1)[1].split("data: ", 1)[1].split("\n\n", 1)[0])
        self.assertTrue(stream_event_payload["events"])
        self.assertTrue(all(int(event.get("_line_number") or 0) > 5 for event in stream_event_payload["events"]))
        self.assertEqual(stream_event_payload["lastLine"], 7)
        self.assertEqual(len(state.turn_detail_cache), 2)

    def test_turn_stream_since_line_keeps_line_less_synthetic_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            logs_dir = root / "logs"
            logs_dir.mkdir()
            state = server.TraceIndexState(
                logs_dir,
                logs_dir / "index.html",
                refresh_seconds=2,
                sessions_dir=root / "missing-sessions",
                codex_state_db=root / "missing-state.sqlite",
            )
            record = {"kind": "session", "source": "session:synthetic.jsonl"}

            def fake_turn_detail(_record, _turn_key):
                return {
                    "source": "session:synthetic.jsonl",
                    "eventCount": 3,
                    "turnSummaries": [
                        {"number": 1, "turnId": "turn-1", "startMs": 1000, "endMs": 2000, "open": True},
                    ],
                    "events": [
                        {"type": "turn.started", "_line_number": 3},
                        {"type": "SubagentStart", "thread_id": "child-thread", "subagent_type": "explorer"},
                        {"type": "item.completed", "_line_number": 4},
                    ],
                }

            state.turn_detail_for_record = fake_turn_detail
            snapshot = state.turn_stream_snapshot_for_record(record, "id:turn-1", since_line=3)

        self.assertIsNotNone(snapshot)
        self.assertEqual([event["type"] for event in snapshot["events"]], ["SubagentStart", "item.completed"])
        self.assertEqual(snapshot["lastLine"], 4)

    def test_planner_artifact_attaches_declared_evidence_to_turn(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            logs_dir = root / "logs"
            sessions_dir = root / "sessions"
            logs_dir.mkdir()
            sessions_dir.mkdir()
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
                    "summary": "Plan the implementation wave and review gate.",
                    "planner_role": "planner",
                    "scheduler_profile": "packed",
                    "work_packages": [
                        {
                            "id": "wp-implement",
                            "title": "Apply the scoped patch.",
                            "kind": "execute",
                            "owner_hint": "mech-executor",
                            "allowed_paths": ["codex_trace_lens/server/planner_artifacts.py"],
                            "forbidden_paths": ["tools/codex-trace-viewer/app.js"],
                            "depends_on": [],
                            "risk": "medium",
                            "dod": ["Focused test passes."],
                            "verification": ["python scripts/check.py --level quick"],
                            "stop_conditions": ["Stop on repeated test failure."],
                        }
                    ],
                    "write_leases": [
                        {
                            "package_id": "wp-implement",
                            "owner": "mech-executor",
                            "paths": ["codex_trace_lens/server/planner_artifacts.py"],
                            "forbidden_paths": ["tools/codex-trace-viewer/app.js"],
                        }
                    ],
                    "parallel_write": {
                        "work_package_plan_count": 1,
                        "write_lease_count": 1,
                        "parallel_write_package_count": 1,
                        "write_conflict_count": 0,
                        "main_unplanned_edit_count": 0,
                        "review_after_parallel_write_count": 0,
                    },
                    "waves": [{"id": "wave-1", "profile": "packed", "work_packages": ["wp-implement"]}],
                },
            }
            (sessions_dir / "main.jsonl").write_text(
                "\n".join(
                    [
                        json.dumps({"timestamp": "2026-07-02T10:00:00Z", "type": "session_meta", "payload": {"id": "thread-main", "cwd": "<repo>"}}),
                        json.dumps({"timestamp": "2026-07-02T10:00:01Z", "type": "response_item", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "实现 planner artifact 挂载。"}]}}),
                        json.dumps({"timestamp": "2026-07-02T10:00:02Z", "type": "event_msg", "payload": {"type": "task_started", "turn_id": "turn-1", "started_at": "2026-07-02T10:00:02Z"}}),
                        json.dumps({"timestamp": "2026-07-02T10:00:03Z", "type": "planner_artifact", "payload": planner_artifact}),
                        json.dumps({"timestamp": "2026-07-02T10:00:04Z", "type": "event_msg", "payload": {"type": "task_complete", "turn_id": "turn-1", "completed_at": "2026-07-02T10:00:04Z"}}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            state = server.TraceIndexState(
                logs_dir,
                logs_dir / "index.html",
                refresh_seconds=2,
                sessions_dir=sessions_dir,
                session_days=0,
                codex_state_db=root / "missing-state.sqlite",
            )

            record = state.source_record("session:main.jsonl")
            run = state.thread_turns_for_record(record)
            turn = run["turnSummaries"][0]
            detail = state.turn_detail_for_record(record, server.rollout_turn_key(turn))

        self.assertEqual(turn["turnId"], "turn-1")
        self.assertEqual(turn["declaredEvidenceCount"], 1)
        self.assertEqual(turn["plannerArtifactCount"], 1)
        artifact_summary = turn["declaredEvidence"]["plannerArtifacts"][0]
        self.assertEqual(artifact_summary["sourceLayer"], "declared")
        self.assertEqual(artifact_summary["matrixVersion"], "2026-07")
        self.assertEqual(artifact_summary["workPackageCount"], 1)
        self.assertEqual(artifact_summary["writeLeaseCount"], 1)
        self.assertEqual(artifact_summary["parallelWritePackageCount"], 1)
        self.assertEqual(artifact_summary["writeConflictCount"], 0)
        self.assertEqual(artifact_summary["summary"], "Plan the implementation wave and review gate.")
        self.assertTrue(any(event["type"] == "planner_artifact" and event.get("declared_source_layer") == "declared" for event in detail["events"]))

    def test_turn_membership_fallbacks_use_turn_id_and_half_open_windows(self):
        start_ms = server.iso_to_epoch_ms("2026-07-02T10:00:00Z")
        end_ms = server.iso_to_epoch_ms("2026-07-02T10:00:10Z")
        turn = {
            "turnId": "turn-1",
            "startMs": start_ms,
            "endMs": end_ms,
            "startLine": 0,
            "endLine": 0,
        }

        self.assertTrue(
            server.event_belongs_to_turn(
                {"turn_id": "turn-1", "timestamp": "2026-07-02T10:00:10Z"},
                turn,
                start_ms,
                end_ms,
            )
        )
        self.assertFalse(
            server.event_belongs_to_turn(
                {"turn_id": "turn-2", "timestamp": "2026-07-02T10:00:05Z"},
                turn,
                start_ms,
                end_ms,
            )
        )
        self.assertTrue(
            server.event_belongs_to_turn(
                {"type": "SubagentStart", "_captured_at": "2026-07-02T10:00:00Z"},
                turn,
                start_ms,
                end_ms,
            )
        )
        self.assertTrue(
            server.event_belongs_to_turn(
                {"type": "SubagentStop", "_captured_at": "2026-07-02T10:00:09Z"},
                turn,
                start_ms,
                end_ms,
            )
        )
        self.assertFalse(
            server.event_belongs_to_turn(
                {"type": "SubagentStop", "_captured_at": "2026-07-02T10:00:10Z"},
                turn,
                start_ms,
                end_ms,
            )
        )

    def test_include_project_filters_desktop_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            logs_dir = root / "logs"
            sessions_dir = root / "sessions"
            logs_dir.mkdir()
            sessions_dir.mkdir()
            (sessions_dir / "keep.jsonl").write_text(
                json.dumps(
                    {
                        "timestamp": "2026-07-02T10:00:00Z",
                        "type": "session_meta",
                        "payload": {
                            "id": "thread-keep",
                            "cwd": "C:/work/keep-project",
                            "originator": "Codex Desktop",
                            "thread_source": "user",
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            (sessions_dir / "hide.jsonl").write_text(
                json.dumps(
                    {
                        "timestamp": "2026-07-02T10:01:00Z",
                        "type": "session_meta",
                        "payload": {
                            "id": "thread-hide",
                            "cwd": "C:/work/private-project",
                            "originator": "Codex Desktop",
                            "thread_source": "user",
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            state = server.TraceIndexState(
                logs_dir,
                logs_dir / "index.html",
                refresh_seconds=2,
                sessions_dir=sessions_dir,
                session_days=0,
                include_projects=["keep-project"],
            )

            payload = state.runs_payload()
            health = state.health()

        self.assertEqual([row["project"] for row in payload["runs"]], ["keep-project"])
        self.assertEqual(payload["meta"]["projectFilter"], ["keep-project"])
        self.assertEqual(health["projectFilter"], ["keep-project"])

    def test_matching_captured_trace_is_nested_under_desktop_thread(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            logs_dir = root / "logs"
            sessions_dir = root / "sessions"
            logs_dir.mkdir()
            sessions_dir.mkdir()
            (logs_dir / "codex-run-matching.jsonl").write_text(
                json.dumps({"type": "trace_lens.meta", "payload": {"cwd": "<repo>", "permission_profile": "inspect"}})
                + "\n"
                + json.dumps({"type": "thread.started", "thread_id": "thread-main"})
                + "\n",
                encoding="utf-8",
            )
            (logs_dir / "codex-run-orphan.jsonl").write_text(
                json.dumps({"type": "trace_lens.meta", "payload": {"cwd": "<repo>", "permission_profile": "inspect"}})
                + "\n"
                + json.dumps({"type": "thread.started", "thread_id": "thread-orphan"})
                + "\n",
                encoding="utf-8",
            )
            (sessions_dir / "main.jsonl").write_text(
                json.dumps(
                    {
                        "timestamp": "2026-07-02T10:00:00Z",
                        "type": "session_meta",
                        "payload": {
                            "id": "thread-main",
                            "cwd": "<repo>",
                            "originator": "Codex Desktop",
                            "thread_source": "user",
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            state = server.TraceIndexState(
                logs_dir,
                logs_dir / "index.html",
                refresh_seconds=2,
                sessions_dir=sessions_dir,
                session_days=0,
                codex_state_db=root / "missing-state.sqlite",
            )

            payload = state.runs_payload()
            sources = [row["source"] for row in payload["runs"]]
            orphan = next(row for row in payload["runs"] if row["source"] == "codex-run-orphan.jsonl")

        self.assertIn("session:main.jsonl", sources)
        self.assertIn("codex-run-orphan.jsonl", sources)
        self.assertNotIn("codex-run-matching.jsonl", sources)
        self.assertEqual(orphan["traceMeta"]["threadId"], "thread-orphan")

    def test_canonical_codex_thread_registry_controls_sidebar_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            logs_dir = root / "logs"
            sessions_dir = root / "sessions"
            logs_dir.mkdir()
            sessions_dir.mkdir()
            db_path = root / "state_5.sqlite"
            index_path = root / "session_index.jsonl"
            (logs_dir / "codex-run-linked.jsonl").write_text(
                json.dumps(
                    {
                        "type": "trace_lens.meta",
                        "payload": {
                            "cwd": "<repo>",
                            "capture_kind": "controlled-run",
                            "parent_thread_id": "thread-main",
                            "model": "gpt-test",
                            "reasoning": "low",
                        },
                    }
                )
                + "\n"
                + json.dumps({"type": "thread.started", "thread_id": "thread-capture-runtime"})
                + "\n",
                encoding="utf-8",
            )
            connection = sqlite3.connect(db_path)
            try:
                connection.execute(
                    """
                    create table threads (
                        id text primary key,
                        rollout_path text,
                        created_at integer,
                        updated_at integer,
                        source text,
                        cwd text,
                        title text,
                        tokens_used integer,
                        thread_source text,
                        agent_nickname text,
                        agent_role text,
                        first_user_message text,
                        model text,
                        reasoning_effort text
                    )
                    """
                )
                main_path = sessions_dir / "main.jsonl"
                capture_path = sessions_dir / "capture.jsonl"
                child_path = sessions_dir / "child.jsonl"
                child_source = json.dumps(
                    {
                        "subagent": {
                            "thread_spawn": {
                                "parent_thread_id": "thread-main",
                                "agent_role": "explorer",
                                "agent_nickname": "Curie",
                            }
                        }
                    }
                )
                rows = [
                    ("thread-main", str(main_path), 10, 40, "vscode", "<repo>", "Long first message", 1000, "user", None, None, "Long first message", "gpt-5.5", "xhigh"),
                    ("thread-capture", str(capture_path), 20, 30, "exec", "<repo>", "This is a controlled capture", 200, "user", None, None, "This is a controlled capture", "gpt-5.4-mini", "low"),
                    ("thread-child", str(child_path), 25, 35, child_source, "<repo>", "Child task", 50, "subagent", "Curie", "explorer", "Child task", "gpt-5.4-mini", "low"),
                ]
                connection.executemany(
                    "insert into threads values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    rows,
                )
                connection.commit()
            finally:
                connection.close()
            index_path.write_text(
                json.dumps({"id": "thread-main", "thread_name": "制定 Codex 子代理方案"}) + "\n",
                encoding="utf-8",
            )
            main_path.write_text(
                json.dumps({"timestamp": "2026-07-02T10:00:00Z", "type": "session_meta", "payload": {"id": "thread-main", "cwd": "<repo>", "originator": "Codex Desktop", "thread_source": "user"}})
                + "\n",
                encoding="utf-8",
            )
            capture_path.write_text(
                json.dumps({"timestamp": "2026-07-02T10:01:00Z", "type": "session_meta", "payload": {"id": "thread-capture", "cwd": "<repo>", "originator": "Codex Desktop", "thread_source": "user"}})
                + "\n",
                encoding="utf-8",
            )
            child_path.write_text(
                json.dumps(
                    {
                        "timestamp": "2026-07-02T10:02:00Z",
                        "type": "session_meta",
                        "payload": {
                            "id": "thread-child",
                            "cwd": "<repo>",
                            "originator": "Codex Desktop",
                            "thread_source": "subagent",
                            "source": json.loads(child_source),
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            state = server.TraceIndexState(
                logs_dir,
                logs_dir / "index.html",
                refresh_seconds=2,
                sessions_dir=sessions_dir,
                session_days=0,
                codex_state_db=db_path,
                codex_session_index=index_path,
            )

            payload = state.runs_payload()
            row = payload["runs"][0]
            detail_record = state.source_record(row["source"])
            detail = state.run_for_record(detail_record)

        self.assertEqual([item["source"] for item in payload["runs"]], ["thread:thread-main"])
        self.assertEqual(row["label"], "制定 Codex 子代理方案")
        self.assertIn("#d-main", row["subtitle"])
        self.assertNotIn("##", row["subtitle"])
        self.assertNotIn("##", row["traceMeta"]["subtitle"])
        self.assertEqual(row["traceMeta"]["codexThreadCategory"], "conversation")
        self.assertEqual(row["traceMeta"]["codexSource"], "vscode")
        self.assertEqual(row["traceMeta"]["linkedCaptures"][0]["source"], "codex-run-linked.jsonl")
        self.assertEqual(row["traceMeta"]["linkedCaptures"][0]["captureKind"], "controlled-run")
        self.assertEqual(detail["traceMeta"]["childRollouts"][0]["role"], "explorer")
        self.assertEqual(detail["traceMeta"]["childRollouts"][0]["model"], "gpt-5.4-mini")
        self.assertEqual(detail["traceMeta"]["childRollouts"][0]["reasoning"], "low")

    def test_state_registry_threads_are_primary_index_without_rollout_scan_hit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            logs_dir = root / "logs"
            sessions_dir = root / "sessions"
            logs_dir.mkdir()
            sessions_dir.mkdir()
            db_path = root / "state_5.sqlite"
            connection = sqlite3.connect(db_path)
            try:
                connection.execute(
                    """
                    create table threads (
                        id text primary key,
                        rollout_path text,
                        created_at integer,
                        updated_at integer,
                        source text,
                        cwd text,
                        title text,
                        tokens_used integer,
                        thread_source text,
                        agent_nickname text,
                        agent_role text,
                        first_user_message text,
                        model text,
                        reasoning_effort text,
                        archived integer,
                        updated_at_ms integer,
                        recency_at_ms integer,
                        cli_version text
                    )
                    """
                )
                rows = [
                    (
                        "thread-alpha",
                        str(root / "missing-alpha.jsonl"),
                        100,
                        200,
                        "vscode",
                        "C:/work/alpha-project",
                        "Alpha planning thread",
                        0,
                        "user",
                        None,
                        None,
                        "Alpha first user message",
                        "gpt-5.5",
                        "xhigh",
                        0,
                        200000,
                        200000,
                        "0.142.5",
                    ),
                    (
                        "thread-beta",
                        str(root / "missing-beta.jsonl"),
                        100,
                        300,
                        "vscode",
                        "C:/work/beta-project",
                        "Beta work thread",
                        0,
                        "user",
                        None,
                        None,
                        "Beta first user message",
                        "gpt-5.5",
                        "xhigh",
                        0,
                        300000,
                        300000,
                        "0.142.5",
                    ),
                    (
                        "thread-archived",
                        str(root / "missing-archived.jsonl"),
                        100,
                        400,
                        "vscode",
                        "C:/work/hidden-project",
                        "Archived thread",
                        0,
                        "user",
                        None,
                        None,
                        "Archived first user message",
                        "gpt-5.5",
                        "xhigh",
                        1,
                        400000,
                        400000,
                        "0.142.5",
                    ),
                ]
                connection.executemany(
                    "insert into threads values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    rows,
                )
                connection.commit()
            finally:
                connection.close()
            state = server.TraceIndexState(
                logs_dir,
                logs_dir / "index.html",
                refresh_seconds=2,
                sessions_dir=sessions_dir,
                codex_state_db=db_path,
            )

            payload = state.runs_payload()
            sources = [row["source"] for row in payload["runs"]]
            projects = [row["project"] for row in payload["runs"]]
            beta_record = state.source_record("thread:thread-beta")
            beta_detail = state.run_for_record(beta_record)

        self.assertEqual(sources, ["thread:thread-beta", "thread:thread-alpha"])
        self.assertEqual(projects, ["beta-project", "alpha-project"])
        self.assertEqual(payload["meta"]["totalRunCount"], 2)
        self.assertEqual(beta_detail["source"], "thread:thread-beta")
        self.assertEqual(beta_detail["traceMeta"]["threadId"], "thread-beta")
        self.assertTrue(any(event["type"] == "trace_lens.meta" for event in beta_detail["events"]))

    def test_rollout_task_title_extracts_user_request_and_skips_low_information_ack(self):
        text = (
            "# Files mentioned by the user:\n"
            "## screenshot.png: C:/Temp/screenshot.png\n\n"
            "## My request for Codex:\n"
            "把 session 列表改成任务标题优先，并把项目和 agent 信息放到副标题。\n"
            "<image path=\"C:/Temp/screenshot.png\">ignored</image>"
        )

        title = server.extract_task_title_from_text(text)
        ack = server.extract_task_title_from_text("可以")
        auto = server.extract_task_title_from_text("auto")
        safety_only = server.extract_task_title_from_text("Do not edit files.")
        structured = server.extract_task_title_from_text('{"agent_path":"abc","status":{"completed":true}}')
        delegated = server.extract_task_title_from_text(
            "只读任务。工作目录是 C:\\work\\repo。用户要确认 session 命名是否清楚。"
        )
        wrapper = server.extract_task_title_from_text(
            "Permission profile: full. Perform only the requested task.\n\n"
            "Phase 0 concurrency trace sample B. This is trace-shape sampling."
        )
        notification = server.extract_task_title_from_text(
            '<subagent_notification> {"agent_path":"abc","status":{"completed":"done"}}'
        )
        safety_then_task = server.extract_task_title_from_text("请不要编辑文件。基于两个报告判断是否足够。")
        file_extension = server.extract_task_title_from_text("inspect README.md only. Return one command example.")
        path_metadata = server.extract_task_title_from_text(
            "工作目录: C:\\work\\demo-project\n"
            "用户要求继续优化 Desktop summary 视图。"
        )

        self.assertEqual(title, "把 session 列表改成任务标题优先，并把项目和 agent 信息放到副标题。")
        self.assertEqual(ack, "")
        self.assertEqual(auto, "")
        self.assertEqual(safety_only, "")
        self.assertEqual(structured, "")
        self.assertEqual(delegated, "用户要确认 session 命名是否清楚。")
        self.assertEqual(wrapper, "Phase 0 concurrency trace sample B.")
        self.assertEqual(notification, "")
        self.assertEqual(safety_then_task, "基于两个报告判断是否足够。")
        self.assertEqual(file_extension, "inspect README.md only.")
        self.assertEqual(path_metadata, "用户要求继续优化 Desktop summary 视图。")

    def test_parent_rollout_index_uses_completed_child_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            logs_dir = root / "logs"
            sessions_dir = root / "sessions"
            logs_dir.mkdir()
            sessions_dir.mkdir()
            (sessions_dir / "main.jsonl").write_text(
                json.dumps(
                    {
                        "timestamp": "2026-07-02T10:00:00Z",
                        "type": "session_meta",
                        "payload": {
                            "id": "thread-main",
                            "cwd": "<repo>",
                            "originator": "Codex Desktop",
                            "thread_source": "user",
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            (sessions_dir / "child.jsonl").write_text(
                json.dumps(
                    {
                        "timestamp": "2026-07-02T10:00:02Z",
                        "type": "session_meta",
                        "payload": {
                            "id": "thread-child",
                            "cwd": "<repo>",
                            "originator": "Codex Desktop",
                            "thread_source": "agent",
                            "source": {
                                "subagent": {
                                    "thread_spawn": {
                                        "parent_thread_id": "thread-main",
                                        "agent_role": "explorer",
                                        "agent_nickname": "Curie",
                                    }
                                }
                            },
                        },
                    }
                )
                + "\n"
                + json.dumps(
                    {
                        "timestamp": "2026-07-02T10:00:10Z",
                        "type": "event_msg",
                        "payload": {
                            "type": "token_count",
                            "info": {
                                "total_token_usage": {"input_tokens": 100, "output_tokens": 5},
                                "last_token_usage": {"input_tokens": 100, "output_tokens": 5},
                            },
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            state = server.TraceIndexState(
                logs_dir,
                logs_dir / "index.html",
                refresh_seconds=2,
                sessions_dir=sessions_dir,
                session_days=0,
                codex_state_db=root / "missing-state.sqlite",
            )

            payload = state.runs_payload()
            main_row = next(row for row in payload["runs"] if row["traceMeta"].get("threadId") == "thread-main")

        self.assertEqual(main_row["lifecycle"]["state"], "running")
        self.assertEqual(main_row["lifecycle"]["label"], "Active")
        self.assertIn("child rollout", main_row["lifecycle"]["detail"])

    def test_sessions_source_record_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            logs_dir = root / "logs"
            logs_dir.mkdir()
            sessions_dir = root / "sessions"
            sessions_dir.mkdir()
            state = server.TraceIndexState(logs_dir, logs_dir / "index.html", refresh_seconds=2, sessions_dir=sessions_dir)

            self.assertIsNone(state.source_record("session:../secret.jsonl"))
            self.assertIsNone(state.source_record("session:nested%5Csecret.jsonl"))

    def test_non_local_host_header_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            logs_dir = root / "logs"
            logs_dir.mkdir()
            state = server.TraceIndexState(logs_dir, logs_dir / "index.html", refresh_seconds=2)
            state.render_if_changed(force=True)
            handler = server.make_handler(state)
            handler.log_message = lambda *_args: None
            httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{httpd.server_address[1]}/api/health"
                request = urllib.request.Request(base, headers={"Host": "evil.example"})
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    urllib.request.urlopen(request, timeout=3)
            finally:
                httpd.shutdown()
                httpd.server_close()
                thread.join(timeout=3)

        self.assertEqual(caught.exception.code, 403)
        caught.exception.close()

    def test_signature_tracks_viewer_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            logs_dir = root / "logs"
            logs_dir.mkdir()
            asset_path = root / "app.js"
            asset_path.write_text("one", encoding="utf-8")
            state = server.TraceIndexState(logs_dir, logs_dir / "index.html", refresh_seconds=2)
            original_asset_paths = server.renderer.viewer_asset_paths
            try:
                server.renderer.viewer_asset_paths = lambda: [asset_path]
                first = state.current_signature()
                asset_path.write_text("two-two", encoding="utf-8")
                second = state.current_signature()
            finally:
                server.renderer.viewer_asset_paths = original_asset_paths

        self.assertIn("asset:app.js", [entry[0] for entry in first])
        self.assertNotEqual(first, second)


if __name__ == "__main__":
    unittest.main()
