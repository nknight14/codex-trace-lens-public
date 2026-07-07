"""Build a compact Markdown/Mermaid view from `codex exec --json` JSONL.

The Codex JSONL event stream is useful but noisy. This script keeps the parser
schema-tolerant so it can survive small event-shape changes while still
extracting the details that matter for subagent observability: turns, item
activity, actors, usage, and failures.
"""

from __future__ import annotations

import argparse
import collections
import datetime as _dt
import json
import re
import sys
from importlib import metadata
from pathlib import Path
from typing import Any


JsonObject = dict[str, Any]
ROOT = Path(__file__).resolve().parents[2]


def role_rules_path() -> Path:
    candidates = [ROOT / "config" / "role-inference-rules.json"]
    try:
        distribution = metadata.distribution("codex-trace-lens")
        for file in metadata.files("codex-trace-lens") or []:
            if file.as_posix().endswith("codex_trace_lens_data/config/role-inference-rules.json"):
                candidates.append(Path(distribution.locate_file(file)))
    except metadata.PackageNotFoundError:
        pass
    return next((path for path in candidates if path.exists()), candidates[0])


ROLE_RULES_PATH = role_rules_path()


def load_events(path: Path) -> list[JsonObject]:
    events: list[JsonObject] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            raw = line.strip()
            if not raw:
                continue
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as exc:
                events.append(
                    {
                        "type": "parse_error",
                        "line_number": line_number,
                        "error": str(exc),
                    }
                )
                continue
            if isinstance(parsed, dict):
                parsed.setdefault("_line_number", line_number)
                events.append(parsed)
            else:
                events.append(
                    {
                        "type": "non_object_json",
                        "line_number": line_number,
                        "value_type": type(parsed).__name__,
                    }
                )
    return events


def event_type(event: JsonObject) -> str:
    for key in ("type", "event", "name"):
        value = event.get(key)
        if isinstance(value, str) and value:
            return value
    return "unknown"


def item(event: JsonObject) -> JsonObject:
    value = event.get("item")
    return value if isinstance(value, dict) else {}


def item_type(event: JsonObject) -> str:
    value = item(event).get("type")
    return value if isinstance(value, str) and value else ""


def event_status(event: JsonObject) -> str:
    for value in (event.get("status"), item(event).get("status")):
        if isinstance(value, str) and value:
            return value
    etype = event_type(event)
    if etype.endswith(".completed"):
        return "completed"
    if etype.endswith(".started"):
        return "started"
    if etype.endswith(".failed") or etype == "error":
        return "failed"
    return ""


def compact_text(value: Any, max_len: int = 90) -> str:
    if value is None:
        return ""
    text = str(value)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_len:
        return text
    return text[: max_len - 1].rstrip() + "..."


def collab_receiver_ids(call_item: JsonObject) -> list[str]:
    ids: list[str] = []
    receiver_ids = call_item.get("receiver_thread_ids")
    if isinstance(receiver_ids, list):
        ids.extend(str(thread_id) for thread_id in receiver_ids if thread_id)
    agent_states = call_item.get("agents_states")
    if isinstance(agent_states, dict):
        for thread_id in agent_states:
            text = str(thread_id)
            if text and text not in ids:
                ids.append(text)
    return ids


def load_role_inference_rules() -> JsonObject:
    try:
        data = json.loads(ROLE_RULES_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def infer_collab_role(text: Any, rules: JsonObject | None = None) -> str:
    value = str(text or "").lower()
    if not value:
        return ""
    config = rules if isinstance(rules, dict) else load_role_inference_rules()
    for rule in (config.get("rules", []) if isinstance(config.get("rules"), list) else []):
        if not isinstance(rule, dict):
            continue
        role = str(rule.get("role") or "")
        keywords = rule.get("keywords") if isinstance(rule.get("keywords"), list) else []
        if role and any(str(keyword).lower() in value for keyword in keywords):
            return role
    return str(config.get("fallbackRole") or "subagent")


def collab_role_from_item(call_item: JsonObject, rules: JsonObject | None = None) -> str:
    for key in ("agent", "agent_name", "subagent", "subagent_type", "thread_label", "role"):
        value = call_item.get(key)
        if isinstance(value, str) and value:
            return value
    return infer_collab_role(call_item.get("prompt"), rules)


def collab_thread_roles(events: list[JsonObject]) -> dict[str, str]:
    roles: dict[str, str] = {}
    rules = load_role_inference_rules()
    for event in events:
        it = item(event)
        if item_type(event) != "collab_tool_call":
            continue
        role = collab_role_from_item(it, rules)
        if not role:
            continue
        for thread_id in collab_receiver_ids(it):
            roles[thread_id] = role
    return roles


def collab_actor_for_event(event: JsonObject, roles: dict[str, str] | None = None) -> str:
    it = item(event)
    roles = roles or {}
    for thread_id in collab_receiver_ids(it):
        if thread_id in roles:
            return roles[thread_id]
    return collab_role_from_item(it)


def collab_tool_label(tool: Any) -> str:
    value = str(tool or "").lower()
    if value == "spawn_agent":
        return "Agent spawn"
    if value == "wait":
        return "Agent wait"
    if value == "close_agent":
        return "Agent close"
    return value or "Agent coordination"


def label_for_event(event: JsonObject, collab_roles: dict[str, str] | None = None) -> str:
    it = item(event)
    etype = event_type(event)
    itype = item_type(event)

    if itype == "collab_tool_call":
        return f"{etype}: {collab_tool_label(it.get('tool'))} {actor_for_event(event, collab_roles)}"
    if itype == "command_execution":
        return f"{etype}: {compact_text(it.get('command'))}"
    if itype in {"mcp_tool_call", "tool_call"}:
        tool = it.get("tool_name") or it.get("name") or it.get("server") or "tool"
        return f"{etype}: {tool}"
    if itype == "agent_message":
        return f"{etype}: {compact_text(it.get('text'))}"
    if itype:
        detail = it.get("id") or it.get("name") or it.get("path") or it.get("text")
        return f"{etype}: {itype} {compact_text(detail)}".strip()
    if etype == "turn.completed" and isinstance(event.get("usage"), dict):
        usage = event["usage"]
        return f"{etype}: {usage.get('input_tokens', 0)} in / {usage.get('output_tokens', 0)} out"
    if etype in {"SubagentStart", "SubagentStop"}:
        return f"{etype}: {actor_for_event(event)}"
    return etype


def actor_for_event(event: JsonObject, collab_roles: dict[str, str] | None = None) -> str:
    it = item(event)
    candidates = [
        event.get("agent"),
        event.get("agent_name"),
        event.get("subagent"),
        event.get("subagent_type"),
        event.get("thread_label"),
        event.get("thread_name"),
        it.get("agent"),
        it.get("agent_name"),
        it.get("subagent"),
        it.get("subagent_type"),
        it.get("thread_label"),
    ]
    for value in candidates:
        if isinstance(value, str) and value:
            return value

    etype = event_type(event).lower()
    itype = item_type(event)
    if itype == "collab_tool_call":
        return collab_actor_for_event(event, collab_roles)
    if "subagent" in etype:
        return "subagent"
    if itype == "command_execution":
        return "shell"
    if itype in {"mcp_tool_call", "tool_call"}:
        return "tool"
    if itype == "web_search":
        return "web"
    if itype == "file_change":
        return "files"
    return "main"


def token_usage(events: list[JsonObject]) -> dict[str, int]:
    totals: dict[str, int] = collections.Counter()
    for event in events:
        usage = event.get("usage")
        if not isinstance(usage, dict):
            continue
        for key, value in usage.items():
            if isinstance(value, int) and not isinstance(value, bool):
                totals[key] += value
    return dict(sorted(totals.items()))


def count_by(values: list[str]) -> dict[str, int]:
    return dict(collections.Counter(value or "unknown" for value in values).most_common())


def actor_summary(events: list[JsonObject], collab_roles: dict[str, str] | None = None) -> dict[str, dict[str, int]]:
    summary: dict[str, dict[str, int]] = collections.defaultdict(lambda: collections.Counter())
    for event in events:
        actor = actor_for_event(event, collab_roles)
        status = event_status(event) or "event"
        summary[actor]["events"] += 1
        summary[actor][status] += 1
    return {actor: dict(counts) for actor, counts in sorted(summary.items())}


def mermaid_id(prefix: str, index: int) -> str:
    return f"{prefix}_{index}"


def mermaid_label(text: str) -> str:
    text = text.replace("\\", "\\\\").replace('"', "'")
    text = text.replace("[", "(").replace("]", ")").replace("{", "(").replace("}", ")")
    return compact_text(text, 70)


def build_flowchart(events: list[JsonObject], max_events: int, collab_roles: dict[str, str] | None = None) -> str:
    lines = [
        "```mermaid",
        "flowchart TD",
        '  run["Codex JSONL run"]',
    ]
    previous = "run"
    visible_events = events[:max_events]
    for index, event in enumerate(visible_events, start=1):
        node_id = mermaid_id("event", index)
        label = mermaid_label(label_for_event(event, collab_roles))
        actor = mermaid_label(actor_for_event(event, collab_roles))
        status = event_status(event)
        suffix = f"\\n{status}" if status else ""
        lines.append(f'  {node_id}["{actor}: {label}{suffix}"]')
        lines.append(f"  {previous} --> {node_id}")
        previous = node_id
    if len(events) > max_events:
        omitted = len(events) - max_events
        lines.append(f'  omitted["... {omitted} more events omitted"]')
        lines.append(f"  {previous} --> omitted")
    lines.append("```")
    return "\n".join(lines)


def build_table(headers: list[str], rows: list[list[Any]]) -> str:
    if not rows:
        return "_None._"
    header = "| " + " | ".join(headers) + " |"
    separator = "| " + " | ".join("---" for _ in headers) + " |"
    body = []
    for row in rows:
        body.append("| " + " | ".join(compact_text(cell, 120) for cell in row) + " |")
    return "\n".join([header, separator, *body])


def build_report(events: list[JsonObject], source: Path, max_events: int = 60) -> str:
    collab_roles = collab_thread_roles(events)
    event_counts = count_by([event_type(event) for event in events])
    item_counts = count_by([item_type(event) for event in events if item_type(event)])
    usage = token_usage(events)
    actors = actor_summary(events, collab_roles)
    thread_ids = sorted(
        {
            str(event.get("thread_id"))
            for event in events
            if event.get("thread_id") not in (None, "")
        }
    )

    lines = [
        "# Codex Run Trace",
        "",
        f"- Source: `{source}`",
        f"- Generated: `{_dt.datetime.now().isoformat(timespec='seconds')}`",
        f"- Events: `{len(events)}`",
        f"- Threads: `{', '.join(thread_ids) if thread_ids else 'not present in stream'}`",
        "",
        "## Token Usage",
        "",
    ]
    if usage:
        lines.append(build_table(["metric", "total"], [[key, value] for key, value in usage.items()]))
    else:
        lines.append("_No `usage` objects found._")

    lines.extend(
        [
            "",
            "## Event Counts",
            "",
            build_table(["event type", "count"], [[key, value] for key, value in event_counts.items()]),
            "",
            "## Item Counts",
            "",
            build_table(["item type", "count"], [[key, value] for key, value in item_counts.items()]),
            "",
            "## Execution Timeline",
            "",
        ]
    )
    actor_rows = [
        [
            actor,
            counts.get("events", 0),
            counts.get("started", 0),
            counts.get("completed", 0),
            counts.get("failed", 0),
            counts.get("event", 0),
        ]
        for actor, counts in actors.items()
    ]
    lines.append(build_table(["actor", "events", "started", "completed", "failed", "other"], actor_rows))

    timeline_rows = []
    for index, event in enumerate(events[:max_events], start=1):
        timeline_rows.append(
            [
                index,
                event.get("_line_number", ""),
                actor_for_event(event, collab_roles),
                event_type(event),
                event_status(event),
                label_for_event(event, collab_roles),
            ]
        )

    lines.extend(
        [
            "",
            "## Timeline",
            "",
            build_table(["#", "line", "actor", "event", "status", "detail"], timeline_rows),
            "",
            "## Mermaid Flow",
            "",
            build_flowchart(events, max_events=max_events, collab_roles=collab_roles),
            "",
            "## Notes",
            "",
            "- This report is a visualization aid, not an audit log. Keep the original JSONL as the source of truth.",
            "- Unknown future Codex event shapes are kept in counts/timeline when they are valid JSON objects.",
        ]
    )
    return "\n".join(lines) + "\n"


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jsonl", type=Path, help="Path to a codex exec --json JSONL file.")
    parser.add_argument("-o", "--output", type=Path, help="Markdown report path. Defaults to stdout.")
    parser.add_argument("--max-events", type=int, default=60, help="Maximum timeline/graph events to include.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    if args.max_events < 1:
        print("--max-events must be >= 1", file=sys.stderr)
        return 2
    events = load_events(args.jsonl)
    report = build_report(events, args.jsonl, max_events=args.max_events)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report, encoding="utf-8")
    else:
        print(report, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
