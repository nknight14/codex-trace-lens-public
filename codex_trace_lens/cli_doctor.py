from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import __version__
from . import providers
from .cli_paths import (
    fetch_health,
    is_compatible_trace_server,
    is_port_available,
    is_trace_lens_server,
    project_root,
    read_state,
    runs_dir,
)
from .server.paths import default_sessions_dir


def doctor_payload(home: Path, port: int, *, show_paths: bool = False) -> dict:
    repo = project_root()
    runs = runs_dir(home)
    sessions = codex_sessions_summary(show_paths=show_paths)
    trace_runs = trace_lens_runs_summary(runs, show_paths=show_paths)
    rollout_canary = rollout_format_canary(show_paths=show_paths)
    checks = {
        "serveScript": (repo / "scripts" / "serve_codex_trace_ui.py").is_file(),
        "captureScript": (repo / "scripts" / "invoke_codex_traced.py").is_file(),
        "roleRules": (repo / "config" / "role-inference-rules.json").is_file(),
        "viewerIndex": (repo / "tools" / "codex-trace-viewer" / "index.html").is_file(),
        "viewerApp": (repo / "tools" / "codex-trace-viewer" / "app.js").is_file(),
        "viewerStyles": (repo / "tools" / "codex-trace-viewer" / "styles.css").is_file(),
        "timelineModel": (repo / "tools" / "codex-trace-viewer" / "timeline-model.js").is_file(),
        "viewerState": (repo / "tools" / "codex-trace-viewer" / "viewer-state.js").is_file(),
        "viewerSelectors": (repo / "tools" / "codex-trace-viewer" / "viewer-selectors.js").is_file(),
        "viewerRender": (repo / "tools" / "codex-trace-viewer" / "viewer-render.js").is_file(),
        "viewerModel": (repo / "tools" / "codex-trace-viewer" / "viewer-model.js").is_file(),
        "viewerTimeline": (repo / "tools" / "codex-trace-viewer" / "viewer-timeline.js").is_file(),
        "viewerLive": (repo / "tools" / "codex-trace-viewer" / "viewer-live.js").is_file(),
    }
    writability = {
        "home": directory_writable(home),
        "runsDir": directory_writable(runs),
    }
    dependencies = {
        "codexCli": executable_summary("codex", show_paths=show_paths),
        "node": executable_summary("node", show_paths=show_paths),
    }
    state = read_state(home)
    state_url = str(state.get("url") or "")
    preferred_url = f"http://127.0.0.1:{port}/"
    state_health = fetch_health(state_url) if state_url else None
    preferred_health = state_health if state_url == preferred_url else fetch_health(preferred_url)
    state_healthy = is_trace_lens_server(state_health)
    state_compatible = is_compatible_trace_server(state_health, runs)
    preferred_healthy = is_trace_lens_server(preferred_health)
    preferred_compatible = is_compatible_trace_server(preferred_health, runs)
    preferred_available = is_port_available(port)
    warnings = doctor_warnings(
        checks=checks,
        writability=writability,
        dependencies=dependencies,
        state_url=state_url,
        state_healthy=state_healthy,
        state_compatible=state_compatible,
        preferred_available=preferred_available,
        preferred_healthy=preferred_healthy,
        preferred_compatible=preferred_compatible,
        sessions=sessions,
        trace_runs=trace_runs,
        rollout_canary=rollout_canary,
    )
    ok = all(checks.values()) and all(writability.values())
    return {
        "ok": ok,
        "version": __version__,
        "resourceRoot": public_path(repo, show_paths=show_paths),
        "resourceRootKind": resource_root_kind(repo),
        "repo": public_path(repo, show_paths=show_paths),
        "home": public_path(home, show_paths=show_paths),
        "runsDir": public_path(runs, show_paths=show_paths),
        "traceLensRuns": trace_runs,
        "pathsRedacted": not show_paths,
        "checks": checks,
        "writability": writability,
        "dependencies": dependencies,
        "server": {
            "stateUrl": state_url,
            "stateExists": bool(state_url),
            "stateHealthy": state_healthy,
            "stateCompatible": state_compatible,
            "healthy": state_healthy or preferred_healthy,
            "healthUrl": (state_health or preferred_health or {}).get("url", state_url or preferred_url),
            "preferredPort": port,
            "preferredPortAvailable": preferred_available,
            "preferredPortTraceLens": preferred_healthy,
            "preferredPortCompatible": preferred_compatible,
        },
        "providers": providers.provider_summary(home),
        "codexSessions": sessions,
        "rolloutFormatCanary": rollout_canary,
        "warnings": warnings,
        "hint": doctor_hint(ok, checks, writability),
    }


def public_path(path: Path, *, show_paths: bool = False) -> str:
    resolved = path.expanduser().resolve()
    if show_paths:
        return str(resolved)
    return f"[local path]/{resolved.name}"


def resource_root_kind(root: Path) -> str:
    if (root / "pyproject.toml").is_file() and (root / "codex_trace_lens").is_dir():
        return "source-checkout"
    if root.name == "codex_trace_lens_data":
        return "packaged-data"
    return "unknown"


def directory_writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".ctlens-doctor-write-test"
        probe.write_text("ok\n", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def executable_summary(name: str, *, show_paths: bool = False) -> dict[str, object]:
    path = shutil.which(name)
    return {"found": bool(path), "name": name, "path": public_path(Path(path), show_paths=show_paths) if path else ""}


def codex_sessions_summary(*, show_paths: bool = False, scan_limit: int = 1000) -> dict[str, object]:
    path = default_sessions_dir()
    exists = path.is_dir()
    count, limit_reached = count_jsonl_files(path, "*.jsonl", limit=scan_limit) if exists else (0, False)
    latest = newest_jsonl_file(path) if exists else None
    return {
        "path": public_path(path, show_paths=show_paths),
        "exists": exists,
        "jsonlCount": count,
        "jsonlLimit": scan_limit,
        "jsonlLimitReached": limit_reached,
        "hasSessions": count > 0,
        "latestJsonl": public_path(latest, show_paths=show_paths) if latest else "",
    }


def count_session_files(path: Path, limit: int = 1000) -> tuple[int, bool]:
    return count_jsonl_files(path, "*.jsonl", limit=limit)


def trace_lens_runs_summary(path: Path, *, show_paths: bool = False, scan_limit: int = 1000) -> dict[str, object]:
    exists = path.is_dir()
    count, limit_reached = count_jsonl_files(path, "codex-run-*.jsonl", limit=scan_limit) if exists else (0, False)
    latest = newest_jsonl_file(path, pattern="codex-run-*.jsonl") if exists else None
    return {
        "path": public_path(path, show_paths=show_paths),
        "exists": exists,
        "jsonlCount": count,
        "jsonlLimit": scan_limit,
        "jsonlLimitReached": limit_reached,
        "hasRuns": count > 0,
        "latestJsonl": public_path(latest, show_paths=show_paths) if latest else "",
    }


def count_jsonl_files(path: Path, pattern: str, limit: int = 1000) -> tuple[int, bool]:
    count = 0
    try:
        for candidate in path.rglob(pattern):
            if candidate.is_file():
                count += 1
                if count >= limit:
                    return count, True
    except OSError:
        return count, False
    return count, False


def newest_jsonl_file(path: Path, pattern: str = "*.jsonl") -> Path | None:
    newest: Path | None = None
    newest_mtime = -1
    try:
        for candidate in path.rglob(pattern):
            if not candidate.is_file():
                continue
            mtime = candidate.stat().st_mtime_ns
            if mtime > newest_mtime:
                newest = candidate
                newest_mtime = mtime
    except OSError:
        return newest
    return newest


def rollout_format_canary(*, show_paths: bool = False, line_limit: int = 500) -> dict[str, object]:
    sessions = default_sessions_dir()
    latest = newest_jsonl_file(sessions) if sessions.is_dir() else None
    if not latest:
        return {
            "status": "unavailable",
            "checked": False,
            "path": "",
            "lineLimit": line_limit,
            "jsonDecodeErrorCount": 0,
            "sessionMetaFound": False,
            "turnContextFound": False,
            "responseItemFound": False,
            "eventMsgFound": False,
            "message": "no Codex Desktop session JSONL was available to probe",
        }
    hits = {"session_meta": False, "turn_context": False, "response_item": False, "event_msg": False}
    line_count = 0
    decode_errors = 0
    try:
        with latest.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                line_count += 1
                if line_count > line_limit:
                    break
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    decode_errors += 1
                    continue
                event_type = str(event.get("type") or "")
                if event_type in hits:
                    hits[event_type] = True
    except OSError as exc:
        return {
            "status": "warning",
            "checked": True,
            "path": public_path(latest, show_paths=show_paths),
            "lineLimit": line_limit,
            "lineCount": line_count,
            "jsonDecodeErrorCount": decode_errors,
            "sessionMetaFound": False,
            "turnContextFound": False,
            "responseItemFound": False,
            "eventMsgFound": False,
            "message": f"could not read latest Codex Desktop session: {exc.__class__.__name__}",
        }
    ok = hits["session_meta"] and (hits["turn_context"] or hits["response_item"] or hits["event_msg"]) and decode_errors == 0
    return {
        "status": "ok" if ok else "warning",
        "checked": True,
        "path": public_path(latest, show_paths=show_paths),
        "lineLimit": line_limit,
        "lineCount": min(line_count, line_limit),
        "jsonDecodeErrorCount": decode_errors,
        "sessionMetaFound": hits["session_meta"],
        "turnContextFound": hits["turn_context"],
        "responseItemFound": hits["response_item"],
        "eventMsgFound": hits["event_msg"],
        "message": "latest Codex Desktop session shape looks readable" if ok else "latest Codex Desktop session did not match the expected rollout JSONL shape",
    }


def doctor_warnings(
    *,
    checks: dict[str, bool],
    writability: dict[str, bool],
    dependencies: dict[str, dict[str, object]],
    state_url: str,
    state_healthy: bool,
    state_compatible: bool,
    preferred_available: bool,
    preferred_healthy: bool,
    preferred_compatible: bool,
    sessions: dict[str, object],
    trace_runs: dict[str, object],
    rollout_canary: dict[str, object],
) -> list[str]:
    warnings: list[str] = []
    if not all(checks.values()):
        missing = ", ".join(sorted(key for key, value in checks.items() if not value))
        warnings.append(f"missing runtime resources: {missing}")
    if not all(writability.values()):
        blocked = ", ".join(sorted(key for key, value in writability.items() if not value))
        warnings.append(f"runtime store is not writable: {blocked}")
    if not dependencies["codexCli"]["found"]:
        warnings.append("codex CLI not found on PATH; ctlens run will not be able to launch Codex tasks")
    if not dependencies["node"]["found"]:
        warnings.append("node not found on PATH; source-checkout JavaScript checks will be unavailable")
    if not sessions.get("exists"):
        warnings.append("Codex Desktop sessions directory was not found; open Codex Desktop or use ctlens run to capture wrapper traces")
    elif not sessions.get("hasSessions"):
        warnings.append("Codex Desktop sessions directory is empty; run a Codex task or use ctlens run to generate trace data")
    if not trace_runs.get("hasRuns") and sessions.get("hasSessions"):
        warnings.append("Trace Lens wrapper runs directory has no captured runs; external weekly reports should include Codex Desktop sessions or use ctlens run")
    if rollout_canary.get("checked") and rollout_canary.get("status") != "ok":
        warnings.append(str(rollout_canary.get("message") or "latest Codex Desktop session format probe raised a warning"))
    if state_url and not state_healthy:
        warnings.append("saved server state is stale or unreachable")
    elif state_url and not state_compatible:
        warnings.append("saved server state points at a Trace Lens server with a different store or project filter")
    if not preferred_available and not preferred_compatible:
        if preferred_healthy:
            warnings.append("preferred port is occupied by a Trace Lens server with a different store or project filter")
        else:
            warnings.append("preferred port is occupied; ctlens open will try another localhost port")
    return warnings


def doctor_hint(ok: bool, checks: dict[str, bool], writability: dict[str, bool]) -> str:
    if ok:
        return ""
    if not all(checks.values()):
        return "Reinstall codex-trace-lens or set CODEX_TRACE_LENS_REPO to a source checkout that contains config/, scripts/, and tools/."
    if not all(writability.values()):
        return "Choose a writable Trace Lens home with --home, CODEX_TRACE_LENS_HOME, or CODEX_TRACE_LENS_RUNS_DIR."
    return "Run ctlens doctor --show-paths for local troubleshooting details."
