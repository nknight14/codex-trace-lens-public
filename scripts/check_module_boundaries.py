"""Check lightweight internal module boundary rules."""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = ROOT / "codex_trace_lens"
LEGACY_SCRIPT_MODULES = {
    "analyze_codex_trace_performance",
    "build_delegation_scorecard",
    "build_metrics_bundle",
    "codex_trace_thresholds",
    "compare_codex_trace_performance",
    "render_codex_trace_ui",
    "serve_codex_trace_ui",
    "summarize_codex_trace_trends",
    "validate_codex_trace_contracts",
    "visualize_codex_jsonl",
}


def python_files(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*.py") if "__pycache__" not in path.parts)


def imported_modules(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.append(node.module)
    return modules


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def viewer_asset_names() -> list[str]:
    text = (PACKAGE_ROOT / "viewer_render.py").read_text(encoding="utf-8")
    return sorted(set(re.findall(r'VIEWER_DIR\s*/\s*"([^"]+)"', text)))


def check_viewer_package_data(violations: list[str]) -> None:
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    for name in viewer_asset_names():
        package_entry = f"tools/codex-trace-viewer/{name}"
        if package_entry not in pyproject:
            violations.append(f"pyproject.toml: missing packaged viewer asset {package_entry}")


def main() -> int:
    violations: list[str] = []
    for path in python_files(PACKAGE_ROOT):
        rel = relative(path)
        modules = imported_modules(path)
        if any(module == "scripts" or module.startswith("scripts.") for module in modules):
            violations.append(f"{rel}: package modules must not import scripts.*")
        legacy = sorted(module for module in modules if module.split(".", 1)[0] in LEGACY_SCRIPT_MODULES)
        if legacy:
            violations.append(f"{rel}: package modules must not import legacy script modules ({', '.join(legacy)})")
        if rel.startswith("codex_trace_lens/server/") and any(
            module == "codex_trace_lens.cli" or module.startswith("codex_trace_lens.cli.")
            for module in modules
        ):
            violations.append(f"{rel}: server modules must not import cli modules")
        if "/analysis/" in rel and any(
            module.startswith("codex_trace_lens.server")
            or module == "codex_trace_lens.cli"
            or module.startswith("codex_trace_lens.cli.")
            for module in modules
        ):
            violations.append(f"{rel}: analysis modules must not import server or cli modules")
    check_viewer_package_data(violations)

    if violations:
        print("module boundary check failed:", file=sys.stderr)
        for violation in violations:
            print(f"- {violation}", file=sys.stderr)
        return 1
    print("module boundary check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
