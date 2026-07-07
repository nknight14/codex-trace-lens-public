"""Summarize Codex JSONL traces for performance and cost analysis."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from codex_trace_lens import thresholds
from codex_trace_lens.analysis import trace_report as trace
from codex_trace_lens.contracts import PERFORMANCE_SCHEMA
from codex_trace_lens.planner_artifacts import planner_artifact_from_envelope, planner_artifact_summary
from codex_trace_lens.text_utils import first_string


JsonObject = dict[str, Any]
SCHEMA_VERSION = PERFORMANCE_SCHEMA


def event_time_ms(event: JsonObject) -> int | None:
    item = trace.item(event)
    for key in (
        "_captured_at",
        "timestamp",
        "time",
        "created_at",
        "started_at",
        "completed_at",
        "start_time",
        "end_time",
    ):
        value = event.get(key)
        parsed = parse_time_ms(value)
        if parsed is not None:
            return parsed
    for key in ("timestamp", "time", "created_at", "started_at", "completed_at"):
        parsed = parse_time_ms(item.get(key))
        if parsed is not None:
            return parsed
    return None


def parse_time_ms(value: Any) -> int | None:
    if isinstance(value, (int, float)):
        number = float(value)
        return int(number * 1000 if number < 10_000_000_000 else number)
    if isinstance(value, str) and value.strip():
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            return int(datetime.fromisoformat(text).timestamp() * 1000)
        except ValueError:
            return None
    return None


def summarize(path: Path) -> JsonObject:
    events = with_desktop_multi_agent_events(trace.load_events(path))
    roles = trace.collab_thread_roles(events)
    timed = [(event, time_ms) for event in events if (time_ms := event_time_ms(event)) is not None]
    start_ms = min((time_ms for _, time_ms in timed), default=None)
    end_ms = max((time_ms for _, time_ms in timed), default=None)
    duration_ms = (end_ms - start_ms) if start_ms is not None and end_ms is not None else None
    turns = sum(1 for event in events if trace.event_type(event) == "turn.completed")
    usage = normalized_usage(trace.token_usage(events))
    actors = actor_windows(events, roles)
    subagents = subagent_spans(events, roles)
    commands = command_durations(events)
    gaps = idle_gaps(timed)
    usage_status = usage_telemetry(events, usage)
    lifecycle = lifecycle_state(events)
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": str(path),
        "run": {
            "id": path.stem,
            "source": str(path),
            "event_count": len(events),
            "turn_count": turns,
            "started_ms": start_ms,
            "ended_ms": end_ms,
            "duration_ms": duration_ms,
            "timed_event_count": len(timed),
            "usage_state": usage_status["state"],
            "lifecycle_state": lifecycle,
        },
        "metrics": performance_metrics(duration_ms, usage, actors, subagents, commands, gaps, events),
        "usage_telemetry": usage_status,
        "events": len(events),
        "turns": turns,
        "duration_ms": duration_ms,
        "lifecycle_state": lifecycle,
        "usage": usage,
        "actors": actors,
        "subagents": subagents,
        "commands": commands,
        "idle_gaps": gaps,
    }


def with_desktop_multi_agent_events(events: list[JsonObject]) -> list[JsonObject]:
    calls: dict[str, tuple[JsonObject, JsonObject, JsonObject]] = {}
    enriched: list[JsonObject] = []
    for event in events:
        enriched.append(event)
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        if event.get("type") != "response_item" or not isinstance(payload, dict):
            continue
        payload_type = payload.get("type")
        if payload_type == "function_call" and payload.get("namespace") == "multi_agent_v1":
            name = str(payload.get("name") or "")
            if name in {"spawn_agent", "wait_agent", "close_agent"}:
                call_id = str(payload.get("call_id") or "")
                if call_id:
                    calls[call_id] = (event, payload, parse_json_object(payload.get("arguments")))
            continue
        if payload_type != "function_call_output":
            continue
        call_id = str(payload.get("call_id") or "")
        if call_id not in calls:
            continue
        call_event, call_payload, arguments = calls[call_id]
        collab_event = desktop_multi_agent_output_event(call_event, call_payload, arguments, event, payload)
        if collab_event:
            enriched.append(collab_event)
    return enriched


def desktop_multi_agent_output_event(
    call_event: JsonObject,
    call_payload: JsonObject,
    arguments: JsonObject,
    output_event: JsonObject,
    output_payload: JsonObject,
) -> JsonObject | None:
    name = str(call_payload.get("name") or "")
    output = parse_json_object(output_payload.get("output"))
    if name == "spawn_agent":
        receiver_ids = [first_string(output.get("agent_id"), output.get("thread_id"), output.get("id"))]
        tool = "spawn_agent"
        agents_states: dict[str, JsonObject] = {}
    elif name == "wait_agent":
        status_map = output.get("status") if isinstance(output.get("status"), dict) else {}
        receiver_ids = receiver_ids_from_arguments(arguments)
        for thread_id in status_map:
            text = str(thread_id)
            if text and text not in receiver_ids:
                receiver_ids.append(text)
        tool = "wait"
        agents_states = {str(thread_id): normalize_desktop_agent_state(state) for thread_id, state in status_map.items()}
    elif name == "close_agent":
        receiver_ids = receiver_ids_from_arguments(arguments)
        tool = "close_agent"
        previous_status = output.get("previous_status")
        agents_states = {}
        if len(receiver_ids) == 1 and previous_status is not None:
            agents_states = {receiver_ids[0]: normalize_desktop_agent_state(previous_status)}
    else:
        return None
    receiver_ids = [thread_id for thread_id in receiver_ids if thread_id]
    if not receiver_ids:
        return None
    return {
        "type": "item.completed",
        "_captured_at": first_string(output_event.get("timestamp"), output_event.get("_captured_at")),
        "timestamp": first_string(output_event.get("timestamp"), output_event.get("_captured_at")),
        "_line_number": output_event.get("_line_number"),
        "item": {
            "id": first_string(call_payload.get("call_id"), call_payload.get("id")),
            "type": "collab_tool_call",
            "tool": tool,
            "prompt": desktop_spawn_prompt(arguments),
            "receiver_thread_ids": receiver_ids,
            "agents_states": agents_states,
            "role": first_string(arguments.get("agent_type")),
            "agent": first_string(arguments.get("agent_type")),
            "status": "completed",
            "source": "desktop_multi_agent_v1",
        },
    }


def receiver_ids_from_arguments(arguments: JsonObject) -> list[str]:
    ids: list[str] = []
    target = first_string(arguments.get("target"))
    if target:
        ids.append(target)
    targets = arguments.get("targets")
    if isinstance(targets, list):
        ids.extend(str(target) for target in targets if target)
    return ids


def normalize_desktop_agent_state(state: object) -> JsonObject:
    if isinstance(state, dict):
        if "completed" in state:
            return {"status": "completed", "message": str(state.get("completed") or "")}
        if "failed" in state:
            return {"status": "failed", "message": str(state.get("failed") or "")}
        if "error" in state:
            return {"status": "failed", "message": str(state.get("error") or "")}
        return {"status": str(state.get("status") or "unknown"), "message": str(state.get("message") or "")}
    if isinstance(state, str):
        text = state.strip()
        return {"status": text.lower() or "unknown", "message": text}
    return {"status": "completed" if state else "unknown", "message": str(state or "")}


def desktop_spawn_prompt(arguments: JsonObject) -> str:
    text = first_string(arguments.get("message"))
    if text:
        return text
    items = arguments.get("items")
    if isinstance(items, list):
        parts = [first_string(item.get("text")) for item in items if isinstance(item, dict)]
        return "\n".join(part for part in parts if part)
    return ""


def parse_json_object(value: object) -> JsonObject:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def lifecycle_state(events: list[JsonObject]) -> str:
    if not events:
        return "waiting"
    terminal = any(trace.event_type(event) in {"turn.completed", "thread.completed", "session.completed", "response.completed"} for event in events)
    if terminal:
        return "completed"
    failed = any(trace.event_status(event) == "failed" or trace.event_type(event) == "error" for event in events)
    if failed:
        return "failed"
    if not any(event_time_ms(event) is not None for event in events):
        return "waiting"
    return "running"


def performance_metrics(
    duration_ms: int | None,
    usage: JsonObject,
    actors: list[JsonObject],
    subagents: list[JsonObject],
    commands: list[JsonObject],
    gaps: list[JsonObject],
    events: list[JsonObject],
) -> JsonObject:
    input_tokens = int(usage.get("input_tokens") or 0)
    output_tokens = int(usage.get("output_tokens") or 0)
    cached_input_tokens = int(usage.get("cached_input_tokens") or 0)
    total_tokens = input_tokens + output_tokens
    delegation = delegation_concurrency_metrics(subagents, events)
    lifecycle = subagent_lifecycle_metrics(subagents)
    quality = delegation_quality_metrics(events, trace.collab_thread_roles(events))
    completed_commands = [command for command in commands if not command.get("pending")]
    return {
        "duration_ms": duration_ms,
        "actor_count": len(actors),
        "subagent_count": len(subagents),
        "command_count": len(commands),
        "completed_command_count": len(completed_commands),
        "idle_gap_count": len(gaps),
        "total_tokens": total_tokens,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cached_input_tokens": cached_input_tokens,
        "cache_ratio": (cached_input_tokens / input_tokens) if input_tokens else None,
        "tokens_per_command": (total_tokens / len(completed_commands)) if completed_commands else None,
        **delegation,
        **lifecycle,
        **quality,
        **parallel_write_metrics(events),
    }


def delegation_concurrency_metrics(subagents: list[JsonObject], events: list[JsonObject]) -> JsonObject:
    intervals: list[tuple[int, int]] = []
    total_run_ms = 0
    for span in subagents:
        start_ms = span.get("spawn_ms")
        run_ms = span.get("run_ms")
        if not isinstance(start_ms, int) or not isinstance(run_ms, int) or run_ms <= 0:
            continue
        end_ms = start_ms + run_ms
        intervals.append((start_ms, end_ms))
        total_run_ms += run_ms

    if intervals:
        points: list[tuple[int, int]] = []
        for start_ms, end_ms in intervals:
            points.append((start_ms, 1))
            points.append((end_ms, -1))
        active = 0
        max_concurrent = 0
        for _, delta in sorted(points, key=lambda item: (item[0], item[1])):
            active += delta
            max_concurrent = max(max_concurrent, active)
        agent_wall_ms = max(end_ms for _, end_ms in intervals) - min(start_ms for start_ms, _ in intervals)
    else:
        max_concurrent = 0
        agent_wall_ms = None

    return {
        "max_concurrent_agents": max_concurrent,
        "parallel_efficiency": (total_run_ms / agent_wall_ms) if agent_wall_ms else None,
        "main_wait_blocked_ms": main_wait_blocked_ms(events),
    }


def subagent_lifecycle_metrics(subagents: list[JsonObject]) -> JsonObject:
    close_lags = [
        int(item.get("close_lag_ms") or 0)
        for item in subagents
        if isinstance(item.get("close_lag_ms"), (int, float)) and not isinstance(item.get("close_lag_ms"), bool)
    ]
    return {
        "completed_closed_agent_count": count_subagent_lifecycle(subagents, "completed_closed"),
        "completed_open_agent_count": count_subagent_lifecycle(subagents, "completed_open"),
        "orphaned_agent_count": count_subagent_lifecycle(subagents, "orphaned"),
        "closed_unwaited_agent_count": count_subagent_lifecycle(subagents, "closed_unwaited"),
        "close_lagged_agent_count": sum(1 for value in close_lags if value >= thresholds.SUBAGENT_CLOSE_LAG_MS),
        "subagent_close_lag_count": len(close_lags),
        "subagent_close_lag_total_ms": sum(close_lags),
    }


def count_subagent_lifecycle(subagents: list[JsonObject], state: str) -> int:
    return sum(1 for item in subagents if item.get("lifecycle_state") == state)


def parallel_write_metrics(events: list[JsonObject]) -> JsonObject:
    summaries: list[JsonObject] = []
    for event in events:
        artifact = planner_artifact_from_envelope(event)
        if artifact:
            summaries.append(planner_artifact_summary(artifact))
    if not summaries:
        return {}
    result = {
        "work_package_plan_count": sum(int(summary.get("workPackageCount") or 0) for summary in summaries),
        "write_lease_count": sum(int(summary.get("writeLeaseCount") or 0) for summary in summaries),
    }
    optional_map = {
        "parallel_write_package_count": "parallelWritePackageCount",
        "write_conflict_count": "writeConflictCount",
        "main_unplanned_edit_count": "mainUnplannedEditCount",
        "review_after_parallel_write_count": "reviewAfterParallelWriteCount",
    }
    for target, source in optional_map.items():
        values = [int(summary[source]) for summary in summaries if isinstance(summary.get(source), int)]
        if values:
            result[target] = sum(values)
    return result


def main_wait_blocked_ms(events: list[JsonObject]) -> int:
    starts: dict[str, int] = {}
    total = 0
    for event in events:
        item = trace.item(event)
        if trace.item_type(event) != "collab_tool_call" or str(item.get("tool") or "") != "wait":
            continue
        time_ms = event_time_ms(event)
        if time_ms is None:
            continue
        key = str(item.get("id") or event.get("_line_number") or len(starts))
        status = trace.event_status(event)
        if status in {"started", "in_progress"}:
            starts[key] = time_ms
        elif status == "completed" and key in starts:
            total += max(0, time_ms - starts.pop(key))
    return total


def delegation_quality_metrics(events: list[JsonObject], roles: dict[str, str]) -> JsonObject:
    counts = {
        "reviewer_accept_count": 0,
        "reviewer_fix_required_count": 0,
        "reviewer_reject_count": 0,
        "reviewer_unknown_count": 0,
        "delegated_verification_pass_count": 0,
        "delegated_verification_fail_count": 0,
        "delegated_verification_unknown_count": 0,
    }
    for event in events:
        item = trace.item(event)
        if trace.item_type(event) != "collab_tool_call" or str(item.get("tool") or "") != "wait":
            continue
        if trace.event_status(event) != "completed":
            continue
        agent_states = item.get("agents_states")
        if not isinstance(agent_states, dict):
            continue
        for thread_id, state in agent_states.items():
            message = agent_state_message(state)
            role = roles.get(str(thread_id)) or trace.collab_actor_for_event(event, roles)
            outcome = reviewer_outcome_from_message(message)
            if role == "reviewer" or outcome != "unknown":
                counts[f"reviewer_{outcome}_count"] += 1
            verification = delegated_verification_from_message(message)
            counts[f"delegated_verification_{verification}_count"] += 1
    counts["reviewer_outcome_count"] = (
        counts["reviewer_accept_count"]
        + counts["reviewer_fix_required_count"]
        + counts["reviewer_reject_count"]
        + counts["reviewer_unknown_count"]
    )
    counts["delegated_verification_count"] = (
        counts["delegated_verification_pass_count"]
        + counts["delegated_verification_fail_count"]
        + counts["delegated_verification_unknown_count"]
    )
    return counts


def agent_state_message(state: object) -> str:
    if isinstance(state, dict):
        value = state.get("message")
        return str(value or "")
    return str(state or "")


def reviewer_outcome_from_message(message: str) -> str:
    text = message.strip().lower()
    if not text:
        return "unknown"
    first_line = text.splitlines()[0].strip()
    if re.search(r"\bfix[- ]required\b", text):
        return "fix_required"
    if re.search(r"\breject(?:ed)?\b", first_line):
        return "reject"
    if re.search(r"\baccept(?:ed)?\b", first_line):
        return "accept"
    return "unknown"


def delegated_verification_from_message(message: str) -> str:
    text = message.strip().lower()
    if not text:
        return "unknown"
    markers = list(re.finditer(r"(?im)^\s*verification:\s*(pass|fail)\b", message))
    if markers:
        return markers[-1].group(1).lower()
    if re.search(r"\bexit(?: code)?\s*[1-9]\d*\b|\btests?\s+failed\b|\bvalidation\s+failed\b|\bquality gate\s+failed\b|验证不通过|验证失败", text):
        return "fail"
    if re.search(r"\bexit(?: code)?\s*0\b|\btests?\s+passed\b|\bvalidation\s+passed\b|\bquality gate passed\b|\bpassed\b|验证通过|验证已过", text):
        return "pass"
    return "unknown"


def normalized_usage(usage: JsonObject) -> JsonObject:
    normalized = dict(usage)
    for key in ("input_tokens", "output_tokens", "cached_input_tokens"):
        value = normalized.get(key)
        normalized[key] = value if isinstance(value, int) and not isinstance(value, bool) else 0
    return normalized


def usage_telemetry(events: list[JsonObject], usage: JsonObject) -> JsonObject:
    total = int(usage.get("input_tokens") or 0) + int(usage.get("output_tokens") or 0)
    aggregation = "sum_usage_objects"
    usage_events = [
        event
        for event in events
        if isinstance(event.get("usage"), dict)
        and (int(event["usage"].get("input_tokens") or 0) + int(event["usage"].get("output_tokens") or 0)) > 0
    ]
    terminal = any(trace.event_type(event) in {"turn.completed", "thread.completed", "session.completed", "response.completed"} for event in events)
    if total > 0:
        return {
            "state": "reported",
            "label": "Reported",
            "total_tokens": total,
            "usage_event_count": len(usage_events),
            "aggregation": aggregation,
            "detail": f"{len(usage_events)} usage event{'s' if len(usage_events) != 1 else ''} captured; numeric usage fields summed as event deltas",
        }
    if terminal:
        return {
            "state": "missing",
            "label": "Unreported",
            "total_tokens": 0,
            "usage_event_count": 0,
            "aggregation": aggregation,
            "detail": "Trace has a terminal event but no usage object.",
        }
    return {
        "state": "pending",
        "label": "Pending",
        "total_tokens": 0,
        "usage_event_count": 0,
        "aggregation": aggregation,
        "detail": "No usage object has appeared yet.",
    }


def actor_windows(events: list[JsonObject], roles: dict[str, str]) -> list[JsonObject]:
    windows: dict[str, JsonObject] = {}
    for event in events:
        actor = trace.actor_for_event(event, roles)
        time_ms = event_time_ms(event)
        entry = windows.setdefault(actor, {"actor": actor, "events": 0, "first_ms": None, "last_ms": None})
        entry["events"] += 1
        if time_ms is None:
            continue
        entry["first_ms"] = time_ms if entry["first_ms"] is None else min(entry["first_ms"], time_ms)
        entry["last_ms"] = time_ms if entry["last_ms"] is None else max(entry["last_ms"], time_ms)
    for entry in windows.values():
        if entry["first_ms"] is not None and entry["last_ms"] is not None:
            entry["window_ms"] = entry["last_ms"] - entry["first_ms"]
        else:
            entry["window_ms"] = None
    return sorted(windows.values(), key=lambda item: (item["actor"] != "main", item["actor"]))


def subagent_spans(events: list[JsonObject], roles: dict[str, str]) -> list[JsonObject]:
    spans: dict[str, JsonObject] = {}
    for event in events:
        item = trace.item(event)
        if trace.item_type(event) != "collab_tool_call":
            continue
        tool = str(item.get("tool") or "")
        status = trace.event_status(event)
        time_ms = event_time_ms(event)
        receiver_ids = trace.collab_receiver_ids(item)
        agent_states = item.get("agents_states")
        result_completed_ids: set[str] = set()
        if tool == "wait" and status == "completed":
            if isinstance(agent_states, dict) and agent_states:
                result_completed_ids = completed_agent_state_ids(agent_states)
            else:
                result_completed_ids = set(receiver_ids)
        elif tool == "close_agent" and status == "completed" and isinstance(agent_states, dict):
            result_completed_ids = completed_agent_state_ids(agent_states)
        for thread_id in receiver_ids:
            role = roles.get(thread_id) or trace.collab_actor_for_event(event, roles)
            entry = spans.setdefault(
                thread_id,
                {
                    "thread_id": thread_id,
                    "role": role,
                    "spawn_ms": None,
                    "last_wait_ms": None,
                    "close_ms": None,
                    "events": 0,
                },
            )
            entry["events"] += 1
            if tool == "wait" and len(receiver_ids) > 1:
                entry["wait_scope"] = "batch"
            if tool == "spawn_agent" and time_ms is not None:
                entry["spawn_ms"] = time_ms if entry["spawn_ms"] is None else min(entry["spawn_ms"], time_ms)
            elif tool == "wait" and time_ms is not None and thread_id in result_completed_ids:
                entry["last_wait_ms"] = time_ms
            elif tool == "close_agent" and time_ms is not None:
                if thread_id in result_completed_ids:
                    entry["last_wait_ms"] = time_ms
                entry["close_ms"] = time_ms
    for entry in spans.values():
        end_ms = entry["close_ms"] if entry["close_ms"] is not None else entry["last_wait_ms"]
        if entry["spawn_ms"] is not None and end_ms is not None:
            entry["duration_ms"] = end_ms - entry["spawn_ms"]
        else:
            entry["duration_ms"] = None
        run_end_ms = entry["last_wait_ms"]
        if entry["spawn_ms"] is not None and run_end_ms is not None:
            entry["run_ms"] = max(0, run_end_ms - entry["spawn_ms"])
        else:
            entry["run_ms"] = None
        if entry["last_wait_ms"] is not None and entry["close_ms"] is not None:
            entry["close_lag_ms"] = max(0, entry["close_ms"] - entry["last_wait_ms"])
        else:
            entry["close_lag_ms"] = None
        entry["lifecycle_state"] = subagent_lifecycle_state(entry)
    return sorted(spans.values(), key=lambda item: (item["spawn_ms"] is None, item["spawn_ms"] or 0, item["role"]))


def subagent_lifecycle_state(entry: JsonObject) -> str:
    if entry.get("last_wait_ms") is not None and entry.get("close_ms") is not None:
        return "completed_closed"
    if entry.get("last_wait_ms") is not None:
        return "completed_open"
    if entry.get("close_ms") is not None:
        return "closed_unwaited"
    if entry.get("spawn_ms") is not None:
        return "orphaned"
    return "unknown"


def completed_agent_state_ids(agent_states: JsonObject) -> set[str]:
    completed: set[str] = set()
    for thread_id, state in agent_states.items():
        if not isinstance(state, dict):
            continue
        if str(state.get("status") or "").lower() == "completed":
            completed.add(str(thread_id))
    return completed


def command_durations(events: list[JsonObject]) -> list[JsonObject]:
    starts: dict[str, tuple[JsonObject, int | None]] = {}
    results: list[JsonObject] = []
    latest_ms = max((time_ms for event in events if (time_ms := event_time_ms(event)) is not None), default=None)
    for event in events:
        item = trace.item(event)
        if trace.item_type(event) != "command_execution":
            continue
        item_id = command_key(item, event)
        time_ms = event_time_ms(event)
        if trace.event_type(event).endswith(".started"):
            starts[item_id] = (event, time_ms)
            continue
        if trace.event_type(event).endswith(".completed"):
            started_event, start_ms = starts.get(item_id, ({}, None))
            command = item.get("command") or trace.item(started_event).get("command") or ""
            duration_ms = time_ms - start_ms if time_ms is not None and start_ms is not None else None
            starts.pop(item_id, None)
            results.append(
                {
                    "id": item_id,
                    "command": trace.compact_text(command, 140),
                    "duration_ms": duration_ms,
                    "exit_code": item.get("exit_code"),
                    "status": item.get("status") or trace.event_status(event),
                }
            )
    for item_id, (started_event, start_ms) in starts.items():
        item = trace.item(started_event)
        command = item.get("command") or item.get("cmd") or ""
        duration_ms = latest_ms - start_ms if latest_ms is not None and start_ms is not None else None
        results.append(
            {
                "id": item_id,
                "command": trace.compact_text(command, 140),
                "duration_ms": duration_ms,
                "exit_code": None,
                "status": item.get("status") or "in_progress",
                "pending": True,
            }
        )
    return results


def command_key(item: JsonObject, event: JsonObject) -> str:
    item_id = item.get("id")
    if item_id:
        return str(item_id)
    command = item.get("command") or item.get("cmd")
    if isinstance(command, str) and command:
        return command
    argv = item.get("argv")
    if isinstance(argv, list) and argv:
        return " ".join(str(part) for part in argv)
    index = event.get("_index", event.get("_line_number"))
    if isinstance(index, int) and not isinstance(index, bool):
        return f"cmd-{index}"
    return "cmd-unknown"


def idle_gaps(timed_events: list[tuple[JsonObject, int]], threshold_ms: int = thresholds.IDLE_GAP_MS, limit: int = 10) -> list[JsonObject]:
    gaps: list[JsonObject] = []
    ordered = sorted(timed_events, key=lambda entry: entry[1])
    for (previous, previous_ms), (current, current_ms) in zip(ordered, ordered[1:]):
        gap = current_ms - previous_ms
        if gap < threshold_ms:
            continue
        gaps.append(
            {
                "gap_ms": gap,
                "from": trace.compact_text(trace.label_for_event(previous), 100),
                "to": trace.compact_text(trace.label_for_event(current), 100),
            }
        )
    return sorted(gaps, key=lambda item: item["gap_ms"], reverse=True)[:limit]


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jsonl", type=Path, help="Path to a codex exec --json JSONL file.")
    parser.add_argument("-o", "--output", type=Path, help="Write summary JSON to this path. Defaults to stdout.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    summary = summarize(args.jsonl)
    payload = json.dumps(summary, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
