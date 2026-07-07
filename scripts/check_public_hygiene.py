"""Fail if tracked files contain local runtime state or obvious private material."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

FORBIDDEN_PATH_PATTERNS = [
    re.compile(r"(^|/)logs/"),
    re.compile(r"(^|/)codex-runs/"),
    re.compile(r"(^|/)\.codex/"),
    re.compile(r"(^|/)\.serena/"),
    re.compile(r"(^|/)node_modules/"),
    re.compile(r"(^|/)\.pytest_cache/"),
    re.compile(r"(^|/)__pycache__/"),
    re.compile(r"\.pyc$"),
    re.compile(r"\.(sqlite|sqlite3|db)$"),
    re.compile(r"(^|/)providers\.local\.json$"),
    re.compile(r"\.(tmp|log)$"),
    re.compile(r"(^|/)\.env($|[.\-_])"),
    re.compile(r"\.(pem|key)$", re.IGNORECASE),
]

TEXT_SUFFIXES = {
    ".css",
    ".html",
    ".js",
    ".json",
    ".md",
    ".py",
    ".toml",
    ".txt",
    ".yaml",
    ".yml",
}
TEXT_FILENAMES = {"Dockerfile", "Containerfile", "Makefile", ".env", ".env.local", ".env.example"}

PRIVATE_TEXT_PATTERNS = [
    re.compile(r"deepseek_token\.txt", re.IGNORECASE),
    re.compile(r"gpt_token\.txt", re.IGNORECASE),
    re.compile(r"OPENAI_API_KEY\s*=\s*sk-[A-Za-z0-9_-]+"),
    re.compile(r"DEEPSEEK_API_KEY\s*=\s*[A-Za-z0-9_-]{16,}"),
    re.compile(r"C:" r"\\Users\\[^\\]+\\Desktop", re.IGNORECASE),
]


def tracked_files() -> list[str]:
    completed = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=ROOT,
        check=True,
        stdout=subprocess.PIPE,
    )
    raw = completed.stdout.decode("utf-8", errors="replace")
    return [entry for entry in raw.split("\0") if entry]


def path_violations(files: list[str]) -> list[str]:
    violations: list[str] = []
    for name in files:
        normalized = name.replace("\\", "/")
        if any(pattern.search(normalized) for pattern in FORBIDDEN_PATH_PATTERNS):
            violations.append(name)
    return violations


def text_violations(files: list[str]) -> list[str]:
    violations: list[str] = []
    for name in files:
        path = ROOT / name
        if not should_scan_text(path):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for pattern in PRIVATE_TEXT_PATTERNS:
            if pattern.search(text):
                violations.append(f"{name}: {pattern.pattern}")
                break
    return violations


def should_scan_text(path: Path) -> bool:
    name = path.name
    if path.suffix.lower() in TEXT_SUFFIXES:
        return True
    if name in TEXT_FILENAMES:
        return True
    if name.startswith(".env"):
        return True
    if not path.suffix:
        return True
    return False


def main() -> int:
    files = tracked_files()
    failures = []
    failures.extend(f"tracked runtime/private path: {name}" for name in path_violations(files))
    failures.extend(f"tracked private text: {name}" for name in text_violations(files))
    if failures:
        print("public hygiene check failed:", file=sys.stderr)
        for failure in failures:
            print(f"- {failure}", file=sys.stderr)
        return 1
    print(f"public hygiene check passed ({len(files)} tracked files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
