from __future__ import annotations

import time
from pathlib import Path

from .cli_paths import runs_dir
from .server.paths import default_sessions_dir


def export_metrics_inputs(
    home: Path,
    *,
    explicit_paths: list[Path],
    include_codex_sessions: bool = False,
    since_days: float | None = None,
    session_limit: int = 1000,
) -> list[Path]:
    inputs = [path.expanduser().resolve() for path in explicit_paths]
    cutoff = time.time() - max(0.0, since_days) * 24 * 60 * 60 if since_days is not None else None
    if not inputs:
        runs = runs_dir(home)
        inputs.extend(recent_files(runs, "codex-run-*.jsonl", cutoff=cutoff))
    if include_codex_sessions:
        inputs.extend(recent_files(default_sessions_dir(), "*.jsonl", cutoff=cutoff, limit=max(0, session_limit)))
    return dedupe_paths(inputs)


def recent_files(path: Path, pattern: str, *, cutoff: float | None = None, limit: int | None = None) -> list[Path]:
    if not path.is_dir():
        return []
    matches: list[Path] = []
    try:
        for candidate in path.rglob(pattern):
            if not candidate.is_file():
                continue
            try:
                stat = candidate.stat()
            except OSError:
                continue
            if cutoff is not None and stat.st_mtime < cutoff:
                continue
            matches.append(candidate.resolve())
    except OSError:
        return []
    matches.sort(key=lambda item: item.stat().st_mtime_ns if item.exists() else 0, reverse=True)
    if limit is not None:
        matches = matches[:limit]
    return sorted(matches, key=lambda item: str(item))


def dedupe_paths(paths: list[Path]) -> list[Path]:
    seen: set[str] = set()
    result: list[Path] = []
    for path in paths:
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        result.append(path)
    return result
