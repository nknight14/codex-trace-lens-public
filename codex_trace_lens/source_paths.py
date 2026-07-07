"""Shared source path expansion helpers."""

from __future__ import annotations

import glob
from collections.abc import Callable
from pathlib import Path


def expand_globbed_paths(paths: list[Path], sort_matches: Callable[[list[Path]], list[Path]] | None = None) -> list[Path]:
    expanded: list[Path] = []
    for path in paths:
        matches = [Path(match) for match in glob.glob(str(path))]
        if matches:
            expanded.extend(sort_matches(matches) if sort_matches else sorted(matches, key=lambda item: str(item)))
        else:
            expanded.append(path)
    return expanded
