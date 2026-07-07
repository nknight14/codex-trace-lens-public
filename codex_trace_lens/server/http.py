from __future__ import annotations

import json
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from typing import Any
from urllib.parse import parse_qs, urlparse

from codex_trace_lens import viewer_render as renderer
from codex_trace_lens.server.utils import first_string


def make_handler(state: Any) -> type[BaseHTTPRequestHandler]:
    class TraceHandler(BaseHTTPRequestHandler):
        server_version = "CodexTraceLive/1.0"
        allowed_hosts = {"127.0.0.1", "localhost", "::1"}

        def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
            if not self.is_allowed_host():
                self.send_error(HTTPStatus.FORBIDDEN, "Forbidden host")
                return
            parsed = urlparse(self.path)
            if parsed.path in {"", "/", "/index.html"}:
                self.serve_index()
            elif parsed.path == "/favicon.ico":
                self.serve_empty_icon()
            elif self.is_viewer_asset_path(parsed.path):
                self.serve_viewer_asset(parsed.path)
            elif parsed.path == "/events":
                self.serve_events()
            elif parsed.path in {"/health", "/api/health"}:
                self.serve_health()
            elif parsed.path == "/api/runs":
                self.serve_runs()
            elif parsed.path.startswith("/api/thread-turns/"):
                self.serve_thread_turns(parsed.path.removeprefix("/api/thread-turns/"))
            elif parsed.path.startswith("/api/stream/turn/"):
                self.serve_turn_stream(parsed.path.removeprefix("/api/stream/turn/"), parsed.query)
            elif parsed.path.startswith("/api/turn/"):
                self.serve_turn_detail(parsed.path.removeprefix("/api/turn/"), parsed.query)
            elif parsed.path.startswith("/api/run/"):
                self.serve_run(parsed.path.removeprefix("/api/run/"))
            else:
                self.send_error(HTTPStatus.NOT_FOUND, "Not found")

        def serve_index(self) -> None:
            try:
                if not state.index_path.is_file():
                    state.render_if_changed(force=True)
                content = state.index_path.read_bytes()
            except Exception as exc:  # pragma: no cover - exercised through integration smoke
                state.record_error(exc)
                self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return

            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def is_viewer_asset_path(self, path: str) -> bool:
            name = path.strip("/")
            if not name or "/" in name:
                return False
            return any(asset.name == name and asset.name != "index.html" for asset in renderer.viewer_asset_paths())

        def serve_viewer_asset(self, path: str) -> None:
            name = path.strip("/")
            asset = next((item for item in renderer.viewer_asset_paths() if item.name == name and item.name != "index.html"), None)
            if asset is None:
                self.send_error(HTTPStatus.NOT_FOUND, "Viewer asset not found")
                return
            try:
                content = asset.read_bytes()
            except OSError as exc:
                state.record_error(exc)
                self.send_error(HTTPStatus.NOT_FOUND, "Viewer asset not found")
                return
            content_type = "application/octet-stream"
            if asset.suffix == ".js":
                content_type = "text/javascript; charset=utf-8"
            elif asset.suffix == ".css":
                content_type = "text/css; charset=utf-8"
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def serve_empty_icon(self) -> None:
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Cache-Control", "max-age=3600")
            self.end_headers()

        def serve_health(self) -> None:
            content = json.dumps(state.health(), ensure_ascii=False).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def serve_runs(self) -> None:
            try:
                payload = state.runs_payload()
            except Exception as exc:  # pragma: no cover - defensive HTTP path
                state.record_error(exc)
                self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return
            self.serve_json(payload)

        def serve_thread_turns(self, source: str) -> None:
            record = state.source_record(source)
            if record is None:
                self.send_error(HTTPStatus.NOT_FOUND, "Thread not found")
                return
            try:
                payload = {
                    "schema_version": "codex.trace.thread.turns.v1",
                    "run": state.thread_turns_for_record(record),
                    "agentProfiles": renderer.load_agent_profiles(),
                }
            except Exception as exc:  # pragma: no cover - defensive HTTP path
                state.record_error(exc)
                self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return
            self.serve_json(payload)

        def serve_turn_detail(self, source: str, query: str) -> None:
            record = state.source_record(source)
            if record is None:
                self.send_error(HTTPStatus.NOT_FOUND, "Thread not found")
                return
            turn_key = first_string((parse_qs(query).get("turn") or [""])[0])
            if not turn_key:
                self.send_error(HTTPStatus.BAD_REQUEST, "Missing turn key")
                return
            try:
                run = state.turn_detail_for_record(record, turn_key)
                if run is None:
                    self.send_error(HTTPStatus.NOT_FOUND, "Turn not found")
                    return
                payload = {
                    "schema_version": "codex.trace.thread.turn.detail.v1",
                    "run": run,
                    "agentProfiles": renderer.load_agent_profiles(),
                }
            except Exception as exc:  # pragma: no cover - defensive HTTP path
                state.record_error(exc)
                self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return
            self.serve_json(payload)

        def serve_turn_stream(self, source: str, query: str) -> None:
            record = state.source_record(source)
            if record is None:
                self.send_error(HTTPStatus.NOT_FOUND, "Thread not found")
                return
            params = parse_qs(query)
            turn_key = first_string((params.get("turn") or [""])[0])
            if not turn_key:
                self.send_error(HTTPStatus.BAD_REQUEST, "Missing turn key")
                return
            since_line = self.safe_query_int((params.get("since_line") or ["0"])[0])
            try:
                snapshot = state.turn_stream_snapshot_for_record(record, turn_key, since_line)
                if snapshot is None:
                    self.send_error(HTTPStatus.NOT_FOUND, "Turn not found")
                    return
            except Exception as exc:  # pragma: no cover - defensive HTTP path
                state.record_error(exc)
                self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return

            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            try:
                self.wfile.write(b": connected\n\n")
                self.write_turn_stream_snapshot(snapshot)
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                return

            last_line = int(snapshot.get("lastLine") or since_line or 0)
            last_event_count = int(snapshot.get("eventCount") or 0)
            last_open = bool(snapshot.get("open"))
            with state.condition:
                last_version = state.version
            if not last_open:
                self.close_connection = True
                return

            while True:
                with state.condition:
                    state.condition.wait(timeout=10)
                    current_version = state.version
                try:
                    if current_version == last_version:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                        continue
                    last_version = current_version
                    snapshot = state.turn_stream_snapshot_for_record(record, turn_key, last_line)
                    if snapshot is None:
                        self.write_sse_event("turn-missing", {"turnKey": turn_key})
                        self.close_connection = True
                        return
                    event_count = int(snapshot.get("eventCount") or 0)
                    is_open = bool(snapshot.get("open"))
                    has_events = bool(snapshot.get("events"))
                    if has_events or event_count != last_event_count or is_open != last_open:
                        self.write_turn_stream_snapshot(snapshot)
                        last_line = max(last_line, int(snapshot.get("lastLine") or 0))
                        last_event_count = event_count
                        last_open = is_open
                    else:
                        self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    if not last_open:
                        self.close_connection = True
                        return
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    return

        def write_turn_stream_snapshot(self, snapshot: dict) -> None:
            summary = {
                "schema_version": snapshot.get("schema_version", "codex.trace.thread.turn.stream.snapshot.v1"),
                "source": snapshot.get("source", ""),
                "turnKey": snapshot.get("turnKey", ""),
                "requestedTurnKey": snapshot.get("requestedTurnKey", ""),
                "lastLine": int(snapshot.get("lastLine") or 0),
                "eventCount": int(snapshot.get("eventCount") or 0),
                "turn": snapshot.get("turn") if isinstance(snapshot.get("turn"), dict) else {},
                "open": bool(snapshot.get("open")),
                "generatedAt": snapshot.get("generatedAt", ""),
                "agentProfiles": snapshot.get("agentProfiles") if isinstance(snapshot.get("agentProfiles"), dict) else {},
            }
            events = snapshot.get("events") if isinstance(snapshot.get("events"), list) else []
            self.write_sse_event(
                "turn-events",
                {
                    "schema_version": "codex.trace.thread.turn.events.delta.v1",
                    "source": summary["source"],
                    "turnKey": summary["turnKey"],
                    "lastLine": summary["lastLine"],
                    "events": events,
                },
            )
            self.write_sse_event("turn-summary", summary)
            if not summary["open"]:
                self.write_sse_event("turn-closed", summary)

        def write_sse_event(self, name: str, payload: dict) -> None:
            data = json.dumps(payload, ensure_ascii=False)
            self.wfile.write(f"event: {name}\ndata: {data}\n\n".encode("utf-8"))

        @staticmethod
        def safe_query_int(value: object) -> int:
            try:
                return max(0, int(value))
            except (TypeError, ValueError):
                return 0

        def serve_run(self, source: str) -> None:
            record = state.source_record(source)
            if record is None:
                self.send_error(HTTPStatus.NOT_FOUND, "Run not found")
                return
            try:
                payload = {
                    "schema_version": "codex.trace.run.detail.v1",
                    "run": state.run_for_record(record),
                    "agentProfiles": renderer.load_agent_profiles(),
                }
            except Exception as exc:  # pragma: no cover - defensive HTTP path
                state.record_error(exc)
                self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return
            self.serve_json(payload)

        def serve_json(self, payload: dict) -> None:
            content = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def serve_events(self) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            self.wfile.write(b": connected\n\n")
            self.wfile.flush()

            with state.condition:
                last_version = state.version

            while True:
                with state.condition:
                    state.condition.wait(timeout=15)
                    current_version = state.version
                    meta = dict(state.meta)
                try:
                    if current_version != last_version:
                        payload = json.dumps(meta, ensure_ascii=False)
                        self.wfile.write(f"event: trace-update\ndata: {payload}\n\n".encode("utf-8"))
                        last_version = current_version
                    else:
                        self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    return

        def log_message(self, format: str, *args: object) -> None:
            sys.stdout.write("%s - %s\n" % (self.log_date_time_string(), format % args))
            sys.stdout.flush()

        def is_allowed_host(self) -> bool:
            host_header = self.headers.get("Host", "")
            if not host_header:
                return True
            raw_host = host_header.rsplit("@", 1)[-1].strip()
            if raw_host.startswith("["):
                host = raw_host[1:].split("]", 1)[0].lower()
            else:
                host = raw_host.split(":", 1)[0].lower()
            return host in self.allowed_hosts

    return TraceHandler
