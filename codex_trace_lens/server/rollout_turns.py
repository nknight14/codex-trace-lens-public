"""Rollout turn parsing and membership helpers for the live server."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from codex_trace_lens.coordination import infer_rollout_turn_coordination_mode, normalize_coordination_role
from codex_trace_lens.server.planner_artifacts import (
    attach_planner_artifacts_to_turns,
    planner_artifact_record,
)
from codex_trace_lens.text_utils import compact_text, first_string, iso_to_epoch_ms

JsonObject = dict[str, Any]


def safe_int(value: object) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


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


def rollout_turn_summaries_from_file(path: Path, summary: dict, child_summaries: list[dict] | None = None) -> list[dict]:
    turns: list[dict] = []
    token_snapshots: list[dict] = []
    planner_records: list[dict] = []
    current: dict | None = None
    pending_user_texts: list[str] = []
    latest_ms = iso_to_epoch_ms(summary.get("first_ts", "")) or 0
    previous_end_ms = latest_ms

    def open_turn(timestamp: str, turn_id: str = "", line_number: int = 0) -> None:
        nonlocal current, pending_user_texts, previous_end_ms
        start_ms = iso_to_epoch_ms(timestamp) or previous_end_ms or latest_ms
        current = {
            "number": len(turns) + 1,
            "turnId": turn_id,
            "startMs": start_ms,
            "endMs": start_ms,
            "startLine": line_number,
            "endLine": line_number,
            "eventCount": 0,
            "toolCount": 0,
            "fileCount": 0,
            "userTexts": list(pending_user_texts),
            "open": False,
        }
        pending_user_texts = []

    def close_turn(timestamp: str, open_state: bool = False, line_number: int = 0) -> None:
        nonlocal current, previous_end_ms
        if not current:
            return
        end_ms = iso_to_epoch_ms(timestamp) or current["startMs"]
        current["endMs"] = max(int(current["startMs"]), int(end_ms))
        if line_number:
            current["endLine"] = max(int(current.get("endLine") or 0), line_number)
        current["open"] = bool(open_state)
        current["usage"] = usage_delta_between_snapshots(token_snapshots, int(current["startMs"]), int(current["endMs"]))
        add_child_rollout_counts(current, child_summaries or [])
        turns.append(finalize_rollout_turn(current))
        previous_end_ms = int(current["endMs"])
        current = None

    try:
        handle = path.open("r", encoding="utf-8", errors="replace")
    except OSError:
        return []

    with handle:
        for line_number, line in enumerate(handle, start=1):
            raw = line.strip()
            if not raw:
                continue
            try:
                envelope = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(envelope, dict):
                continue
            payload = envelope.get("payload") if isinstance(envelope.get("payload"), dict) else {}
            envelope_type = first_string(envelope.get("type"))
            payload_type = first_string(payload.get("type"))
            timestamp = first_string(envelope.get("timestamp"), payload.get("timestamp"), payload.get("started_at"), payload.get("completed_at"), summary.get("first_ts"), summary.get("last_ts"))
            event_ms = iso_to_epoch_ms(timestamp)
            if event_ms:
                latest_ms = max(latest_ms, event_ms)
            planner_record = planner_artifact_record(envelope, line_number, timestamp)
            if planner_record:
                planner_records.append(planner_record)

            if envelope_type == "event_msg" and payload_type == "task_started":
                if current:
                    close_turn(timestamp, open_state=True, line_number=max(1, line_number - 1))
                open_turn(first_string(payload.get("started_at"), timestamp), first_string(payload.get("turn_id")), line_number)
            elif envelope_type == "event_msg" and payload_type == "task_complete" and not current:
                open_turn(first_string(payload.get("completed_at"), timestamp), first_string(payload.get("turn_id")), line_number)

            if envelope_type == "response_item":
                text = user_text_from_response_item(payload)
                if text:
                    if current:
                        current.setdefault("userTexts", []).append(text)
                    else:
                        pending_user_texts.append(text)

            if envelope_type == "event_msg" and payload_type == "token_count":
                info = payload.get("info") if isinstance(payload.get("info"), dict) else {}
                total_usage = numeric_usage(info.get("total_token_usage") or {})
                if total_usage and event_ms:
                    token_snapshots.append({"ms": event_ms, "usage": total_usage})

            if current:
                current["eventCount"] = int(current.get("eventCount") or 0) + 1
                current["endMs"] = max(int(current.get("endMs") or current["startMs"]), event_ms or int(current["endMs"]))
                current["endLine"] = max(int(current.get("endLine") or 0), line_number)
                if envelope_type == "response_item" and payload_type in {"function_call", "function_call_output", "custom_tool_call", "custom_tool_call_output", "tool_search_call", "tool_search_output", "image_generation_call"}:
                    current["toolCount"] = int(current.get("toolCount") or 0) + 1
                if envelope_type == "event_msg" and payload_type == "patch_apply_end":
                    current["fileCount"] = int(current.get("fileCount") or 0) + 1

            if envelope_type == "event_msg" and payload_type == "task_complete" and current:
                close_turn(first_string(payload.get("completed_at"), timestamp), open_state=False, line_number=line_number)

    if current:
        close_turn(summary.get("last_ts", ""), open_state=True)
    attach_planner_artifacts_to_turns(turns, planner_records)
    return turns


def finalize_rollout_turn(turn: dict) -> dict:
    start_ms = int(turn.get("startMs") or 0)
    end_ms = int(turn.get("endMs") or start_ms)
    number = int(turn.get("number") or 0)
    title = ""
    for text in reversed(turn.get("userTexts") or []):
        title = extract_task_title_from_text(text, max_chars=96)
        if title:
            break
    if not title:
        title = f"Turn {number} · {format_epoch_time_label(start_ms)}"
    return {
        "number": number,
        "turnId": first_string(turn.get("turnId")),
        "title": title,
        "startMs": start_ms,
        "endMs": end_ms,
        "startLine": int(turn.get("startLine") or 0),
        "endLine": int(turn.get("endLine") or 0),
        "durationMs": max(0, end_ms - start_ms),
        "eventCount": int(turn.get("eventCount") or 0),
        "toolCount": int(turn.get("toolCount") or 0),
        "fileCount": int(turn.get("fileCount") or 0),
        "subagentCount": int(turn.get("subagentCount") or 0),
        "subagentRoles": sorted({first_string(role) for role in (turn.get("subagentRoles") or []) if first_string(role)}),
        "coordinationMode": infer_rollout_turn_coordination_mode(turn),
        "declaredEvidence": turn.get("declaredEvidence") if isinstance(turn.get("declaredEvidence"), dict) else {},
        "declaredEvidenceCount": int(turn.get("declaredEvidenceCount") or 0),
        "plannerArtifactCount": int(turn.get("plannerArtifactCount") or 0),
        "usage": turn.get("usage") if isinstance(turn.get("usage"), dict) else {},
        "open": bool(turn.get("open")),
    }


def rollout_turn_key(turn: dict) -> str:
    turn_id = first_string(turn.get("turnId"), turn.get("turn_id"))
    if turn_id:
        return f"id:{turn_id}"
    number = safe_int(turn.get("number"))
    start_ms = safe_int(turn.get("startMs"))
    end_ms = safe_int(turn.get("endMs"))
    target_index = safe_int(turn.get("targetIndex"))
    return f"{number if number else ''}:{start_ms if start_ms else ''}:{end_ms if end_ms else ''}:{target_index if target_index else ''}"


def rollout_turn_matches_key(turn: dict, key: str) -> bool:
    if rollout_turn_key(turn) == key:
        return True
    turn_id = first_string(turn.get("turnId"), turn.get("turn_id"))
    if turn_id and key in {turn_id, f"id:{turn_id}"}:
        return True
    parts = str(key or "").split(":")
    number = safe_int(parts[0] if len(parts) > 0 else "")
    start_ms = safe_int(parts[1] if len(parts) > 1 else "")
    target_index = safe_int(parts[3] if len(parts) > 3 else "")
    if number and safe_int(turn.get("number")) == number:
        return True
    if start_ms and abs(safe_int(turn.get("startMs")) - start_ms) <= 1000:
        return True
    if target_index and safe_int(turn.get("targetIndex")) == target_index:
        return True
    return False


def add_child_rollout_counts(turn: dict, child_summaries: list[dict]) -> None:
    start_ms = int(turn.get("startMs") or 0)
    end_ms = int(turn.get("endMs") or start_ms)
    count = 0
    child_events = 0
    roles: set[str] = set()
    for child in child_summaries:
        child_start = iso_to_epoch_ms(child.get("first_ts", ""))
        child_end = iso_to_epoch_ms(child.get("last_ts", "")) or child_start
        if not child_start:
            continue
        if child_start <= end_ms and child_end >= start_ms:
            count += 1
            child_events += int(child.get("event_count") or 0)
            role = first_string(child.get("role"))
            if role:
                roles.add(role)
    if count:
        turn["subagentCount"] = count
        turn["eventCount"] = int(turn.get("eventCount") or 0) + child_events
        turn["subagentRoles"] = sorted(roles)


def usage_delta_between_snapshots(snapshots: list[dict], start_ms: int, end_ms: int) -> dict:
    end_usage: dict | None = None
    before_usage: dict = {}
    for snapshot in sorted(snapshots, key=lambda item: int(item.get("ms") or 0)):
        ms = int(snapshot.get("ms") or 0)
        usage = snapshot.get("usage") if isinstance(snapshot.get("usage"), dict) else {}
        if ms < start_ms:
            before_usage = usage
        if ms <= end_ms:
            end_usage = usage
    if not end_usage:
        return {}
    keys = set(end_usage) | set(before_usage)
    delta: dict[str, int] = {}
    for key in keys:
        value = int(end_usage.get(key) or 0) - int(before_usage.get(key) or 0)
        if value > 0:
            delta[key] = value
    return delta


def format_epoch_time_label(ms: int) -> str:
    if not ms:
        return "-"
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%H:%M")


def event_belongs_to_turn(event: dict, turn: dict, start_ms: int, end_ms: int) -> bool:
    start_line = safe_int(turn.get("startLine"))
    end_line = safe_int(turn.get("endLine"))
    line_number = safe_int(event.get("_line_number"))
    if start_line and end_line and line_number:
        return start_line <= line_number <= end_line
    turn_id = first_string(turn.get("turnId"))
    event_turn_id = first_string(event.get("turn_id"))
    if turn_id and event_turn_id:
        return turn_id == event_turn_id
    return event_overlaps_half_open_window(event, start_ms, end_ms)


def event_overlaps_half_open_window(event: dict, start_ms: int, end_ms: int) -> bool:
    if not start_ms and not end_ms:
        return True
    timestamp = first_string(event.get("timestamp"), event.get("_captured_at"))
    event_ms = iso_to_epoch_ms(timestamp)
    if not event_ms:
        return False
    if end_ms and end_ms > start_ms:
        return start_ms <= event_ms < end_ms
    return event_ms == start_ms


def event_sort_key(event: dict) -> tuple[float, str]:
    timestamp = first_string(event.get("timestamp"), event.get("_captured_at"))
    if not timestamp:
        return (0.0, event.get("type", ""))
    try:
        parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        return (parsed.timestamp(), event.get("type", ""))
    except ValueError:
        return (0.0, event.get("type", ""))
