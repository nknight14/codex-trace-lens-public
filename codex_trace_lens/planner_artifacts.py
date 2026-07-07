"""Planner artifact helpers shared by analysis and server ingestion."""

from __future__ import annotations

from typing import Any

from codex_trace_lens.contracts import PLANNER_ARTIFACT_SCHEMA
from codex_trace_lens.text_utils import first_string, iso_to_epoch_ms

JsonObject = dict[str, Any]


def planner_artifact_from_envelope(envelope: object) -> JsonObject | None:
    """Return a planner artifact from an envelope, if one is declared."""
    if not isinstance(envelope, dict):
        return None
    candidates: list[object] = [envelope, envelope.get("payload")]
    payload = envelope.get("payload")
    if isinstance(payload, dict):
        candidates.extend([payload.get("artifact"), payload.get("planner_artifact")])
    for candidate in candidates:
        if isinstance(candidate, dict) and candidate.get("schema_version") == PLANNER_ARTIFACT_SCHEMA:
            return candidate
    return None


def planner_artifact_turn_id(artifact: JsonObject) -> str:
    source = artifact.get("source") if isinstance(artifact.get("source"), dict) else {}
    return first_string(source.get("turn_id"), artifact.get("turn_id"))


def planner_artifact_summary(artifact: JsonObject) -> JsonObject:
    source = artifact.get("source") if isinstance(artifact.get("source"), dict) else {}
    declared = artifact.get("declared") if isinstance(artifact.get("declared"), dict) else {}
    packages = declared.get("work_packages") if isinstance(declared.get("work_packages"), list) else []
    waves = declared.get("waves") if isinstance(declared.get("waves"), list) else []
    write_leases = declared.get("write_leases") if isinstance(declared.get("write_leases"), list) else []
    parallel = declared.get("parallel_write") if isinstance(declared.get("parallel_write"), dict) else {}
    return {
        "schemaVersion": PLANNER_ARTIFACT_SCHEMA,
        "sourceLayer": "declared",
        "origin": first_string(source.get("origin")),
        "threadId": first_string(source.get("thread_id")),
        "turnId": first_string(source.get("turn_id")),
        "matrixVersion": first_string(artifact.get("matrix_version")),
        "summary": first_string(declared.get("summary")),
        "plannerRole": first_string(declared.get("planner_role")),
        "workPackageCount": len([item for item in packages if isinstance(item, dict)]),
        "writeLeaseCount": len([item for item in write_leases if isinstance(item, dict)]),
        "parallelWritePackageCount": safe_optional_int(parallel.get("parallel_write_package_count")),
        "writeConflictCount": safe_optional_int(parallel.get("write_conflict_count")),
        "mainUnplannedEditCount": safe_optional_int(parallel.get("main_unplanned_edit_count")),
        "reviewAfterParallelWriteCount": safe_optional_int(parallel.get("review_after_parallel_write_count")),
        "waveCount": len([item for item in waves if isinstance(item, dict)]),
    }


def safe_optional_int(value: object) -> int | None:
    if value is None:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def planner_artifact_record(envelope: JsonObject, line_number: int, timestamp: str) -> JsonObject | None:
    artifact = planner_artifact_from_envelope(envelope)
    if not artifact:
        return None
    return {
        "lineNumber": line_number,
        "timestamp": timestamp,
        "timestampMs": iso_to_epoch_ms(timestamp),
        "turnId": planner_artifact_turn_id(artifact),
        "artifact": artifact,
        "summary": planner_artifact_summary(artifact),
    }


def attach_planner_artifacts_to_turns(turns: list[JsonObject], records: list[JsonObject]) -> None:
    """Attach compact declared planner evidence summaries to matching turns."""
    for record in records:
        turn = matching_turn_for_planner_record(turns, record)
        if not turn:
            continue
        declared = turn.setdefault("declaredEvidence", {"sourceLayer": "declared", "plannerArtifacts": []})
        if not isinstance(declared, dict):
            declared = {"sourceLayer": "declared", "plannerArtifacts": []}
            turn["declaredEvidence"] = declared
        artifacts = declared.setdefault("plannerArtifacts", [])
        if not isinstance(artifacts, list):
            artifacts = []
            declared["plannerArtifacts"] = artifacts
        summary = record.get("summary") if isinstance(record.get("summary"), dict) else {}
        artifacts.append(summary)
        turn["plannerArtifactCount"] = len(artifacts)
        turn["declaredEvidenceCount"] = len(artifacts)


def matching_turn_for_planner_record(turns: list[JsonObject], record: JsonObject) -> JsonObject | None:
    turn_id = first_string(record.get("turnId"))
    if turn_id:
        for turn in turns:
            if first_string(turn.get("turnId")) == turn_id:
                return turn
    line_number = int(record.get("lineNumber") or 0)
    if line_number:
        for turn in turns:
            start_line = int(turn.get("startLine") or 0)
            end_line = int(turn.get("endLine") or 0)
            if start_line and end_line and start_line <= line_number <= end_line:
                return turn
    timestamp_ms = int(record.get("timestampMs") or 0)
    if timestamp_ms:
        for turn in turns:
            start_ms = int(turn.get("startMs") or 0)
            end_ms = int(turn.get("endMs") or start_ms)
            if end_ms > start_ms and start_ms <= timestamp_ms < end_ms:
                return turn
            if timestamp_ms == start_ms:
                return turn
    return None
