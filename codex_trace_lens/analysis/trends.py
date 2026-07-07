"""Summarize trends across Codex performance comparison snapshots."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import codex_trace_lens.contract_validation as contracts
from codex_trace_lens.contracts import TRENDS_SCHEMA
from codex_trace_lens.source_paths import expand_globbed_paths


JsonObject = dict[str, Any]
SCHEMA_VERSION = TRENDS_SCHEMA


def expand_sources(paths: list[Path]) -> list[Path]:
    return expand_globbed_paths(paths)


def build_trends(paths: list[Path]) -> JsonObject:
    snapshots = [snapshot_row(path) for path in expand_sources(paths)]
    snapshots.sort(key=lambda row: (row["generated_at"] or "", row["source"]))
    previous: JsonObject | None = None
    for row in snapshots:
        row["delta"] = snapshot_delta(previous, row)
        previous = row
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "snapshot_count": len(snapshots),
        "snapshots": snapshots,
        "summary": trend_summary(snapshots),
    }


def snapshot_row(path: Path) -> JsonObject:
    payload = contracts.load_payload(path)
    contracts.validate_payload(payload)
    if payload.get("schema_version") != contracts.COMPARISON_SCHEMA:
        raise contracts.ContractError(f"{path}: expected {contracts.COMPARISON_SCHEMA}")
    totals = payload.get("totals") if isinstance(payload.get("totals"), dict) else {}
    leaders = payload.get("leaders") if isinstance(payload.get("leaders"), dict) else {}
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    counts = comparison_flag_counts(payload)
    spawn_overhead = estimate_spawn_overhead(rows)
    return {
        "id": path.stem,
        "source": str(path),
        "comparison_generated_at": payload.get("generated_at"),
        "generated_at": payload.get("generated_at") or "",
        "run_count": int(payload.get("run_count") or 0),
        "duration_ms": int(totals.get("duration_ms") or 0),
        "total_tokens": int(totals.get("total_tokens") or 0),
        "input_tokens": int(totals.get("input_tokens") or 0),
        "output_tokens": int(totals.get("output_tokens") or 0),
        "cached_input_tokens": int(totals.get("cached_input_tokens") or 0),
        "subagent_count": int(totals.get("subagent_count") or 0),
        "command_count": int(totals.get("command_count") or 0),
        "completed_command_count": int(totals.get("completed_command_count") or 0),
        "tokens_per_command": totals.get("tokens_per_command"),
        "estimated_spawn_overhead_tokens": spawn_overhead["tokens"],
        "spawn_overhead_sample_count": spawn_overhead["sample_count"],
        "reported_usage_runs": int(totals.get("reported_usage_runs") or 0),
        "pending_usage_runs": int(totals.get("pending_usage_runs") or 0),
        "missing_usage_runs": int(totals.get("missing_usage_runs") or 0),
        "flagged_runs": int(totals.get("flagged_runs") or 0),
        "flag_counts": counts,
        "longest_duration_id": leader_id(leaders, "longest_duration"),
        "most_tokens_id": leader_id(leaders, "most_tokens"),
        "most_subagents_id": leader_id(leaders, "most_subagents"),
        "most_commands_id": leader_id(leaders, "most_commands"),
    }


def snapshot_delta(previous: JsonObject | None, current: JsonObject) -> JsonObject:
    if previous is None:
        return {
            "run_count": 0,
            "duration_ms": 0,
            "total_tokens": 0,
            "subagent_count": 0,
            "command_count": 0,
            "completed_command_count": 0,
            "flagged_runs": 0,
            "flag_counts": {},
        }
    return {
        "run_count": current["run_count"] - previous["run_count"],
        "duration_ms": current["duration_ms"] - previous["duration_ms"],
        "total_tokens": current["total_tokens"] - previous["total_tokens"],
        "subagent_count": current["subagent_count"] - previous["subagent_count"],
        "command_count": current["command_count"] - previous["command_count"],
        "completed_command_count": current["completed_command_count"] - previous["completed_command_count"],
        "flagged_runs": current["flagged_runs"] - previous["flagged_runs"],
        "flag_counts": flag_count_delta(previous.get("flag_counts") or {}, current.get("flag_counts") or {}),
    }


def trend_summary(snapshots: list[JsonObject]) -> JsonObject:
    if not snapshots:
        return {
            "first_snapshot": None,
            "latest_snapshot": None,
            "run_count_delta": 0,
            "duration_ms_delta": 0,
            "total_tokens_delta": 0,
            "subagent_count_delta": 0,
            "command_count_delta": 0,
            "completed_command_count_delta": 0,
            "flagged_runs_delta": 0,
            "flag_counts_delta": {},
            "estimated_spawn_overhead_tokens": None,
            "spawn_overhead_sample_count": 0,
        }
    first = snapshots[0]
    latest = snapshots[-1]
    return {
        "first_snapshot": first["id"],
        "latest_snapshot": latest["id"],
        "run_count_delta": latest["run_count"] - first["run_count"],
        "duration_ms_delta": latest["duration_ms"] - first["duration_ms"],
        "total_tokens_delta": latest["total_tokens"] - first["total_tokens"],
        "subagent_count_delta": latest["subagent_count"] - first["subagent_count"],
        "command_count_delta": latest["command_count"] - first["command_count"],
        "completed_command_count_delta": latest["completed_command_count"] - first["completed_command_count"],
        "flagged_runs_delta": latest["flagged_runs"] - first["flagged_runs"],
        "flag_counts_delta": flag_count_delta(first.get("flag_counts") or {}, latest.get("flag_counts") or {}),
        "estimated_spawn_overhead_tokens": latest.get("estimated_spawn_overhead_tokens"),
        "spawn_overhead_sample_count": latest.get("spawn_overhead_sample_count") or 0,
    }


def estimate_spawn_overhead(rows: list[Any]) -> JsonObject:
    points: list[tuple[float, float]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        subagents = row.get("subagent_count")
        tokens = row.get("total_tokens")
        if isinstance(subagents, bool) or isinstance(tokens, bool):
            continue
        if not isinstance(subagents, (int, float)) or not isinstance(tokens, (int, float)):
            continue
        points.append((float(subagents), float(tokens)))
    distinct_subagent_counts = {point[0] for point in points}
    if len(points) < 2 or len(distinct_subagent_counts) < 2:
        return {"tokens": None, "sample_count": len(points)}
    mean_x = sum(point[0] for point in points) / len(points)
    mean_y = sum(point[1] for point in points) / len(points)
    variance_x = sum((point[0] - mean_x) ** 2 for point in points)
    if variance_x <= 0:
        return {"tokens": None, "sample_count": len(points)}
    slope = sum((point[0] - mean_x) * (point[1] - mean_y) for point in points) / variance_x
    if slope <= 0:
        return {"tokens": None, "sample_count": len(points)}
    return {"tokens": int(round(slope)), "sample_count": len(points)}


def comparison_flag_counts(payload: JsonObject) -> JsonObject:
    totals = payload.get("totals") if isinstance(payload.get("totals"), dict) else {}
    if isinstance(totals.get("flag_counts"), dict):
        return normalize_counts(totals["flag_counts"])
    counts: dict[str, int] = {}
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    for row in rows:
        if not isinstance(row, dict):
            continue
        for flag in row.get("flags") or []:
            if not isinstance(flag, dict):
                continue
            code = str(flag.get("code") or "")
            if not code:
                continue
            counts[code] = counts.get(code, 0) + 1
    return normalize_counts(counts)


def normalize_counts(value: JsonObject) -> JsonObject:
    counts = {
        str(code): int(count)
        for code, count in value.items()
        if str(code) and isinstance(count, int) and not isinstance(count, bool) and count > 0
    }
    return {code: count for code, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))}


def flag_count_delta(previous: JsonObject, current: JsonObject) -> JsonObject:
    keys = sorted(set(previous) | set(current))
    delta = {key: int(current.get(key) or 0) - int(previous.get(key) or 0) for key in keys}
    return {key: value for key, value in sorted(delta.items(), key=lambda item: (-abs(item[1]), item[0])) if value}


def leader_id(leaders: JsonObject, key: str) -> str:
    value = leaders.get(key)
    return str(value.get("id") or "") if isinstance(value, dict) else ""


def render_table(payload: JsonObject) -> str:
    rows = payload["snapshots"]
    if not rows:
        return "No snapshots."
    header = "snapshot\tgenerated_at\truns\tduration_ms\ttokens\ttokens_per_command\tspawn_overhead_tokens\tflagged\ttop_flag\tsubagents\tcommands\ttoken_delta\tduration_delta_ms\tflagged_delta"
    lines = [header]
    for row in rows:
        delta = row["delta"]
        lines.append(
            "\t".join(
                [
                    str(row["id"]),
                    str(row["comparison_generated_at"] or ""),
                    str(row["run_count"]),
                    str(row["duration_ms"]),
                    str(row["total_tokens"]),
                    str(int(row["tokens_per_command"])) if row.get("tokens_per_command") is not None else "",
                    str(row["estimated_spawn_overhead_tokens"] or ""),
                    str(row["flagged_runs"]),
                    top_flag_text(row.get("flag_counts") or {}),
                    str(row["subagent_count"]),
                    str(row["command_count"]),
                    str(delta["total_tokens"]),
                    str(delta["duration_ms"]),
                    str(delta["flagged_runs"]),
                ]
            )
        )
    return "\n".join(lines)


def top_flag_text(counts: JsonObject) -> str:
    if not counts:
        return ""
    code, count = next(iter(normalize_counts(counts).items()))
    return f"{code}:{count}"


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs="+", help="Comparison JSON snapshots or glob patterns.")
    parser.add_argument("-o", "--output", type=Path, help="Write trend output to this path. Defaults to stdout.")
    parser.add_argument("--format", choices=["json", "table"], default="json", help="Output format.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    try:
        payload = build_trends(args.paths)
    except contracts.ContractError as error:
        print(f"error {error}", file=sys.stderr)
        return 1
    content = render_table(payload) if args.format == "table" else json.dumps(payload, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content + "\n", encoding="utf-8")
    else:
        print(content)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
