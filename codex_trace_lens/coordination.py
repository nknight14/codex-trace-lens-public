"""Canonical coordination-mode inference helpers."""

from __future__ import annotations


def infer_rollout_turn_coordination_mode(turn: dict) -> str:
    roles = {normalize_coordination_role(role) for role in (turn.get("subagentRoles") or [])}
    roles.discard("")
    has_explorer = "explorer" in roles
    has_executor = "mech-executor" in roles or int(turn.get("fileCount") or 0) > 0
    has_reviewer = "reviewer" in roles
    if has_explorer and has_executor and has_reviewer:
        return "multi-round"
    if has_executor and has_reviewer:
        return "execute-review"
    if has_reviewer and not has_executor:
        return "critic-only"
    if has_explorer and not has_executor and not has_reviewer:
        return "scout-only"
    if has_executor:
        return "execute-only"
    if roles or int(turn.get("subagentCount") or 0) > 0:
        return "scout-only"
    return "main-only"


def normalize_coordination_role(value: object) -> str:
    text = str(value or "").strip().lower().replace("_", "-").replace(" ", "-")
    if "explorer" in text or "explore" in text:
        return "explorer"
    if "reviewer" in text or "review" in text:
        return "reviewer"
    if "mech-executor" in text or "executor" in text or "mech" in text:
        return "mech-executor"
    if "subagent" in text or "agent" in text:
        return "subagent"
    return text
