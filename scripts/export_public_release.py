"""Export a public-safe release tree from the private source repository."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    output = args.output.resolve()
    ensure_safe_output(output, args.force)
    if not args.allow_dirty:
        require_clean_worktree()

    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)

    source_ref = args.ref
    commit = git_text(["rev-parse", f"{source_ref}^{{commit}}"])
    tree = git_text(["rev-parse", f"{source_ref}^{{tree}}"])
    export_archive(source_ref, output)
    write_source_metadata(output, source_ref=source_ref, commit=commit, tree=tree)

    if args.init_git:
        init_public_git(output)
        if args.run_audit:
            run([sys.executable, "scripts/check_public_hygiene.py"], cwd=output)
        if args.commit:
            run(["git", "commit", "-m", args.commit_message], cwd=output)
    elif args.run_audit or args.commit:
        raise SystemExit("--run-audit and --commit require --init-git")

    print(f"exported {source_ref} ({commit[:12]}) to {output}")
    return 0


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="Destination directory for the public export.")
    parser.add_argument("--ref", default="HEAD", help="Git ref to export. Defaults to HEAD.")
    parser.add_argument("--force", action="store_true", help="Replace the output directory if it already exists.")
    parser.add_argument(
        "--allow-dirty",
        action="store_true",
        help="Allow exporting while the private working tree has uncommitted changes.",
    )
    parser.add_argument("--init-git", action="store_true", help="Initialize a fresh git repository in the export.")
    parser.add_argument(
        "--run-audit",
        action="store_true",
        help="Run the public hygiene check in the initialized export repository.",
    )
    parser.add_argument("--commit", action="store_true", help="Create the first public mirror commit.")
    parser.add_argument(
        "--commit-message",
        default="Public release snapshot",
        help="Commit message used with --commit.",
    )
    return parser.parse_args(argv)


def ensure_safe_output(output: Path, force: bool) -> None:
    root = ROOT.resolve()
    if output == root or root in output.parents:
        raise SystemExit("Output must be outside the private repository.")
    if len(output.parts) < 3:
        raise SystemExit(f"Refusing suspiciously broad output path: {output}")
    if output.exists() and not force:
        raise SystemExit(f"Output already exists; pass --force to replace it: {output}")


def require_clean_worktree() -> None:
    status = git_text(["status", "--porcelain"])
    if status:
        raise SystemExit("Private working tree is dirty; commit changes or pass --allow-dirty.")


def export_archive(source_ref: str, output: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="ctlens-public-export-") as tmp:
        archive = Path(tmp) / "release.zip"
        run(["git", "archive", "--format=zip", "--output", str(archive), source_ref], cwd=ROOT)
        with zipfile.ZipFile(archive) as zipped:
            zipped.extractall(output)


def write_source_metadata(output: Path, *, source_ref: str, commit: str, tree: str) -> None:
    metadata = {
        "schema": "codex_trace_lens.public_release_source.v1",
        "source_ref": source_ref,
        "source_commit": commit,
        "source_tree": tree,
        "version": read_project_version(ROOT / "pyproject.toml"),
        "exported_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "history_mode": "squashed-export",
    }
    (output / "PUBLIC_RELEASE_SOURCE.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def read_project_version(pyproject: Path) -> str | None:
    match = re.search(r'(?m)^version\s*=\s*"([^"]+)"', pyproject.read_text(encoding="utf-8"))
    return match.group(1) if match else None


def init_public_git(output: Path) -> None:
    run(["git", "init"], cwd=output)
    run(["git", "branch", "-M", "main"], cwd=output)
    run(["git", "add", "-A"], cwd=output)


def git_text(args: list[str]) -> str:
    completed = run(["git", *args], cwd=ROOT, capture=True)
    return completed.stdout.strip()


def run(args: list[str], *, cwd: Path, capture: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=cwd,
        check=True,
        text=True,
        encoding="utf-8",
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )


if __name__ == "__main__":
    raise SystemExit(main())
