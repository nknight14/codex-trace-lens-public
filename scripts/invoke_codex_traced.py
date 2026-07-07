"""Cross-platform traced wrapper for `codex exec --json`."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
VISUALIZER = ROOT / "scripts" / "visualize_codex_jsonl.py"
UI_RENDERER = ROOT / "scripts" / "render_codex_trace_ui.py"
SANDBOX_CHOICES = ("read-only", "workspace-write", "danger-full-access")
PROFILE_CHOICES = ("inspect", "edit", "full")
PROBE_CACHE_PATH = Path(os.environ.get("CODEX_TRACE_PROBE_CACHE", Path.home() / ".cache" / "codex-trace-lens" / "sandbox-probe.json"))
PROBE_CACHE_TTL_SECONDS = 7 * 24 * 60 * 60


def default_data_home() -> Path:
    explicit = os.environ.get("CODEX_TRACE_LENS_HOME")
    if explicit:
        return Path(explicit).expanduser().resolve()
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return (base / "codex-trace-lens").resolve()


def default_output_dir() -> Path:
    explicit = os.environ.get("CODEX_TRACE_LENS_RUNS_DIR")
    if explicit:
        return Path(explicit).expanduser().resolve()
    return default_data_home() / "runs"


DEFAULT_OUTPUT_DIR = default_output_dir()


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt", required=True, help="Task prompt to pass to `codex exec`.")
    parser.add_argument("--workdir", type=Path, default=Path.cwd(), help="Working directory for the traced Codex task.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="Directory for JSONL, reports, and live index.")
    parser.add_argument("--max-events", type=int, default=80, help="Maximum events included in the Markdown report.")
    parser.add_argument("--permission-profile", choices=PROFILE_CHOICES, default="inspect", help="Advisory task-intent profile.")
    parser.add_argument("--sandbox", choices=SANDBOX_CHOICES, default="", help="Explicit Codex sandbox mode. Overrides profile defaults.")
    parser.add_argument("--sandbox-probe", action="store_true", help="Run a real Codex sandbox probe before the traced task. This consumes a small amount of model quota.")
    parser.add_argument("--no-sandbox-probe-cache", action="store_true", help="Ignore cached sandbox probe results and run a fresh probe.")
    parser.add_argument("--model", default="", help="Optional Codex model override.")
    parser.add_argument("--reasoning", default="", help="Optional model_reasoning_effort override.")
    parser.add_argument("--live-refresh-seconds", type=int, default=4, help="Minimum seconds between live index refreshes while streaming.")
    parser.add_argument("--skip-git-repo-check", action="store_true", help="Pass --skip-git-repo-check to codex exec.")
    parser.add_argument("--no-live-index", action="store_true", help="Do not update index.html while the run streams.")
    parser.add_argument("--dry-run", action="store_true", help="Print the planned command and artifact paths without running Codex.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    return run(args)


def run(args: argparse.Namespace) -> int:
    workdir = resolve_workdir(args.workdir)
    output_dir = resolve_output_dir(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    live_refresh_seconds = max(1, int(args.live_refresh_seconds))
    artifacts = run_artifacts(output_dir)
    trace_output_prefix = repo_relative_posix(workdir, output_dir)
    if trace_output_prefix.startswith(".."):
        trace_output_prefix = ""

    selected = select_effective_sandbox(args.permission_profile, args.sandbox)
    effective_sandbox = selected["sandbox"]
    sandbox_source = selected["source"]
    if args.sandbox_probe and effective_sandbox != "danger-full-access":
        probe = probe_sandbox(effective_sandbox, args.skip_git_repo_check, use_cache=not args.no_sandbox_probe_cache)
        probe_suffix = "probe-cache" if probe.get("cached") else "probe"
        if probe["ok"]:
            sandbox_source += f"+{probe_suffix}-ok"
        elif args.sandbox:
            raise RuntimeError(f"explicit sandbox probe failed: {probe['detail']}")
        else:
            effective_sandbox = "danger-full-access"
            sandbox_source += f"+{probe_suffix}-fallback"

    effective_prompt = profile_prompt(args.permission_profile, args.prompt)
    codex_command = build_codex_command(
        artifacts["final"],
        effective_sandbox,
        args.model,
        args.reasoning,
        args.skip_git_repo_check,
    )
    if args.dry_run:
        print(
            json.dumps(
                {
                    "codex_command": ["codex", *codex_command],
                    "prompt_transport": "stdin",
                    "workdir": str(workdir),
                    "permission_profile": args.permission_profile,
                    "effective_sandbox": effective_sandbox,
                    "sandbox_source": sandbox_source,
                    "jsonl_path": str(artifacts["jsonl"]),
                    "final_message_path": str(artifacts["final"]),
                    "trace_report_path": str(artifacts["report"]),
                    "trace_ui_path": str(artifacts["index"]),
                    "permission_report_path": str(artifacts["permission"]),
                    "live_index": not args.no_live_index,
                    "live_refresh_seconds": live_refresh_seconds,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    before = git_status_snapshot(workdir, trace_output_prefix)
    print("Starting traced Codex exec...", flush=True)
    print(f"Workdir: {workdir}", flush=True)
    print(f"JSONL: {artifacts['jsonl']}", flush=True)
    print(f"Final message: {artifacts['final']}", flush=True)
    print(f"Trace report: {artifacts['report']}", flush=True)
    print(f"Trace UI: {artifacts['index']}", flush=True)
    print(f"Live index: {not args.no_live_index}", flush=True)
    print(f"Permission profile: {args.permission_profile} ({effective_sandbox}; {sandbox_source})", flush=True)

    if artifacts["jsonl"].exists():
        artifacts["jsonl"].unlink()
    write_trace_lens_meta(
        artifacts["jsonl"],
        workdir,
        args.permission_profile,
        effective_sandbox,
        sandbox_source,
        args.model,
        args.reasoning,
    )

    exit_code = stream_codex_run(
        codex_command,
        effective_prompt,
        workdir,
        artifacts["jsonl"],
        output_dir,
        artifacts["index"],
        live_refresh_seconds,
        args.no_live_index,
    )
    if artifacts["jsonl"].exists():
        render_trace_artifacts(artifacts["jsonl"], artifacts["report"], output_dir, artifacts["index"], args.max_events, live_refresh_seconds, args.no_live_index)
    else:
        print("No JSONL file was created; skipping trace rendering.", flush=True)

    after = git_status_snapshot(workdir, trace_output_prefix)
    guard_result = compare_status(before, after)
    write_permission_report(artifacts["permission"], args.permission_profile, effective_sandbox, sandbox_source, before, after, guard_result)
    print(f"Permission report: {artifacts['permission']}", flush=True)
    if args.permission_profile == "inspect" and guard_result == "changed":
        print("WARNING: inspect profile detected workspace changes outside trace outputs.", flush=True)
    print(f"Traced Codex exec finished with exit code {exit_code}.", flush=True)
    return exit_code


def resolve_output_dir(output_dir: Path) -> Path:
    return output_dir if output_dir.is_absolute() else (ROOT / output_dir).resolve()


def resolve_workdir(workdir: Path) -> Path:
    return workdir.resolve()


def run_artifacts(output_dir: Path) -> dict[str, Path]:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
    base = f"codex-run-{timestamp}"
    return {
        "jsonl": output_dir / f"{base}.jsonl",
        "final": output_dir / f"{base}-final.md",
        "report": output_dir / f"{base}-trace.md",
        "permission": output_dir / f"{base}-permission.md",
        "index": output_dir / "index.html",
    }


def select_effective_sandbox(permission_profile: str, explicit_sandbox: str = "") -> dict[str, str]:
    if explicit_sandbox:
        return {"sandbox": explicit_sandbox, "source": "explicit"}
    if platform.system().lower().startswith("win"):
        return {"sandbox": "danger-full-access", "source": "windows-advisory-profile"}
    mapping = {
        "inspect": "read-only",
        "edit": "workspace-write",
        "full": "danger-full-access",
    }
    return {"sandbox": mapping[permission_profile], "source": "native-profile"}


def profile_prompt(permission_profile: str, prompt: str) -> str:
    if permission_profile == "inspect":
        prefix = (
            "Permission profile: inspect. Do not modify files or persistent state. "
            "You may run local read/analysis commands. Do not read secrets unless explicitly requested. "
            "If the task requires edits, report that instead of making the change."
        )
    elif permission_profile == "edit":
        prefix = (
            "Permission profile: edit. Only modify files inside the current repository unless the user explicitly asks for a broader target. "
            "Do not perform destructive git operations, publish, install system software, edit secrets, or change user/system settings. "
            "If the task requires broader permission, report that instead of doing it."
        )
    else:
        prefix = "Permission profile: full. Perform only the requested task. Avoid destructive operations unless they are explicitly requested."
    return f"{prefix}\n\n{prompt}"


def build_codex_command(final_path: Path, sandbox: str, model: str, reasoning: str, skip_git_repo_check: bool) -> list[str]:
    command = ["exec", "--json", "--output-last-message", str(final_path), "--sandbox", sandbox]
    if model:
        command.extend(["--model", model])
    if reasoning:
        command.extend(["-c", f'model_reasoning_effort="{reasoning}"'])
    if skip_git_repo_check:
        command.append("--skip-git-repo-check")
    command.append("-")
    return command


def stream_codex_run(
    codex_command: list[str],
    prompt: str,
    workdir: Path,
    jsonl_path: Path,
    output_dir: Path,
    index_path: Path,
    live_refresh_seconds: int,
    no_live_index: bool,
) -> int:
    renderer = LiveIndexRenderer(output_dir, index_path, live_refresh_seconds, no_live_index)
    executable = codex_executable()
    process = subprocess.Popen(
        [executable, *codex_command],
        cwd=workdir,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    last_live_render = 0.0
    assert process.stdout is not None
    prompt_writer = write_prompt_async(process.stdin, prompt)
    try:
        with jsonl_path.open("a", encoding="utf-8", newline="\n") as handle:
            for raw_line in process.stdout:
                line = raw_line.rstrip("\r\n")
                if not line.strip():
                    continue
                out_line = add_capture_timestamp(line)
                handle.write(out_line + "\n")
                handle.flush()
                print(out_line, flush=True)
                now = time.monotonic()
                if not no_live_index and now - last_live_render >= live_refresh_seconds:
                    renderer.request()
                    last_live_render = now
        return process.wait()
    except KeyboardInterrupt:
        print("Interrupted; terminating child Codex process and writing trace artifacts.", flush=True)
        terminate_process(process)
        return 130
    finally:
        if prompt_writer is not None:
            prompt_writer.join(timeout=1)
        renderer.finish()


def write_trace_lens_meta(
    jsonl_path: Path,
    workdir: Path,
    permission_profile: str,
    effective_sandbox: str,
    sandbox_source: str,
    model: str,
    reasoning: str,
) -> None:
    parent_context = codex_parent_thread_context()
    payload = {
        "schema_version": "codex.trace_lens.meta.v1",
        "originator": "Codex Trace Lens",
        "cwd": str(workdir),
        "cli_version": codex_version(),
        "source": "invoke_codex_traced",
        "capture_kind": "controlled-run",
        "permission_profile": permission_profile,
        "effective_sandbox": effective_sandbox,
        "sandbox_source": sandbox_source,
        "model": model,
        "reasoning": reasoning,
    }
    if parent_context.get("thread_id"):
        payload["parent_thread_id"] = parent_context["thread_id"]
    if parent_context.get("thread_title"):
        payload["parent_thread_title"] = parent_context["thread_title"]
    event = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "type": "trace_lens.meta",
        "payload": payload,
    }
    jsonl_path.write_text(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def codex_parent_thread_context() -> dict[str, str]:
    thread_id = os.environ.get("CODEX_THREAD_ID", "").strip()
    if not thread_id:
        return {}
    return {"thread_id": thread_id, "thread_title": codex_session_index_title(thread_id)}


def codex_session_index_title(thread_id: str) -> str:
    index_path = Path(os.environ.get("CODEX_TRACE_LENS_CODEX_SESSION_INDEX", Path.home() / ".codex" / "session_index.jsonl"))
    if not index_path.is_file():
        return ""
    try:
        with index_path.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict) and row.get("id") == thread_id:
                    title = row.get("thread_name")
                    return title.strip() if isinstance(title, str) else ""
    except OSError:
        return ""
    return ""


def write_prompt_async(stdin: Any, prompt: str) -> threading.Thread | None:
    if stdin is None:
        return None

    def write_prompt() -> None:
        try:
            stdin.write(prompt)
            stdin.close()
        except OSError:
            pass

    writer = threading.Thread(target=write_prompt, name="codex-trace-prompt-writer", daemon=True)
    writer.start()
    return writer


class LiveIndexRenderer:
    def __init__(self, output_dir: Path, index_path: Path, refresh_seconds: int, disabled: bool) -> None:
        self.output_dir = output_dir
        self.index_path = index_path
        self.refresh_seconds = refresh_seconds
        self.disabled = disabled
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def request(self) -> bool:
        if self.disabled:
            return False
        with self._lock:
            if self._thread and self._thread.is_alive():
                return False
            self._thread = threading.Thread(target=self._render, daemon=True)
            self._thread.start()
            return True

    def finish(self) -> None:
        thread = self._thread
        if thread and thread.is_alive():
            thread.join(timeout=max(2, self.refresh_seconds * 2))

    def _render(self) -> None:
        update_live_trace_index(self.output_dir, self.index_path, self.refresh_seconds)


def terminate_process(process: subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def add_capture_timestamp(line: str) -> str:
    captured_at = datetime.now(timezone.utc).isoformat()
    try:
        event = json.loads(line)
    except json.JSONDecodeError:
        return line
    if not isinstance(event, dict):
        return line
    event["_captured_at"] = captured_at
    return json.dumps(event, ensure_ascii=False, separators=(",", ":"))


def render_trace_artifacts(
    jsonl_path: Path,
    report_path: Path,
    output_dir: Path,
    index_path: Path,
    max_events: int,
    live_refresh_seconds: int,
    no_live_index: bool,
) -> None:
    print("Rendering trace report...", flush=True)
    subprocess.run([sys.executable, str(VISUALIZER), str(jsonl_path), "-o", str(report_path), "--max-events", str(max_events)], cwd=ROOT, check=False)
    if not no_live_index:
        print("Rendering trace UI index...", flush=True)
        if not update_live_trace_index(output_dir, index_path, live_refresh_seconds):
            print("Trace UI index rendering failed.", flush=True)


def update_live_trace_index(output_dir: Path, index_path: Path, refresh_seconds: int) -> bool:
    sources = sorted(output_dir.glob("codex-run-*.jsonl"), key=lambda path: (path.stat().st_mtime, path.name))
    if not sources:
        return False
    completed = subprocess.run(
        [sys.executable, str(UI_RENDERER), *[str(source) for source in sources], "-o", str(index_path), "--live", "--refresh-seconds", str(refresh_seconds)],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    return completed.returncode == 0


def probe_sandbox(sandbox: str, skip_git_repo_check: bool, use_cache: bool = True) -> dict[str, Any]:
    key = probe_cache_key(sandbox, skip_git_repo_check)
    if use_cache:
        cached = read_probe_cache(key)
        if cached is not None:
            return {**cached, "cached": True}
    with tempfile.TemporaryDirectory(prefix="codex-trace-sandbox-probe-") as tmp:
        final_path = Path(tmp) / "probe-final.md"
        command = build_codex_command(final_path, sandbox, "", "low", skip_git_repo_check)
        try:
            completed = subprocess.run(
                [codex_executable(), *command],
                cwd=ROOT,
                input="Sandbox probe: reply OK only.",
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            result = {"ok": False, "detail": str(exc)}
            write_probe_cache(key, result)
            return result
    result = {"ok": completed.returncode == 0, "detail": (completed.stderr or completed.stdout or "").strip()}
    write_probe_cache(key, result)
    return result


def codex_version() -> str:
    try:
        completed = subprocess.run([codex_executable(), "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    return (completed.stdout or completed.stderr or "unknown").strip() or "unknown"


def codex_executable() -> str:
    explicit = os.environ.get("CODEX_TRACE_CODEX")
    if explicit:
        return explicit
    names = ["codex"]
    if platform.system().lower().startswith("win"):
        names = ["codex.cmd", "codex.exe", "codex"]
    for name in names:
        value = shutil.which(name)
        if value:
            return value
    raise RuntimeError("codex executable was not found. Set CODEX_TRACE_CODEX.")


def probe_cache_key(sandbox: str, skip_git_repo_check: bool) -> str:
    return "|".join(
        [
            platform.system(),
            platform.release(),
            codex_version(),
            sandbox,
            "skip-git" if skip_git_repo_check else "git-check",
        ]
    )


def read_probe_cache(key: str) -> dict[str, Any] | None:
    try:
        payload = json.loads(PROBE_CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    record = payload.get(key) if isinstance(payload, dict) else None
    if not isinstance(record, dict):
        return None
    timestamp = record.get("timestamp")
    result = record.get("result")
    if not isinstance(timestamp, (int, float)) or not isinstance(result, dict):
        return None
    if time.time() - float(timestamp) > PROBE_CACHE_TTL_SECONDS:
        return None
    return {"ok": bool(result.get("ok")), "detail": str(result.get("detail") or "")}


def write_probe_cache(key: str, result: dict[str, Any]) -> None:
    try:
        payload = json.loads(PROBE_CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    payload[key] = {
        "timestamp": time.time(),
        "result": {"ok": bool(result.get("ok")), "detail": str(result.get("detail") or "")},
    }
    try:
        PROBE_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        PROBE_CACHE_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError:
        return


def repo_relative_posix(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix().rstrip("/")
    except ValueError:
        return ""


def git_status_snapshot(root: Path, trace_output_prefix: str) -> list[str] | None:
    try:
        inside = subprocess.run(["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if inside.returncode != 0 or inside.stdout.strip() != "true":
            return None
        status = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain=v1", "--untracked-files=all"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if status.returncode != 0:
            return None
    except OSError:
        return None
    return [line for line in status.stdout.splitlines() if not ignored_status_line(line, trace_output_prefix)]


def ignored_status_line(line: str, trace_output_prefix: str) -> bool:
    status_path = git_status_path(line)
    if not status_path:
        return False
    if trace_output_prefix and (status_path == trace_output_prefix or status_path.startswith(f"{trace_output_prefix}/")):
        return True
    return "/__pycache__/" in f"/{status_path}/" or status_path.endswith(".pyc")


def git_status_path(line: str) -> str:
    if len(line) < 4:
        return ""
    raw_path = line[3:]
    if " -> " in raw_path:
        raw_path = raw_path.split(" -> ", 1)[1]
    if len(raw_path) > 1 and raw_path.startswith('"') and raw_path.endswith('"'):
        raw_path = raw_path[1:-1]
    return raw_path.replace("\\", "/")


def compare_status(before: list[str] | None, after: list[str] | None) -> str:
    if before is None or after is None:
        return "unavailable"
    return "unchanged" if sorted(before) == sorted(after) else "changed"


def format_status_block(lines: list[str] | None) -> str:
    if lines is None:
        return "_Unavailable_"
    if not lines:
        return "_No user workspace changes outside trace outputs._"
    return "```text\n" + "\n".join(lines) + "\n```"


def write_permission_report(
    path: Path,
    profile: str,
    effective_sandbox: str,
    sandbox_source: str,
    before: list[str] | None,
    after: list[str] | None,
    guard_result: str,
) -> None:
    content = "\n".join(
        [
            "# Codex Trace Permission Report",
            "",
            f"- Permission profile: `{profile}`",
            f"- Effective sandbox: `{effective_sandbox}`",
            f"- Sandbox source: `{sandbox_source}`",
            f"- Guard result: `{guard_result}`",
            "- Guard scope: compares git status before/after, excluding trace output files and Python cache files.",
            "",
            "## Before",
            "",
            format_status_block(before),
            "",
            "## After",
            "",
            format_status_block(after),
            "",
        ]
    )
    path.write_text(content, encoding="utf-8")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as exc:
        print(f"invoke failed: {exc}", file=sys.stderr)
        raise SystemExit(2)
