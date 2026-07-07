"""Serve the Codex Trace Viewer with localhost live reload."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from codex_trace_lens import viewer_render as renderer
from codex_trace_lens.server.http import make_handler
from codex_trace_lens.server.planner_artifacts import (
    planner_artifact_from_envelope,
    planner_artifact_summary,
)
from codex_trace_lens.server.paths import (
    default_codex_session_index,
    default_codex_state_db,
    default_data_home,
    default_logs_dir,
    default_sessions_dir,
)
from codex_trace_lens.server.rollout_turns import (
    event_belongs_to_turn,
    event_sort_key,
    infer_rollout_turn_coordination_mode,
    rollout_turn_key,
    rollout_turn_matches_key,
    rollout_turn_summaries_from_file,
)
from codex_trace_lens.server.utils import (
    first_string,
    normalize_project_filter,
    path_identity_key,
    safe_int,
    strip_windows_extended_prefix,
)
from codex_trace_lens.text_utils import compact_text, iso_to_epoch_ms


DEFAULT_LOGS_DIR = default_logs_dir()
DEFAULT_SESSIONS_DIR = default_sessions_dir()
DEFAULT_CODEX_STATE_DB = default_codex_state_db()
DEFAULT_CODEX_SESSION_INDEX = default_codex_session_index()
DEFAULT_SESSION_DAYS = 2

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


class TraceIndexState:
    def __init__(
        self,
        logs_dir: Path,
        index_path: Path,
        refresh_seconds: float,
        max_runs: int = renderer.DEFAULT_MAX_RUNS,
        sessions_dir: Path | None = None,
        session_days: int = DEFAULT_SESSION_DAYS,
        codex_state_db: Path | None = DEFAULT_CODEX_STATE_DB,
        codex_session_index: Path | None = DEFAULT_CODEX_SESSION_INDEX,
        include_projects: list[str] | None = None,
    ) -> None:
        self.logs_dir = logs_dir
        self.index_path = index_path
        self.refresh_seconds = refresh_seconds
        self.max_runs = max_runs
        self.sessions_dir = sessions_dir
        self.session_days = max(0, session_days)
        self.codex_state_db = codex_state_db
        self.codex_session_index = codex_session_index
        self.include_projects = normalize_project_filter(include_projects)
        self.condition = threading.Condition()
        self.render_lock = threading.Lock()
        self.signature: tuple[tuple[str, int, int], ...] = ()
        self.version = 0
        self.meta: dict = {}
        self.last_error = ""
        self.parse_cache: dict[str, tuple[int, int, dict]] = {}
        self.index_cache: dict[str, tuple[int, int, dict]] = {}
        self.turns_cache: dict[str, tuple[int, int, dict]] = {}
        self.turn_detail_cache: dict[str, tuple[int, int, str, dict]] = {}
        self.turn_index_dir = self.logs_dir.parent / "turn-index"
        self.thread_registry_cache: tuple[tuple[tuple[str, int, int], ...], dict] | None = None

    def jsonl_sources(self) -> list[Path]:
        if not self.logs_dir.is_dir():
            return []
        return renderer.sort_sources(list(self.logs_dir.glob("codex-run-*.jsonl")))

    def session_sources(self) -> list[Path]:
        if not self.sessions_dir or not self.sessions_dir.is_dir():
            return []
        root = self.sessions_dir.resolve()
        direct = list(root.glob("*.jsonl"))
        if direct:
            return renderer.sort_sources(direct)
        today = datetime.now().date()
        paths: list[Path] = []
        for offset in range(self.session_days + 1):
            day = today - timedelta(days=offset)
            day_dir = root / f"{day.year:04d}" / f"{day.month:02d}" / f"{day.day:02d}"
            if day_dir.is_dir():
                paths.extend(day_dir.glob("*.jsonl"))
        return renderer.sort_sources(paths)

    def source_records(self) -> list[dict]:
        records = [
            {"kind": "trace", "source": path.name, "path": path}
            for path in self.jsonl_sources()
        ]
        if self.sessions_dir:
            sessions_root = self.sessions_dir.resolve()
            for path in self.session_sources():
                try:
                    relative = path.resolve().relative_to(sessions_root).as_posix()
                except (OSError, ValueError):
                    continue
                records.append({"kind": "session", "source": f"session:{relative}", "path": path})

        def sort_key(record: dict) -> tuple[int, str]:
            path = record["path"]
            try:
                return (-path.stat().st_mtime_ns, str(record["source"]))
            except OSError:
                return (0, str(record["source"]))

        return sorted(records, key=sort_key)

    def current_signature(self) -> tuple[tuple[str, int, int], ...]:
        entries: list[tuple[str, int, int]] = []
        if self.include_projects:
            entries.append((f"project-filter:{','.join(sorted(self.include_projects))}", 0, 0))
        for record in self.source_records():
            path = record["path"]
            try:
                stat = path.stat()
            except OSError:
                continue
            entries.append((str(record["source"]), stat.st_size, stat.st_mtime_ns))
        for path in renderer.viewer_asset_paths():
            try:
                stat = path.stat()
            except OSError:
                continue
            entries.append((f"asset:{path.name}", stat.st_size, stat.st_mtime_ns))
        for path in [renderer.ROLE_RULES_PATH]:
            try:
                stat = path.stat()
            except OSError:
                continue
            entries.append((f"config:{path.name}", stat.st_size, stat.st_mtime_ns))
        for label, path in [("codex-state", self.codex_state_db), ("codex-session-index", self.codex_session_index)]:
            if not path:
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            entries.append((f"{label}:{path.name}", stat.st_size, stat.st_mtime_ns))
        return tuple(entries)

    def render_if_changed(self, force: bool = False) -> bool:
        with self.render_lock:
            signature = self.current_signature()
            if not force and signature == self.signature:
                return False

            all_sources = self.source_records()
            thread_sources = self.thread_records(all_sources)
            sources, truncated = renderer.limit_runs(thread_sources, self.max_runs)
            self.prune_parse_cache(all_sources)
            run_index = [self.index_for_record(record) for record in sources]
            meta = renderer.default_viewer_meta(
                live=True,
                refresh_seconds=self.refresh_seconds,
                run_count=len(run_index),
                total_run_count=len(thread_sources),
                run_limit=self.max_runs,
                truncated_run_count=truncated,
                live_endpoint="/events",
            )
            meta["transport"] = "sse"
            meta["runsEndpoint"] = "/api/runs"
            meta["runEndpoint"] = "/api/run/"
            meta["threadTurnsEndpoint"] = "/api/thread-turns/"
            meta["turnEndpoint"] = "/api/turn/"
            meta["turnStreamEndpoint"] = "/api/stream/turn/"
            meta["eventCount"] = sum(int(run.get("eventCount") or 0) for run in run_index)
            meta["latestSource"] = thread_sources[0]["source"] if thread_sources else ""
            meta["sessionsDir"] = str(self.sessions_dir) if self.sessions_dir else ""
            meta["sessionDays"] = self.session_days if self.sessions_dir else 0
            meta["projectFilter"] = sorted(self.include_projects)
            html = renderer.build_html_for_runs([], viewer_meta=meta)
            self.index_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self.index_path.with_name(f"{self.index_path.name}.tmp")
            tmp_path.write_text(html, encoding="utf-8")
            tmp_path.replace(self.index_path)

            with self.condition:
                self.signature = signature
                self.version += 1
                self.meta = meta
                self.last_error = ""
                self.condition.notify_all()
            return True

    def runs_payload(self) -> dict:
        all_sources = self.source_records()
        thread_sources = self.thread_records(all_sources)
        sources, truncated = renderer.limit_runs(thread_sources, self.max_runs)
        self.prune_parse_cache(all_sources)
        runs = [self.index_for_record(record) for record in sources]
        with self.condition:
            meta = dict(self.meta)
        return {
            "schema_version": "codex.trace.runs.index.v1",
            "runs": runs,
            "agentProfiles": renderer.load_agent_profiles(),
            "meta": {
                **meta,
                "runCount": len(runs),
                "totalRunCount": len(thread_sources),
                "runLimit": self.max_runs,
                "truncatedRunCount": truncated,
                "eventCount": sum(int(run.get("eventCount") or 0) for run in runs),
                "latestSource": thread_sources[0]["source"] if thread_sources else "",
                "sessionsDir": str(self.sessions_dir) if self.sessions_dir else "",
                "sessionDays": self.session_days if self.sessions_dir else 0,
                "projectFilter": sorted(self.include_projects),
                "threadTurnsEndpoint": "/api/thread-turns/",
            },
        }

    def codex_thread_registry(self) -> dict:
        signature: list[tuple[str, int, int]] = []
        for path in [self.codex_state_db, self.codex_session_index]:
            if not path:
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            signature.append((str(path), stat.st_size, stat.st_mtime_ns))
        cache_key = tuple(signature)
        if self.thread_registry_cache and self.thread_registry_cache[0] == cache_key:
            return self.thread_registry_cache[1]

        titles = load_session_index_titles(self.codex_session_index)
        by_id: dict[str, dict] = {}
        by_path: dict[str, dict] = {}
        for row in load_state_threads(self.codex_state_db):
            thread_id = first_string(row.get("id"))
            if not thread_id:
                continue
            source_info = state_thread_source_info(row.get("source"))
            category = state_thread_category(row, source_info)
            title = first_string(titles.get(thread_id), readable_state_thread_title(row.get("title"), row.get("first_user_message")), thread_id)
            cwd = first_string(row.get("cwd"))
            rollout_path = first_string(row.get("rollout_path"))
            record = {
                "thread_id": thread_id,
                "title": title,
                "cwd": strip_windows_extended_prefix(cwd),
                "project": project_label(cwd),
                "source": first_string(row.get("source")),
                "thread_source": first_string(row.get("thread_source")),
                "category": category,
                "parent_thread_id": first_string(source_info.get("parent_thread_id")),
                "agent_role": first_string(row.get("agent_role"), source_info.get("agent_role")),
                "agent_nickname": first_string(row.get("agent_nickname"), source_info.get("agent_nickname")),
                "rollout_path": strip_windows_extended_prefix(rollout_path),
                "tokens_used": safe_int(row.get("tokens_used")),
                "created_at": safe_int(row.get("created_at")),
                "updated_at": safe_int(row.get("updated_at")),
                "created_at_ms": safe_int(row.get("created_at_ms")),
                "updated_at_ms": safe_int(row.get("updated_at_ms")),
                "recency_at": safe_int(row.get("recency_at")),
                "recency_at_ms": safe_int(row.get("recency_at_ms")),
                "archived": safe_int(row.get("archived")),
                "has_user_event": safe_int(row.get("has_user_event")),
                "cli_version": first_string(row.get("cli_version")),
                "model": first_string(row.get("model")),
                "reasoning_effort": first_string(row.get("reasoning_effort")),
            }
            by_id[thread_id] = record
            path_key = path_identity_key(rollout_path)
            if path_key:
                by_path[path_key] = record

        registry = {"by_id": by_id, "by_path": by_path, "threads": list(by_id.values())}
        self.thread_registry_cache = (cache_key, registry)
        return registry

    def canonical_thread_for(self, path: Path, thread_id: str = "") -> dict:
        registry = self.codex_thread_registry()
        by_id = registry.get("by_id", {})
        by_path = registry.get("by_path", {})
        if thread_id and thread_id in by_id:
            return by_id[thread_id]
        return by_path.get(path_identity_key(path), {})

    def state_thread_records(self) -> list[dict]:
        if not self.sessions_dir:
            return []
        records: list[dict] = []
        for thread in self.codex_thread_registry().get("threads", []):
            if thread.get("category") != "conversation":
                continue
            if safe_int(thread.get("archived")):
                continue
            if not self.project_allowed(thread.get("project")):
                continue
            thread_id = first_string(thread.get("thread_id"))
            if not thread_id:
                continue
            record = {"kind": "codex-thread", "source": state_thread_source(thread_id), "thread": thread}
            path = state_thread_rollout_path(thread)
            if path:
                record["path"] = path
            record["_thread_sort_mtime_ns"] = state_thread_sort_ns(thread)
            records.append(record)
        return records

    def thread_records(self, records: list[dict]) -> list[dict]:
        registry = self.codex_thread_registry() if self.sessions_dir else {"by_id": {}, "by_path": {}, "threads": []}
        state_records = self.state_thread_records()
        state_by_thread_id = {record["thread"]["thread_id"]: record for record in state_records}
        session_rows: list[tuple[dict, dict, int]] = []
        trace_rows: list[tuple[dict, str, str, int]] = []
        parent_threads: set[str] = set(state_by_thread_id)
        latest_child_mtime_by_parent: dict[str, int] = {}
        latest_trace_mtime_by_thread: dict[str, int] = {}
        linked_traces_by_thread: dict[str, list[dict]] = {}
        visible: list[dict] = list(state_records)
        state_primary = bool(state_records)

        for record in records:
            sort_mtime = record_mtime_ns(record)
            if state_primary and record.get("kind") == "session":
                continue
            if record.get("kind") != "session":
                trace_index = self.index_for_source(record["path"])
                trace_meta = trace_index.get("traceMeta")
                trace_thread_id = first_string(trace_meta.get("threadId") if isinstance(trace_meta, dict) else "")
                trace_parent_thread_id = first_string(trace_meta.get("parentThreadId") if isinstance(trace_meta, dict) else "")
                trace_rows.append((record, trace_thread_id, trace_parent_thread_id, sort_mtime))
                continue
            summary = self.rollout_summary(record["path"])
            if not self.project_allowed(summary.get("project")):
                continue
            session_rows.append((record, summary, sort_mtime))
            thread_id = first_string(summary.get("thread_id"))
            parent_thread_id = first_string(summary.get("parent_thread_id"))
            category = first_string(summary.get("canonical_category"))
            canonical_found = bool(summary.get("canonical_found"))
            if thread_id and not parent_thread_id and (not canonical_found or category == "conversation"):
                parent_threads.add(thread_id)
            if parent_thread_id:
                latest_child_mtime_by_parent[parent_thread_id] = max(latest_child_mtime_by_parent.get(parent_thread_id, 0), sort_mtime)
            if thread_id and thread_id in state_by_thread_id:
                state_record = state_by_thread_id[thread_id]
                state_record["_thread_sort_mtime_ns"] = max(int(state_record.get("_thread_sort_mtime_ns") or 0), sort_mtime)
                if "path" not in state_record:
                    state_record["path"] = record["path"]

        for record, trace_thread_id, trace_parent_thread_id, sort_mtime in trace_rows:
            trace_owner_thread_id = first_string(trace_parent_thread_id, trace_thread_id)
            if trace_owner_thread_id and trace_owner_thread_id in parent_threads:
                latest_trace_mtime_by_thread[trace_owner_thread_id] = max(latest_trace_mtime_by_thread.get(trace_owner_thread_id, 0), sort_mtime)
                trace_index = self.index_for_source(record["path"])
                linked_traces_by_thread.setdefault(trace_owner_thread_id, []).append(trace_capture_meta(trace_index))
                continue
            canonical_trace = registry.get("by_id", {}).get(trace_thread_id) if trace_thread_id else {}
            if canonical_trace and canonical_trace.get("category") != "conversation":
                continue
            copy = dict(record)
            copy["_thread_sort_mtime_ns"] = sort_mtime
            visible.append(copy)

        for record, summary, sort_mtime in session_rows:
            parent_thread_id = first_string(summary.get("parent_thread_id"))
            if parent_thread_id and parent_thread_id in parent_threads:
                continue
            thread_id = first_string(summary.get("thread_id"))
            if thread_id and thread_id in state_by_thread_id:
                continue
            if summary.get("canonical_found") and summary.get("canonical_category") != "conversation":
                continue
            copy = dict(record)
            copy["_thread_sort_mtime_ns"] = max(
                sort_mtime,
                latest_child_mtime_by_parent.get(thread_id, 0),
                latest_trace_mtime_by_thread.get(thread_id, 0),
            )
            if thread_id in linked_traces_by_thread:
                copy["_linked_traces"] = linked_traces_by_thread[thread_id]
            visible.append(copy)

        for thread_id, record in state_by_thread_id.items():
            record["_thread_sort_mtime_ns"] = max(
                int(record.get("_thread_sort_mtime_ns") or 0),
                latest_child_mtime_by_parent.get(thread_id, 0),
                latest_trace_mtime_by_thread.get(thread_id, 0),
            )
            if thread_id in linked_traces_by_thread:
                record["_linked_traces"] = linked_traces_by_thread[thread_id]

        return sorted(visible, key=lambda record: (-int(record.get("_thread_sort_mtime_ns") or 0), str(record.get("source") or "")))

    def project_allowed(self, project: object) -> bool:
        if not self.include_projects:
            return True
        return str(project or "").casefold() in self.include_projects

    def index_for_record(self, record: dict) -> dict:
        if record.get("kind") == "codex-thread":
            row = self.index_for_state_thread(record)
            linked_traces = record.get("_linked_traces")
            if isinstance(linked_traces, list) and linked_traces:
                trace_meta = dict(row.get("traceMeta") or {})
                trace_meta["linkedCaptures"] = linked_traces
                row = {**row, "traceMeta": trace_meta}
            return row
        if record.get("kind") == "session":
            row = self.index_for_rollout(record["path"], str(record["source"]))
            linked_traces = record.get("_linked_traces")
            if isinstance(linked_traces, list) and linked_traces:
                trace_meta = dict(row.get("traceMeta") or {})
                trace_meta["linkedCaptures"] = linked_traces
                row = {**row, "traceMeta": trace_meta}
            return row
        return self.index_for_source(record["path"])

    def index_for_state_thread(self, record: dict) -> dict:
        thread = record.get("thread") if isinstance(record.get("thread"), dict) else {}
        source = first_string(record.get("source"), state_thread_source(thread.get("thread_id")))
        last_ms = state_thread_last_ms(thread)
        created_ms = state_thread_created_ms(thread)
        return {
            "id": source,
            "name": first_string(thread.get("thread_id"), source),
            "label": first_string(thread.get("title"), thread.get("thread_id"), "Codex thread"),
            "subtitle": state_thread_subtitle(thread),
            "source": source,
            "eventCount": 0,
            "sizeBytes": 0,
            "modifiedMs": last_ms,
            "usage": {},
            "lifecycle": {"state": "waiting", "label": "Indexed", "detail": "Codex thread registry entry; rollout detail is unavailable"},
            "lastEventMs": last_ms,
            "timelineStartMs": created_ms,
            "timelineDurationMs": max(0, last_ms - created_ms) if last_ms and created_ms else 0,
            "traceMeta": state_thread_trace_meta(thread),
            "project": first_string(thread.get("project"), "Unknown project"),
        }

    def index_for_source(self, path: Path) -> dict:
        try:
            stat = path.stat()
        except OSError:
            return {
                "id": path.stem,
                "name": path.stem,
                "label": renderer.friendly_label(path),
                "source": path.name,
                "eventCount": 0,
            }
        key = str(path)
        cached = self.index_cache.get(key)
        if cached and cached[0] == stat.st_size and cached[1] == stat.st_mtime_ns:
            return cached[2]
        event_count = 0
        trace_meta: dict = {}
        trace_thread_id = ""
        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    if not line.strip():
                        continue
                    event_count += 1
                    if trace_meta and trace_thread_id:
                        continue
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(event, dict) and not trace_thread_id and event.get("type") == "thread.started":
                        trace_thread_id = first_string(event.get("thread_id"))
                    if isinstance(event, dict) and event.get("type") == "trace_lens.meta":
                        payload = event.get("payload")
                        if isinstance(payload, dict):
                            trace_meta = {
                                "cwd": payload.get("cwd", ""),
                                "originator": payload.get("originator", ""),
                                "permissionProfile": payload.get("permission_profile", ""),
                                "effectiveSandbox": payload.get("effective_sandbox", ""),
                                "model": payload.get("model", ""),
                                "reasoning": payload.get("reasoning", ""),
                                "captureKind": payload.get("capture_kind", ""),
                                "parentThreadId": payload.get("parent_thread_id", ""),
                                "parentThreadTitle": payload.get("parent_thread_title", ""),
                            }
        except OSError:
            event_count = 0
        if trace_thread_id:
            trace_meta["threadId"] = trace_thread_id
        if trace_meta:
            trace_meta.setdefault("sourceKind", "captured-trace")
            trace_meta.setdefault("project", project_label(trace_meta.get("cwd", "")))
        row = {
            "id": path.stem,
            "name": path.stem,
            "label": renderer.friendly_label(path),
            "source": path.name,
            "eventCount": event_count,
            "sizeBytes": stat.st_size,
            "modifiedMs": int(stat.st_mtime * 1000),
            "traceMeta": trace_meta,
            "project": trace_meta.get("project", ""),
        }
        self.index_cache[key] = (stat.st_size, stat.st_mtime_ns, row)
        return row

    def index_for_rollout(self, path: Path, source: str) -> dict:
        summary = self.rollout_summary(path)
        children = self.child_rollout_summaries(summary, path)
        first_ms = first_rollout_time_ms([summary, *children])
        last_ms = last_rollout_time_ms([summary, *children])
        trace_meta = dict(summary["trace_meta"])
        if children:
            trace_meta["childRollouts"] = [rollout_child_meta(child) for child in children]
        return {
            "id": rollout_run_id(source),
            "name": path.stem,
            "label": summary["label"],
            "subtitle": summary["subtitle"],
            "source": source,
            "eventCount": summary["event_count"],
            "sizeBytes": summary["size_bytes"],
            "modifiedMs": summary["modified_ms"],
            "usage": summary["total_usage"],
            "lifecycle": rollout_lifecycle(summary, children),
            "lastEventMs": last_ms,
            "timelineStartMs": first_ms,
            "timelineDurationMs": max(0, last_ms - first_ms),
            "traceMeta": trace_meta,
            "project": summary["project"],
        }

    def rollout_summary(self, path: Path) -> dict:
        try:
            stat = path.stat()
        except OSError:
            return empty_rollout_summary(path)
        key = f"rollout-index:{path}"
        cached = self.index_cache.get(key)
        if cached and cached[0] == stat.st_size and cached[1] == stat.st_mtime_ns:
            return cached[2]

        event_count = 0
        session_meta: dict = {}
        first_ts = ""
        last_ts = ""
        final_total_usage: dict = {}
        final_last_usage: dict = {}
        user_texts: list[str] = []
        turn_summary = ""
        model_context_window = 0
        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    if not line.strip():
                        continue
                    event_count += 1
                    try:
                        envelope = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(envelope, dict):
                        continue
                    timestamp = first_string(envelope.get("timestamp"))
                    if timestamp and not first_ts:
                        first_ts = timestamp
                    if timestamp:
                        last_ts = timestamp
                    if envelope.get("type") == "session_meta" and not session_meta:
                        payload = envelope.get("payload")
                        if isinstance(payload, dict):
                            session_meta = payload
                            first_ts = first_string(payload.get("timestamp"), first_ts)
                    if envelope.get("type") == "turn_context" and not turn_summary:
                        payload = envelope.get("payload")
                        if isinstance(payload, dict):
                            turn_summary = first_string(payload.get("summary"))
                    if envelope.get("type") == "response_item":
                        payload = envelope.get("payload")
                        text = user_text_from_response_item(payload)
                        if text:
                            user_texts.append(text)
                    payload = envelope.get("payload")
                    if not isinstance(payload, dict) or payload.get("type") != "token_count":
                        continue
                    info = payload.get("info")
                    if not isinstance(info, dict):
                        continue
                    total_usage = info.get("total_token_usage")
                    last_usage = info.get("last_token_usage")
                    if isinstance(total_usage, dict):
                        final_total_usage = numeric_usage(total_usage)
                    if isinstance(last_usage, dict):
                        final_last_usage = numeric_usage(last_usage)
                    context_window = info.get("model_context_window")
                    if context_window:
                        try:
                            model_context_window = int(context_window)
                        except (TypeError, ValueError):
                            pass
        except OSError:
            event_count = 0

        source_info = session_meta.get("source")
        spawn = rollout_spawn_info(source_info)
        thread_id = first_string(session_meta.get("id"), path.stem)
        canonical = self.canonical_thread_for(path, thread_id)
        parent_thread_id = first_string(spawn.get("parent_thread_id"))
        role = first_string(spawn.get("agent_role"), canonical.get("agent_role"), "subagent" if parent_thread_id else "main")
        nickname = first_string(spawn.get("agent_nickname"), canonical.get("agent_nickname"))
        cwd = first_string(canonical.get("cwd"), session_meta.get("cwd"))
        project = project_label(cwd)
        canonical_found = bool(canonical)
        canonical_category = first_string(canonical.get("category"), "subagent" if parent_thread_id else "rollout")
        canonical_title = first_string(canonical.get("title"))
        model = first_string(canonical.get("model"))
        reasoning = first_string(canonical.get("reasoning_effort"))
        task_title = canonical_title if canonical_category == "conversation" else rollout_task_title(user_texts, turn_summary, role, parent_thread_id, first_ts)
        label = task_title
        subtitle = rollout_subtitle(project, role, nickname, parent_thread_id, thread_id, first_ts)
        trace_meta = {
            "sourceKind": "codex-session",
            "objectKind": "codex-thread" if canonical_category == "conversation" else canonical_category,
            "cwd": cwd,
            "project": project,
            "taskTitle": task_title,
            "subtitle": subtitle,
            "originator": first_string(session_meta.get("originator")),
            "cliVersion": first_string(session_meta.get("cli_version")),
            "threadId": thread_id,
            "canonicalThreadId": first_string(canonical.get("thread_id"), thread_id),
            "canonicalTitle": canonical_title,
            "codexSource": first_string(canonical.get("source")),
            "codexThreadCategory": canonical_category,
            "threadSource": first_string(session_meta.get("thread_source")),
            "agentRole": role,
            "agentNickname": nickname,
            "parentThreadId": parent_thread_id,
            "firstTimestamp": first_ts,
            "lastTimestamp": last_ts,
            "model": model,
            "reasoning": reasoning,
            "modelContextWindow": model_context_window,
            "usageAggregation": "rollout_latest_total_token_usage",
        }
        summary = {
            "path": path,
            "event_count": event_count,
            "size_bytes": stat.st_size,
            "modified_ms": int(stat.st_mtime * 1000),
            "session_meta": session_meta,
            "trace_meta": trace_meta,
            "thread_id": thread_id,
            "parent_thread_id": parent_thread_id,
            "canonical": canonical,
            "canonical_found": canonical_found,
            "canonical_category": canonical_category,
            "role": role,
            "nickname": nickname,
            "label": label,
            "subtitle": subtitle,
            "project": project,
            "first_ts": first_ts,
            "last_ts": last_ts or first_ts,
            "model": model,
            "reasoning": reasoning,
            "total_usage": final_total_usage,
            "last_usage": final_last_usage,
        }
        self.index_cache[key] = (stat.st_size, stat.st_mtime_ns, summary)
        return summary

    def child_rollout_summaries(self, summary: dict, current_path: Path) -> list[dict]:
        thread_id = summary.get("thread_id")
        if not thread_id or summary.get("parent_thread_id"):
            return []
        children: list[dict] = []
        for child_path in self.session_sources():
            if child_path == current_path:
                continue
            child = self.rollout_summary(child_path)
            if child.get("parent_thread_id") == thread_id:
                children.append(child)
        children.sort(
            key=lambda child: (
                first_string(child.get("first_ts")),
                first_string(child.get("role")),
                first_string(child.get("nickname")),
                first_string(child.get("thread_id")),
            )
        )
        return children

    def run_for_source(self, path: Path) -> dict:
        try:
            stat = path.stat()
        except OSError:
            return {
                "name": path.stem,
                "label": renderer.friendly_label(path),
                "source": path.name,
                "events": [],
            }
        key = str(path)
        cached = self.parse_cache.get(key)
        if cached and cached[0] == stat.st_size and cached[1] == stat.st_mtime_ns:
            return cached[2]
        run = {
            "name": path.stem,
            "label": renderer.friendly_label(path),
            "source": path.name,
            "events": renderer.load_events(path),
        }
        self.parse_cache[key] = (stat.st_size, stat.st_mtime_ns, run)
        return run

    def run_for_record(self, record: dict) -> dict:
        if record.get("kind") == "codex-thread":
            return self.run_for_state_thread(record)
        if record.get("kind") == "session":
            return self.run_for_rollout(record["path"], str(record["source"]))
        return self.run_for_source(record["path"])

    def thread_turns_for_record(self, record: dict) -> dict:
        if record.get("kind") == "codex-thread":
            return self.thread_turns_for_state_thread(record)
        if record.get("kind") == "session":
            return self.thread_turns_for_rollout(record["path"], str(record["source"]))
        return {
            "name": str(record.get("source") or record.get("path") or ""),
            "source": str(record.get("source") or ""),
            "eventCount": 0,
            "turns": 0,
            "turnSummaries": [],
            "traceMeta": {},
        }

    def turn_detail_for_record(self, record: dict, turn_key: str) -> dict | None:
        if record.get("kind") == "codex-thread":
            thread = record.get("thread") if isinstance(record.get("thread"), dict) else {}
            source = first_string(record.get("source"), state_thread_source(thread.get("thread_id")))
            path = record.get("path") if isinstance(record.get("path"), Path) else state_thread_rollout_path(thread)
            if path and path.is_file():
                detail = self.turn_detail_for_rollout(path, source, turn_key)
                if not detail:
                    return None
                detail["label"] = first_string(thread.get("title"), detail.get("label"))
                detail["subtitle"] = state_thread_subtitle(thread)
                detail["project"] = first_string(thread.get("project"), detail.get("project"))
                detail["traceMeta"] = {**detail.get("traceMeta", {}), **state_thread_trace_meta(thread)}
                return detail
            return None
        if record.get("kind") == "session":
            return self.turn_detail_for_rollout(record["path"], str(record["source"]), turn_key)
        return None

    def turn_stream_snapshot_for_record(self, record: dict, turn_key: str, since_line: int = 0) -> dict | None:
        detail = self.turn_detail_for_record(record, turn_key)
        if detail is None:
            return None
        turns = detail.get("turnSummaries") if isinstance(detail.get("turnSummaries"), list) else []
        turn = turns[0] if turns else {}
        events = detail.get("events") if isinstance(detail.get("events"), list) else []
        last_line = max([safe_int(event.get("_line_number") or event.get("line_number")) for event in events] + [0])
        if since_line > 0:
            new_events = []
            for event in events:
                line = safe_int(event.get("_line_number") or event.get("line_number"))
                if not line or line > since_line:
                    new_events.append(event)
        else:
            new_events = list(events)
        return {
            "schema_version": "codex.trace.thread.turn.stream.snapshot.v1",
            "source": str(record.get("source") or detail.get("source") or ""),
            "turnKey": rollout_turn_key(turn) if isinstance(turn, dict) else turn_key,
            "requestedTurnKey": turn_key,
            "lastLine": last_line,
            "events": new_events,
            "eventCount": int(detail.get("eventCount") or len(events) or 0),
            "turn": turn,
            "open": bool(turn.get("open")) if isinstance(turn, dict) else False,
            "generatedAt": self.meta.get("generatedAt", ""),
            "agentProfiles": renderer.load_agent_profiles(),
        }

    def run_for_state_thread(self, record: dict) -> dict:
        thread = record.get("thread") if isinstance(record.get("thread"), dict) else {}
        source = first_string(record.get("source"), state_thread_source(thread.get("thread_id")))
        path = record.get("path") if isinstance(record.get("path"), Path) else state_thread_rollout_path(thread)
        if path and path.is_file():
            run = self.run_for_rollout(path, source)
            trace_meta = {**run.get("traceMeta", {}), **state_thread_trace_meta(thread)}
            return {
                **run,
                "name": source,
                "label": first_string(thread.get("title"), run.get("label")),
                "subtitle": state_thread_subtitle(thread),
                "source": source,
                "traceMeta": trace_meta,
                "project": first_string(thread.get("project"), run.get("project")),
            }
        summary = state_thread_summary(thread)
        return {
            "name": source,
            "label": summary["label"],
            "subtitle": summary["subtitle"],
            "source": source,
            "eventCount": summary["event_count"],
            "events": rollout_events_from_summary(summary),
            "traceMeta": summary["trace_meta"],
            "project": summary["project"],
        }

    def thread_turns_for_state_thread(self, record: dict) -> dict:
        thread = record.get("thread") if isinstance(record.get("thread"), dict) else {}
        source = first_string(record.get("source"), state_thread_source(thread.get("thread_id")))
        path = record.get("path") if isinstance(record.get("path"), Path) else state_thread_rollout_path(thread)
        if path and path.is_file():
            run = self.thread_turns_for_rollout(path, source)
            trace_meta = {**run.get("traceMeta", {}), **state_thread_trace_meta(thread)}
            return {
                **run,
                "name": source,
                "label": first_string(thread.get("title"), run.get("label")),
                "subtitle": state_thread_subtitle(thread),
                "source": source,
                "traceMeta": trace_meta,
                "project": first_string(thread.get("project"), run.get("project")),
            }
        summary = state_thread_summary(thread)
        return {
            "name": source,
            "label": summary["label"],
            "subtitle": summary["subtitle"],
            "source": source,
            "eventCount": summary["event_count"],
            "turns": 0,
            "turnSummaries": [],
            "traceMeta": summary["trace_meta"],
            "project": summary["project"],
        }

    def run_for_rollout(self, path: Path, source: str) -> dict:
        try:
            stat = path.stat()
        except OSError:
            return {
                "name": path.stem,
                "label": renderer.friendly_label(path),
                "source": source,
                "events": [],
            }
        summary = self.rollout_summary(path)
        children = self.child_rollout_summaries(summary, path)
        events = rollout_events_from_file(path, summary)
        thread_id = summary.get("thread_id")
        if thread_id and not summary.get("parent_thread_id"):
            for child in children:
                events.extend(child_events_for_parent(child))
        events.sort(key=lambda event: event_sort_key(event))
        trace_meta = dict(summary["trace_meta"])
        if children:
            trace_meta["childRollouts"] = [rollout_child_meta(child) for child in children]
        run = {
            "name": rollout_run_id(source),
            "label": summary["label"],
            "subtitle": summary["subtitle"],
            "source": source,
            "eventCount": summary["event_count"],
            "events": events,
            "traceMeta": trace_meta,
            "project": summary["project"],
        }
        return run

    def thread_turns_for_rollout(self, path: Path, source: str) -> dict:
        try:
            stat = path.stat()
        except OSError:
            return {
                "name": path.stem,
                "label": renderer.friendly_label(path),
                "source": source,
                "eventCount": 0,
                "turns": 0,
                "turnSummaries": [],
                "traceMeta": {},
            }
        cache_key = f"turns:{path}"
        cached = self.turns_cache.get(cache_key)
        if cached and cached[0] == stat.st_size and cached[1] == stat.st_mtime_ns:
            return cached[2]
        disk_cached = self.read_turn_index_cache(path, stat)
        if disk_cached:
            self.turns_cache[cache_key] = (stat.st_size, stat.st_mtime_ns, disk_cached)
            return disk_cached
        summary = self.rollout_summary(path)
        children = self.child_rollout_summaries(summary, path)
        turns = rollout_turn_summaries_from_file(path, summary, children)
        first_ms = first_rollout_time_ms([summary, *children])
        last_ms = last_rollout_time_ms([summary, *children])
        if turns:
            first_ms = min([first_ms] + [int(turn.get("startMs") or first_ms or 0) for turn in turns if turn.get("startMs")])
            last_ms = max([last_ms] + [int(turn.get("endMs") or last_ms or 0) for turn in turns if turn.get("endMs")])
        trace_meta = dict(summary["trace_meta"])
        if children:
            trace_meta["childRollouts"] = [rollout_child_meta(child) for child in children]
        trace_meta["turnSummaryContract"] = "server_rollout_turn_summaries_v1"
        run = {
            "name": rollout_run_id(source),
            "label": summary["label"],
            "subtitle": summary["subtitle"],
            "source": source,
            "eventCount": summary["event_count"],
            "usage": summary["total_usage"],
            "lifecycle": rollout_lifecycle(summary, children),
            "lastEventMs": last_ms,
            "timelineStartMs": first_ms,
            "timelineDurationMs": max(0, last_ms - first_ms),
            "traceMeta": trace_meta,
            "project": summary["project"],
            "turns": len(turns),
            "turnSummaries": turns,
        }
        self.turns_cache[cache_key] = (stat.st_size, stat.st_mtime_ns, run)
        self.write_turn_index_cache(path, stat, run)
        return run

    def turn_index_cache_path(self, path: Path) -> Path:
        digest = hashlib.sha256(str(path).encode("utf-8", errors="replace")).hexdigest()[:24]
        return self.turn_index_dir / f"{digest}.json"

    def read_turn_index_cache(self, path: Path, stat: os.stat_result) -> dict | None:
        cache_path = self.turn_index_cache_path(path)
        try:
            payload = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        signature = payload.get("signature") if isinstance(payload, dict) else {}
        if not isinstance(signature, dict):
            return None
        if (
            signature.get("path") != str(path)
            or int(signature.get("sizeBytes") or -1) != int(stat.st_size)
            or int(signature.get("mtimeNs") or -1) != int(stat.st_mtime_ns)
        ):
            return None
        run = payload.get("run") if isinstance(payload.get("run"), dict) else None
        return run

    def write_turn_index_cache(self, path: Path, stat: os.stat_result, run: dict) -> None:
        cache_path = self.turn_index_cache_path(path)
        payload = {
            "signature": {
                "path": str(path),
                "sizeBytes": int(stat.st_size),
                "mtimeNs": int(stat.st_mtime_ns),
            },
            "run": run,
        }
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            temp_path = cache_path.with_suffix(".tmp")
            temp_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            temp_path.replace(cache_path)
        except OSError:
            return

    def turn_detail_for_rollout(self, path: Path, source: str, turn_key: str) -> dict | None:
        try:
            stat = path.stat()
        except OSError:
            return None
        cache_key = f"turn-detail:{path}:{turn_key}"
        cached = self.turn_detail_cache.get(cache_key)
        if cached and cached[0] == stat.st_size and cached[1] == stat.st_mtime_ns and cached[2] == turn_key:
            return cached[3]
        run = self.thread_turns_for_rollout(path, source)
        turns = run.get("turnSummaries") if isinstance(run.get("turnSummaries"), list) else []
        turn = next((entry for entry in turns if rollout_turn_matches_key(entry, turn_key)), None)
        if not turn:
            return None
        start_ms = int(turn.get("startMs") or 0)
        end_ms = int(turn.get("endMs") or start_ms)
        summary = self.rollout_summary(path)
        children = self.child_rollout_summaries(summary, path)
        events = [
            event
            for event in rollout_events_from_file_range(path, summary, safe_int(turn.get("startLine")), safe_int(turn.get("endLine")))
            if event_belongs_to_turn(event, turn, start_ms, end_ms)
        ]
        thread_id = summary.get("thread_id")
        if thread_id and not summary.get("parent_thread_id"):
            for child in children:
                child_start = iso_to_epoch_ms(first_string(child.get("first_ts")))
                child_end = iso_to_epoch_ms(first_string(child.get("last_ts"))) or child_start
                if child_start and child_start <= end_ms and child_end >= start_ms:
                    events.extend(child_events_for_parent(child))
        events = [event for event in events if event_belongs_to_turn(event, turn, start_ms, end_ms)]
        events.sort(key=lambda event: event_sort_key(event))
        detail = {
            **run,
            "name": rollout_run_id(source),
            "source": source,
            "eventCount": int(turn.get("eventCount") or len(events) or 0),
            "events": events,
            "turns": 1,
            "turnSummaries": [turn],
            "timelineStartMs": start_ms,
            "timelineDurationMs": max(0, end_ms - start_ms),
            "traceMeta": {**run.get("traceMeta", {}), "turnDetailContract": "server_rollout_turn_detail_v1"},
        }
        self.turn_detail_cache[cache_key] = (stat.st_size, stat.st_mtime_ns, turn_key, detail)
        return detail

    def prune_parse_cache(self, sources: list[dict]) -> None:
        keep = {key for record in sources for key in record_cache_keys(record)}
        for key in list(self.parse_cache):
            if key not in keep:
                self.parse_cache.pop(key, None)
        for key in list(self.index_cache):
            if key not in keep:
                self.index_cache.pop(key, None)
        for key in list(self.turns_cache):
            if not any(str(key).startswith(f"turns:{record.get('path')}") for record in sources if record.get("path")):
                self.turns_cache.pop(key, None)
        for key in list(self.turn_detail_cache):
            if not any(str(key).startswith(f"turn-detail:{record.get('path')}:") for record in sources if record.get("path")):
                self.turn_detail_cache.pop(key, None)

    def source_path(self, source: str) -> Path | None:
        name = Path(unquote(source)).name
        if not name or name != unquote(source) or not name.endswith(".jsonl"):
            return None
        path = (self.logs_dir / name).resolve()
        try:
            path.relative_to(self.logs_dir.resolve())
        except ValueError:
            return None
        return path if path.is_file() else None

    def source_record(self, source: str) -> dict | None:
        decoded = unquote(source)
        if decoded.startswith("thread:"):
            if not self.sessions_dir:
                return None
            thread_id = first_string(decoded.removeprefix("thread:"))
            if not thread_id or "/" in thread_id or "\\" in thread_id:
                return None
            thread = self.codex_thread_registry().get("by_id", {}).get(thread_id)
            if not thread or thread.get("category") != "conversation" or safe_int(thread.get("archived")):
                return None
            if not self.project_allowed(thread.get("project")):
                return None
            record = {"kind": "codex-thread", "source": state_thread_source(thread_id), "thread": thread}
            path = state_thread_rollout_path(thread)
            if path:
                record["path"] = path
            return record
        if decoded.startswith("session:"):
            if not self.sessions_dir:
                return None
            relative = decoded.removeprefix("session:")
            if not relative or Path(relative).is_absolute() or "\\" in relative:
                return None
            root = self.sessions_dir.resolve()
            path = (root / relative).resolve()
            try:
                path.relative_to(root)
            except ValueError:
                return None
            if not path.is_file() or path.suffix != ".jsonl":
                return None
            return {"kind": "session", "source": f"session:{path.relative_to(root).as_posix()}", "path": path}
        path = self.source_path(decoded)
        if path is None:
            return None
        return {"kind": "trace", "source": path.name, "path": path}

    def health(self) -> dict:
        with self.condition:
            return {
                "ok": not self.last_error,
                "server": "codex-trace-lens",
                "version": self.version,
                "viewerVersion": self.meta.get("viewerVersion", ""),
                "parserVersion": self.meta.get("parserVersion", ""),
                "assetHash": self.meta.get("assetHash", ""),
                "runCount": self.meta.get("runCount", 0),
                "totalRunCount": self.meta.get("totalRunCount", self.meta.get("runCount", 0)),
                "runLimit": self.meta.get("runLimit", self.max_runs),
                "truncatedRunCount": self.meta.get("truncatedRunCount", 0),
                "eventCount": self.meta.get("eventCount", 0),
                "latestSource": self.meta.get("latestSource", ""),
                "generatedAt": self.meta.get("generatedAt", ""),
                "logsDir": str(self.logs_dir),
                "sessionsDir": str(self.sessions_dir) if self.sessions_dir else "",
                "sessionDays": self.session_days if self.sessions_dir else 0,
                "projectFilter": sorted(self.include_projects),
                "indexPath": str(self.index_path),
                "threadTurnsEndpoint": self.meta.get("threadTurnsEndpoint", "/api/thread-turns/"),
                "lastError": self.last_error,
            }

    def record_error(self, error: BaseException) -> None:
        with self.condition:
            self.last_error = str(error)
            self.condition.notify_all()


def record_cache_key(record: dict) -> str:
    if record.get("kind") == "codex-thread":
        return str(record.get("source") or state_thread_source((record.get("thread") or {}).get("thread_id")))
    prefix = "session:" if record.get("kind") == "session" else ""
    return f"{prefix}{record['path']}"


def record_mtime_ns(record: dict) -> int:
    try:
        return int(record["path"].stat().st_mtime_ns)
    except (KeyError, OSError, TypeError, ValueError):
        return 0


def record_cache_keys(record: dict) -> set[str]:
    key = record_cache_key(record)
    if record.get("kind") == "codex-thread":
        keys = {key}
        path = record.get("path")
        if isinstance(path, Path):
            keys.add(f"rollout-index:{path}")
            keys.add(f"session:{path}")
        return keys
    if record.get("kind") == "session":
        return {key, f"rollout-index:{record['path']}"}
    return {key}


def rollout_run_id(source: str) -> str:
    return source if source.startswith(("session:", "thread:")) else Path(source).stem


def load_session_index_titles(path: Path | None) -> dict[str, str]:
    if not path or not path.is_file():
        return {}
    titles: dict[str, str] = {}
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(row, dict):
                    continue
                thread_id = first_string(row.get("id"))
                title = first_string(row.get("thread_name"))
                if thread_id and title:
                    titles[thread_id] = title
    except OSError:
        return {}
    return titles


def load_state_threads(path: Path | None) -> list[dict]:
    if not path or not path.is_file():
        return []
    base_columns = [
        "id",
        "rollout_path",
        "created_at",
        "updated_at",
        "source",
        "cwd",
        "title",
        "tokens_used",
        "thread_source",
        "agent_nickname",
        "agent_role",
        "first_user_message",
        "model",
        "reasoning_effort",
    ]
    optional_columns = [
        "archived",
        "has_user_event",
        "created_at_ms",
        "updated_at_ms",
        "recency_at",
        "recency_at_ms",
        "cli_version",
        "preview",
    ]
    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1.0)
        connection.row_factory = sqlite3.Row
        try:
            available = {row["name"] for row in connection.execute("pragma table_info(threads)")}
            columns = [column for column in base_columns + optional_columns if column in available]
            if not {"id", "rollout_path", "source", "cwd"}.issubset(set(columns)):
                return []
            query = f"select {', '.join(columns)} from threads"
            rows = [dict(row) for row in connection.execute(query)]
            for row in rows:
                for column in optional_columns:
                    row.setdefault(column, 0 if column not in {"cli_version", "preview"} else "")
            return rows
        finally:
            connection.close()
    except sqlite3.Error:
        return []


def state_thread_source_info(value: object) -> dict:
    text = first_string(value)
    if not text or not text.startswith("{"):
        return {}
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return {}
    spawn = rollout_spawn_info(payload)
    if not spawn:
        return {}
    return {
        "parent_thread_id": first_string(spawn.get("parent_thread_id")),
        "agent_role": first_string(spawn.get("agent_role")),
        "agent_nickname": first_string(spawn.get("agent_nickname")),
    }


def state_thread_category(row: dict, source_info: dict) -> str:
    if first_string(source_info.get("parent_thread_id")):
        return "subagent"
    source = first_string(row.get("source"))
    thread_source = first_string(row.get("thread_source"))
    if source == "exec":
        return "capture"
    if thread_source == "subagent":
        return "subagent"
    return "conversation"


def readable_state_thread_title(title: object, first_user_message: object) -> str:
    for candidate in [title, first_user_message]:
        text = first_string(candidate)
        if not text:
            continue
        extracted = extract_task_title_from_text(text)
        if extracted:
            return extracted
        if text.lower().startswith("permission profile:"):
            continue
        return re.sub(r"\s+", " ", text).strip()[:160]
    return ""


def numeric_usage(value: dict) -> dict:
    usage: dict[str, int] = {}
    for key in ["input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens"]:
        raw = value.get(key)
        try:
            number = int(raw)
        except (TypeError, ValueError):
            continue
        if number:
            usage[key] = number
    return usage


def rollout_spawn_info(source_info: object) -> dict:
    if not isinstance(source_info, dict):
        return {}
    subagent = source_info.get("subagent")
    if not isinstance(subagent, dict):
        return {}
    spawn = subagent.get("thread_spawn")
    return spawn if isinstance(spawn, dict) else {}


def rollout_child_meta(summary: dict) -> dict:
    return {
        "threadId": first_string(summary.get("thread_id")),
        "role": first_string(summary.get("role")),
        "nickname": first_string(summary.get("nickname")),
        "model": first_string(summary.get("model"), (summary.get("trace_meta") or {}).get("model")),
        "reasoning": first_string(summary.get("reasoning"), (summary.get("trace_meta") or {}).get("reasoning")),
        "eventCount": int(summary.get("event_count") or 0),
        "usage": summary.get("total_usage") if isinstance(summary.get("total_usage"), dict) else {},
    }


def trace_capture_meta(row: dict) -> dict:
    trace_meta = row.get("traceMeta") if isinstance(row.get("traceMeta"), dict) else {}
    return {
        "source": first_string(row.get("source")),
        "eventCount": int(row.get("eventCount") or 0),
        "captureKind": first_string(trace_meta.get("captureKind"), "captured-trace"),
        "model": first_string(trace_meta.get("model")),
        "reasoning": first_string(trace_meta.get("reasoning")),
    }


def state_thread_source(thread_id: object) -> str:
    return f"thread:{first_string(thread_id)}"


def state_thread_rollout_path(thread: dict) -> Path | None:
    text = first_string(thread.get("rollout_path"))
    if not text:
        return None
    try:
        path = Path(text).expanduser().resolve()
    except (OSError, RuntimeError, ValueError):
        return None
    return path if path.is_file() and path.suffix == ".jsonl" else None


def state_thread_last_ms(thread: dict) -> int:
    for key in ["recency_at_ms", "updated_at_ms", "updated_at", "created_at_ms", "created_at"]:
        value = safe_int(thread.get(key))
        if not value:
            continue
        if key.endswith("_ms"):
            return value
        return value if value > 10_000_000_000 else value * 1000
    return 0


def state_thread_created_ms(thread: dict) -> int:
    for key in ["created_at_ms", "created_at"]:
        value = safe_int(thread.get(key))
        if not value:
            continue
        if key.endswith("_ms"):
            return value
        return value if value > 10_000_000_000 else value * 1000
    return 0


def state_thread_sort_ns(thread: dict) -> int:
    return state_thread_last_ms(thread) * 1_000_000


def state_thread_subtitle(thread: dict) -> str:
    pieces = [
        first_string(thread.get("project"), "Unknown project"),
        "main",
    ]
    last_ms = state_thread_last_ms(thread)
    if last_ms:
        pieces.append(datetime.fromtimestamp(last_ms / 1000).strftime("%H:%M"))
    thread_id = first_string(thread.get("thread_id"))
    if thread_id:
        pieces.append(short_thread_id(thread_id))
    return " · ".join(pieces)


def state_thread_trace_meta(thread: dict) -> dict:
    thread_id = first_string(thread.get("thread_id"))
    created_ms = state_thread_created_ms(thread)
    last_ms = state_thread_last_ms(thread)
    return {
        "sourceKind": "codex-session",
        "objectKind": "codex-thread",
        "cwd": first_string(thread.get("cwd")),
        "project": first_string(thread.get("project"), "Unknown project"),
        "taskTitle": first_string(thread.get("title"), thread_id),
        "subtitle": state_thread_subtitle(thread),
        "originator": "Codex Desktop",
        "cliVersion": first_string(thread.get("cli_version")),
        "threadId": thread_id,
        "canonicalThreadId": thread_id,
        "canonicalTitle": first_string(thread.get("title")),
        "codexSource": first_string(thread.get("source")),
        "codexThreadCategory": first_string(thread.get("category"), "conversation"),
        "threadSource": first_string(thread.get("thread_source")),
        "agentRole": "main",
        "agentNickname": "",
        "parentThreadId": "",
        "firstTimestamp": epoch_ms_to_iso(created_ms),
        "lastTimestamp": epoch_ms_to_iso(last_ms),
        "usageAggregation": "codex_state_thread_registry",
    }


def state_thread_summary(thread: dict) -> dict:
    trace_meta = state_thread_trace_meta(thread)
    return {
        "path": None,
        "event_count": 0,
        "size_bytes": 0,
        "modified_ms": state_thread_last_ms(thread),
        "session_meta": {},
        "trace_meta": trace_meta,
        "thread_id": first_string(thread.get("thread_id")),
        "parent_thread_id": "",
        "canonical": thread,
        "canonical_found": True,
        "canonical_category": "conversation",
        "role": "main",
        "nickname": "",
        "label": first_string(thread.get("title"), thread.get("thread_id"), "Codex thread"),
        "subtitle": state_thread_subtitle(thread),
        "project": first_string(thread.get("project"), "Unknown project"),
        "first_ts": trace_meta.get("firstTimestamp", ""),
        "last_ts": trace_meta.get("lastTimestamp", ""),
        "total_usage": {},
        "last_usage": {},
    }


def project_label(cwd: object) -> str:
    text = first_string(cwd)
    if not text:
        return "Unknown project"
    name = Path(text).name
    return name or text


def user_text_from_response_item(payload: object) -> str:
    if not isinstance(payload, dict) or payload.get("role") != "user":
        return ""
    content = payload.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                text = first_string(item.get("text"), item.get("input_text"))
                if text:
                    parts.append(text)
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(parts)
    return ""


def rollout_task_title(user_texts: list[str], turn_summary: str, role: str, parent_thread_id: str, first_ts: str) -> str:
    for text in reversed(user_texts):
        title = extract_task_title_from_text(text)
        if title:
            return title
    title = extract_task_title_from_text(turn_summary)
    if title:
        return title
    fallback_role = "Main session" if not parent_thread_id else f"{role_label(role, parent_thread_id)} task"
    suffix = short_time_label(first_ts)
    return " · ".join(part for part in [fallback_role, suffix] if part)


def extract_task_title_from_text(value: str, max_chars: int = 72) -> str:
    text = first_string(value)
    if not text:
        return ""
    if text.lstrip().startswith("# AGENTS.md instructions") or text.lstrip().startswith("<subagent_notification>"):
        return ""
    if looks_structured_payload(text):
        return ""
    text = re.sub(r"<image\b[\s\S]*?</image>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"<INSTRUCTIONS>[\s\S]*?</INSTRUCTIONS>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"```[\s\S]*?```", " ", text)
    text = re.sub(r"(?im)^\s*Permission profile:[^\r\n]*", " ", text)
    text = re.sub(r"(?is)^\s*do not edit files[。.!?]\s*", " ", text)
    text = re.sub(r"^\s*(只读评估任务|只读任务)[。.!?]\s*", " ", text)
    text = re.sub(r"(?is)^\s*read-only(?:\s+tiny)?\s+task[。.!?]\s*", " ", text)
    text = re.sub(r"工作目录是\s+[^。.!?]+[。.!?]", " ", text)
    text = re.sub(r"(?is)\b(?:workspace|working directory)\s+is\s+[^。.!?]+[。.!?]", " ", text)
    text = re.sub(r"(?is)\bin\s+(?:the\s+)?(?:workspace|repository)(?:\s+at)?\s+[^,。.!?]+[,。.!?]", " ", text)
    markers = [
        "## My request for Codex:",
        "My request for Codex:",
        "我的请求：",
        "用户请求：",
    ]
    for marker in markers:
        if marker in text:
            text = text.rsplit(marker, 1)[-1]
            break
    lines = []
    skip_next_path_line = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        lowered = line.lower()
        if lowered.startswith("# files mentioned") or lowered.startswith("## files mentioned"):
            skip_next_path_line = True
            continue
        if skip_next_path_line and (":" in line or "\\" in line or "/" in line):
            continue
        skip_next_path_line = False
        if is_path_metadata_line(line):
            continue
        if lowered.startswith("the attached pasted text file"):
            continue
        if line.startswith("<subagent_notification>"):
            continue
        if line.startswith("# AGENTS.md instructions"):
            continue
        if line.startswith("<") and line.endswith(">"):
            continue
        lines.append(line.lstrip("- ").strip())
    text = " ".join(lines)
    text = re.sub(r"\s+", " ", text).strip(" -#`")
    for pivot in ["用户要", "用户想", "用户希望", "User wants", "The user wants"]:
        index = text.find(pivot)
        if index >= 0:
            text = text[index:].strip()
            break
    if looks_structured_payload(text):
        return ""
    if not text or is_low_information_title(text):
        return ""
    sentences = re.split(r"(?:(?<=[。！？!?])\s*|(?<=\.)\s+)", text, maxsplit=1)
    sentence = sentences[0].strip()
    if len(sentence) >= 6:
        if is_low_information_title(sentence) and len(sentences) > 1:
            text = sentences[1].strip()
        elif is_low_information_title(sentence):
            return ""
        else:
            text = sentence
    if not text or is_low_information_title(text):
        return ""
    return compact_text(text, max_chars)


def is_path_metadata_line(text: str) -> bool:
    line = first_string(text)
    if not line:
        return False
    lowered = line.lower()
    metadata_prefixes = (
        "工作目录:",
        "工作目录：",
        "working dir:",
        "working directory:",
        "cwd:",
    )
    if lowered.startswith(metadata_prefixes):
        return True
    return bool(re.match(r"^[A-Za-z]:[\\/][^。.!?]{4,}$", line))


def is_low_information_title(text: str) -> bool:
    normalized = re.sub(r"\s+", "", text).lower()
    return normalized in {
        "可以",
        "好",
        "好的",
        "可以的",
        "行",
        "继续",
        "嗯",
        "ok",
        "yes",
        "auto",
        "donoteditfiles.",
        "donoteditfiles",
        "请不要编辑文件。",
        "请不要编辑文件",
    }


def looks_structured_payload(text: str) -> bool:
    value = text.strip()
    if not value:
        return False
    if value[0] in "[{" and value[-1:] in "]}":
        return True
    return bool(re.match(r"^[A-Za-z0-9_.-]+:\s*[{[]", value))


def rollout_subtitle(project: str, role: str, nickname: str, parent_thread_id: str, thread_id: str, first_ts: str) -> str:
    pieces = [project, role_label(role, parent_thread_id)]
    if nickname:
        pieces.append(nickname)
    if first_ts:
        pieces.append(short_time_label(first_ts))
    short_id = short_thread_id(thread_id)
    if short_id:
        pieces.append(short_id)
    return " · ".join(part for part in pieces if part)


def role_label(role: str, parent_thread_id: str) -> str:
    if not parent_thread_id:
        return "main"
    value = (role or "subagent").strip()
    return value or "subagent"


def short_thread_id(thread_id: str) -> str:
    text = first_string(thread_id)
    if not text:
        return ""
    tail = text[-6:]
    return f"#{tail}"


def short_time_label(value: str) -> str:
    if not value:
        return ""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return ""
    return parsed.strftime("%H:%M")


def epoch_ms_to_iso(value: int) -> str:
    if not value:
        return ""
    try:
        return datetime.fromtimestamp(value / 1000).isoformat()
    except (OSError, OverflowError, ValueError):
        return ""


def rollout_lifecycle(summary: dict, child_summaries: list[dict] | None = None) -> dict:
    if summary.get("total_usage"):
        return {
            "state": "running",
            "label": "Active",
            "detail": f"Latest rollout token snapshot at {summary.get('last_ts') or 'unknown time'}; Desktop session may still be open",
        }
    children = child_summaries or []
    completed_children = [child for child in children if child.get("total_usage")]
    if completed_children:
        latest_child_ms = last_rollout_time_ms(completed_children)
        latest_child = datetime.fromtimestamp(latest_child_ms / 1000).isoformat(timespec="seconds") if latest_child_ms else "unknown time"
        child_count = len(completed_children)
        return {
            "state": "running",
            "label": "Active",
            "detail": f"{child_count} child {plural_word(child_count, 'rollout')} reported token telemetry by {latest_child}; parent Desktop session may still be open",
        }
    if summary.get("last_ts"):
        return {
            "state": "running",
            "label": "Running",
            "detail": f"Rollout has no terminal token snapshot yet; last update {summary.get('last_ts')}",
        }
    return {
        "state": "waiting",
        "label": "Waiting",
        "detail": "Rollout metadata indexed without token telemetry",
    }


def first_rollout_time_ms(summaries: list[dict]) -> int:
    values = [iso_to_epoch_ms(summary.get("first_ts", "")) for summary in summaries]
    values = [value for value in values if value]
    return min(values) if values else 0


def last_rollout_time_ms(summaries: list[dict]) -> int:
    values = [iso_to_epoch_ms(summary.get("last_ts", "")) for summary in summaries]
    values = [value for value in values if value]
    return max(values) if values else 0


def plural_word(count: int, word: str) -> str:
    return word if count == 1 else f"{word}s"


def empty_rollout_summary(path: Path) -> dict:
    return {
        "path": path,
        "event_count": 0,
        "size_bytes": 0,
        "modified_ms": 0,
        "session_meta": {},
        "trace_meta": {"sourceKind": "codex-session", "project": "Unknown project"},
        "thread_id": path.stem,
        "parent_thread_id": "",
        "role": "main",
        "nickname": "",
        "label": renderer.friendly_label(path),
        "subtitle": "",
        "project": "Unknown project",
        "first_ts": "",
        "last_ts": "",
        "total_usage": {},
        "last_usage": {},
    }


def rollout_events_from_summary(summary: dict) -> list[dict]:
    thread_id = summary.get("thread_id") or ""
    role = summary.get("role") or "main"
    nickname = summary.get("nickname") or ""
    first_ts = summary.get("first_ts") or summary.get("last_ts") or ""
    last_ts = summary.get("last_ts") or first_ts
    trace_meta = dict(summary.get("trace_meta") or {})
    events: list[dict] = [
        {
            "type": "trace_lens.meta",
            "timestamp": first_ts,
            "_captured_at": first_ts,
            "thread_id": thread_id,
            "payload": {
                "source_kind": "codex-session",
                "cwd": trace_meta.get("cwd", ""),
                "task_title": trace_meta.get("taskTitle", ""),
                "subtitle": trace_meta.get("subtitle", ""),
                "originator": trace_meta.get("originator", ""),
                "cli_version": trace_meta.get("cliVersion", ""),
                "thread_id": thread_id,
                "thread_source": trace_meta.get("threadSource", ""),
                "agent_role": role,
                "agent_nickname": nickname,
                "parent_thread_id": trace_meta.get("parentThreadId", ""),
                "model": summary.get("model") or trace_meta.get("model") or "",
                "reasoning": summary.get("reasoning") or trace_meta.get("reasoning") or "",
            },
        }
    ]
    if summary.get("parent_thread_id"):
        events.append(
            {
                "type": "SubagentStart",
                "timestamp": first_ts,
                "_captured_at": first_ts,
                "thread_id": thread_id,
                "parent_thread_id": summary.get("parent_thread_id"),
                "subagent_type": role,
                "agent_nickname": nickname,
                "model": summary.get("model") or "",
                "reasoning": summary.get("reasoning") or "",
            }
        )
    else:
        events.append(
            {
                "type": "thread.started",
                "timestamp": first_ts,
                "_captured_at": first_ts,
                "thread_id": thread_id,
            }
        )
    if summary.get("total_usage"):
        events.append(
            {
                "type": "turn.completed",
                "timestamp": last_ts,
                "_captured_at": last_ts,
                "thread_id": thread_id,
                "subagent_type": role if summary.get("parent_thread_id") else "",
                "agent_nickname": nickname,
                "model": summary.get("model") or "",
                "reasoning": summary.get("reasoning") or "",
                "usage": summary["total_usage"],
                "usage_contract": "rollout_total_token_usage_latest",
            }
        )
    if summary.get("parent_thread_id"):
        events.append(
            {
                "type": "SubagentStop",
                "timestamp": last_ts,
                "_captured_at": last_ts,
                "thread_id": thread_id,
                "parent_thread_id": summary.get("parent_thread_id"),
                "subagent_type": role,
                "agent_nickname": nickname,
                "model": summary.get("model") or "",
                "reasoning": summary.get("reasoning") or "",
            }
        )
    return events


def child_events_for_parent(summary: dict) -> list[dict]:
    if not summary.get("thread_id") or not summary.get("parent_thread_id"):
        return []
    role = summary.get("role") or "subagent"
    nickname = summary.get("nickname") or ""
    first_ts = summary.get("first_ts") or summary.get("last_ts") or ""
    last_ts = summary.get("last_ts") or first_ts
    common = {
        "thread_id": summary.get("thread_id"),
        "parent_thread_id": summary.get("parent_thread_id"),
        "subagent_type": role,
        "agent_nickname": nickname,
        "model": summary.get("model") or "",
        "reasoning": summary.get("reasoning") or "",
    }
    events = [
        {"type": "SubagentStart", "timestamp": first_ts, "_captured_at": first_ts, **common},
        {"type": "SubagentStop", "timestamp": last_ts, "_captured_at": last_ts, **common},
    ]
    if summary.get("total_usage"):
        events[-1]["usage"] = summary["total_usage"]
        events[-1]["usage_contract"] = "rollout_total_token_usage_latest"
    return events


def rollout_events_from_file(path: Path, summary: dict) -> list[dict]:
    events: list[dict] = []
    latest_usage_index: int | None = None
    try:
        handle = path.open("r", encoding="utf-8", errors="replace")
    except OSError:
        return rollout_events_from_summary(summary)
    with handle:
        for line_number, line in enumerate(handle, start=1):
            raw = line.strip()
            if not raw:
                continue
            try:
                envelope = json.loads(raw)
            except json.JSONDecodeError as exc:
                events.append({"type": "parse_error", "line_number": line_number, "error": str(exc)})
                continue
            event = rollout_envelope_to_viewer_event(envelope, summary, line_number)
            if event:
                if event.get("item", {}).get("type") == "token_count":
                    latest_usage_index = len(events)
                events.append(event)
    if not events:
        return rollout_events_from_summary(summary)
    if latest_usage_index is not None and summary.get("total_usage"):
        events[latest_usage_index]["usage"] = summary["total_usage"]
        events[latest_usage_index]["usage_contract"] = "rollout_total_token_usage_latest"
    return events


def rollout_events_from_file_range(path: Path, summary: dict, start_line: int = 0, end_line: int = 0) -> list[dict]:
    if not start_line or not end_line or end_line < start_line:
        return rollout_events_from_file(path, summary)
    events: list[dict] = []
    try:
        handle = path.open("r", encoding="utf-8", errors="replace")
    except OSError:
        return []
    with handle:
        for line_number, line in enumerate(handle, start=1):
            if line_number < start_line:
                continue
            if line_number > end_line:
                break
            raw = line.strip()
            if not raw:
                continue
            try:
                envelope = json.loads(raw)
            except json.JSONDecodeError as exc:
                events.append({"type": "parse_error", "line_number": line_number, "error": str(exc)})
                continue
            event = rollout_envelope_to_viewer_event(envelope, summary, line_number)
            if event:
                events.append(event)
    return events


def event_overlaps_window(event: dict, start_ms: int, end_ms: int) -> bool:
    if not start_ms and not end_ms:
        return True
    timestamp = first_string(event.get("timestamp"), event.get("_captured_at"))
    event_ms = iso_to_epoch_ms(timestamp)
    if not event_ms:
        return False
    return event_ms >= start_ms and event_ms <= end_ms


def rollout_envelope_to_viewer_event(envelope: object, summary: dict, line_number: int) -> dict:
    if not isinstance(envelope, dict):
        return {"type": "non_object_json", "line_number": line_number, "value_type": type(envelope).__name__}
    payload = envelope.get("payload") if isinstance(envelope.get("payload"), dict) else {}
    envelope_type = first_string(envelope.get("type"), "rollout_event")
    payload_type = first_string(payload.get("type"))
    timestamp = first_string(envelope.get("timestamp"), payload.get("timestamp"), payload.get("started_at"), payload.get("completed_at"), summary.get("first_ts"), summary.get("last_ts"))
    base = {
        "type": "item.completed",
        "timestamp": timestamp,
        "_captured_at": timestamp,
        "thread_id": summary.get("thread_id") or "",
        "subagent_type": summary.get("role") if summary.get("parent_thread_id") else "",
        "agent_nickname": summary.get("nickname") or "",
        "model": summary.get("model") or "",
        "reasoning": summary.get("reasoning") or "",
        "_line_number": line_number,
        "rollout_envelope_type": envelope_type,
        "rollout_payload_type": payload_type,
    }
    if envelope_type == "session_meta":
        return rollout_session_meta_event(payload, summary, timestamp, line_number)
    planner_artifact = planner_artifact_from_envelope(envelope)
    if planner_artifact:
        artifact_summary = planner_artifact_summary(planner_artifact)
        return {
            **base,
            "type": "planner_artifact",
            "declared_source_layer": "declared",
            "planner_artifact": artifact_summary,
            "item": {
                "type": "plan_update",
                "status": "completed",
                "name": "planner_artifact",
                "text": compact_text(artifact_summary.get("summary") or "Planner artifact declared", 240),
            },
        }
    if envelope_type == "turn_context":
        return {
            **base,
            "item": {
                "type": "plan_update",
                "status": "completed",
                "text": compact_text("Turn context captured", 160),
            },
        }
    if envelope_type == "compacted":
        return {
            **base,
            "item": {
                "type": "agent_message",
                "status": "completed",
                "text": "Context compacted",
            },
        }
    if envelope_type == "event_msg":
        return rollout_event_msg_to_viewer_event(payload, base)
    if envelope_type == "response_item":
        return rollout_response_item_to_viewer_event(payload, base)
    return {
        **base,
        "item": {
            "type": "rollout_event",
            "status": "completed",
            "name": payload_type or envelope_type,
        },
    }


def rollout_session_meta_event(payload: dict, summary: dict, timestamp: str, line_number: int) -> dict:
    trace_meta = dict(summary.get("trace_meta") or {})
    return {
        "type": "trace_lens.meta",
        "timestamp": timestamp,
        "_captured_at": timestamp,
        "thread_id": summary.get("thread_id") or first_string(payload.get("id")),
        "_line_number": line_number,
        "payload": {
            "source_kind": "codex-session",
            "cwd": first_string(payload.get("cwd"), trace_meta.get("cwd")),
            "task_title": first_string(trace_meta.get("taskTitle")),
            "subtitle": first_string(trace_meta.get("subtitle")),
            "originator": first_string(payload.get("originator"), trace_meta.get("originator")),
            "cli_version": first_string(payload.get("cli_version"), trace_meta.get("cliVersion")),
            "thread_id": summary.get("thread_id") or first_string(payload.get("id")),
            "thread_source": first_string(payload.get("thread_source"), trace_meta.get("threadSource")),
            "agent_role": first_string(summary.get("role"), "main"),
            "agent_nickname": first_string(summary.get("nickname")),
            "parent_thread_id": first_string(summary.get("parent_thread_id"), trace_meta.get("parentThreadId")),
            "model": first_string(summary.get("model"), trace_meta.get("model")),
            "reasoning": first_string(summary.get("reasoning"), trace_meta.get("reasoning")),
        },
    }


def rollout_event_msg_to_viewer_event(payload: dict, base: dict) -> dict:
    payload_type = first_string(payload.get("type"), "event_msg")
    if payload_type == "task_started":
        timestamp = first_string(payload.get("started_at"), base.get("timestamp"))
        return {**base, "type": "turn.started", "timestamp": timestamp, "_captured_at": timestamp, "turn_id": first_string(payload.get("turn_id"))}
    if payload_type == "task_complete":
        timestamp = first_string(payload.get("completed_at"), base.get("timestamp"))
        return {**base, "type": "turn.completed", "timestamp": timestamp, "_captured_at": timestamp, "turn_id": first_string(payload.get("turn_id"))}
    if payload_type == "token_count":
        info = payload.get("info") if isinstance(payload.get("info"), dict) else {}
        usage = numeric_usage(info.get("total_token_usage") or {})
        last_usage = numeric_usage(info.get("last_token_usage") or {})
        return {
            **base,
            "token_total_usage": usage,
            "token_last_usage": last_usage,
            "usage_contract": "rollout_total_token_usage_cumulative",
            "item": {
                "type": "token_count",
                "status": "completed",
                "text": token_count_label(usage),
            },
        }
    if payload_type in {"user_message", "agent_message"}:
        return {
            **base,
            "item": {
                "type": "agent_message",
                "status": "completed",
                "text": compact_text(first_string(payload.get("message"), payload.get("last_agent_message"), payload_type), 240),
            },
        }
    if payload_type == "patch_apply_end":
        status = "completed" if payload.get("success") is not False else "failed"
        changes = payload.get("changes") if isinstance(payload.get("changes"), dict) else {}
        return {
            **base,
            "type": "item.completed" if status == "completed" else "item.failed",
            "item": {
                "type": "file_change",
                "status": status,
                "path": compact_text(", ".join(sorted(map(str, changes.keys()))) if changes else "patch apply", 180),
            },
        }
    if payload_type.endswith("_end") or payload_type.endswith("_output"):
        return {
            **base,
            "item": {
                "type": "tool_call",
                "status": first_string(payload.get("status"), "completed"),
                "name": payload_type,
                "tool_name": payload_type,
            },
        }
    return {
        **base,
        "item": {
            "type": "rollout_event",
            "status": "completed",
            "name": payload_type,
        },
    }


def rollout_response_item_to_viewer_event(payload: dict, base: dict) -> dict:
    payload_type = first_string(payload.get("type"), "response_item")
    call_id = first_string(payload.get("call_id"), payload.get("id"))
    if payload_type in {"function_call", "custom_tool_call", "tool_search_call", "image_generation_call"}:
        return {
            **base,
            "type": "item.started",
            "item": {
                "type": "tool_call",
                "id": call_id,
                "status": first_string(payload.get("status"), "started"),
                "tool_name": first_string(payload.get("name"), payload_type),
                "name": first_string(payload.get("name"), payload_type),
            },
        }
    if payload_type in {"function_call_output", "custom_tool_call_output", "tool_search_output"}:
        return {
            **base,
            "item": {
                "type": "tool_call",
                "id": call_id,
                "status": first_string(payload.get("status"), "completed"),
                "tool_name": payload_type,
                "name": payload_type,
            },
        }
    if payload_type in {"message", "agent_message"}:
        return {
            **base,
            "item": {
                "type": "agent_message",
                "status": "completed",
                "text": compact_text(response_message_text(payload) or payload_type, 240),
            },
        }
    if payload_type == "reasoning":
        return {
            **base,
            "item": {
                "type": "plan_update",
                "status": "completed",
                "text": "Reasoning step",
            },
        }
    return {
        **base,
        "item": {
            "type": "rollout_event",
            "status": first_string(payload.get("status"), "completed"),
            "name": payload_type,
        },
    }


def response_message_text(payload: dict) -> str:
    content = payload.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict):
                text = first_string(item.get("text"), item.get("input_text"))
                if text:
                    parts.append(text)
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(parts)
    return ""


def token_count_label(usage: dict) -> str:
    total = int(usage.get("input_tokens", 0) or 0) + int(usage.get("output_tokens", 0) or 0)
    if not total:
        return "Token snapshot"
    return f"Token snapshot {total:,}"


def watch_loop(state: TraceIndexState, stop_event: threading.Event, poll_seconds: float) -> None:
    while not stop_event.is_set():
        try:
            state.render_if_changed()
        except Exception as exc:  # pragma: no cover - defensive runtime loop
            state.record_error(exc)
        stop_event.wait(poll_seconds)


def project_filter_from_env() -> list[str]:
    value = os.environ.get("CODEX_TRACE_LENS_INCLUDE_PROJECTS", "")
    return [part for part in value.split(",") if part.strip()]


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--logs-dir", type=Path, default=DEFAULT_LOGS_DIR, help="Directory containing codex-run-*.jsonl traces.")
    parser.add_argument("--host", default="127.0.0.1", help="Host interface to bind.")
    parser.add_argument("--port", type=int, default=8765, help="Port to bind.")
    parser.add_argument("--poll-seconds", type=float, default=1.0, help="Trace directory polling interval.")
    parser.add_argument("--refresh-seconds", type=float, default=15.0, help="Browser fallback polling interval.")
    parser.add_argument("--max-runs", type=int, default=renderer.DEFAULT_MAX_RUNS, help="Maximum newest runs to embed. Use 0 for unlimited.")
    parser.add_argument("--sessions-dir", type=Path, default=DEFAULT_SESSIONS_DIR, help="Read-only Codex sessions rollout directory.")
    parser.add_argument("--session-days", type=int, default=DEFAULT_SESSION_DAYS, help="Recent session days to index, including today.")
    parser.add_argument("--no-sessions", action="store_true", help="Disable read-only import from Codex sessions rollout files.")
    parser.add_argument("--include-project", action="append", default=[], help="Only show Desktop sessions for this project label. Repeat or comma-separate values. Env: CODEX_TRACE_LENS_INCLUDE_PROJECTS.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    logs_dir = args.logs_dir.resolve()
    index_path = logs_dir / "index.html"
    sessions_dir = None if args.no_sessions else args.sessions_dir.expanduser().resolve()
    include_projects = list(project_filter_from_env()) + list(args.include_project or [])
    state = TraceIndexState(
        logs_dir=logs_dir,
        index_path=index_path,
        refresh_seconds=args.refresh_seconds,
        max_runs=args.max_runs,
        sessions_dir=sessions_dir,
        session_days=args.session_days,
        include_projects=include_projects,
    )
    state.render_if_changed(force=True)

    stop_event = threading.Event()
    watcher = threading.Thread(target=watch_loop, args=(state, stop_event, max(0.25, args.poll_seconds)), daemon=True)
    watcher.start()

    handler = make_handler(state)
    server = ThreadingHTTPServer((args.host, args.port), handler)
    url = f"http://{args.host}:{args.port}/"
    print(f"Codex Trace Viewer live server: {url}", flush=True)
    print(f"Serving trace directory: {logs_dir}", flush=True)
    if sessions_dir:
        print(f"Importing Codex sessions read-only: {sessions_dir} ({args.session_days}d)", flush=True)
    if state.include_projects:
        print(f"Filtering Desktop sessions to projects: {', '.join(sorted(state.include_projects))}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
