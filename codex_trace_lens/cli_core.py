from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from . import __version__
from .cli_doctor import codex_sessions_summary, doctor_payload, resource_root_kind
from .cli_metrics import export_metrics_inputs
from .cli_paths import (
    bundled_resource_root,
    data_home,
    fetch_health,
    first_available_port,
    is_compatible_trace_server,
    is_port_available,
    is_relative_to,
    is_trace_lens_server,
    newest_new_trace_source,
    normalize_project_filter,
    project_root,
    read_state,
    runs_dir,
    script_path,
    terminate_process,
    viewer_url_from_state,
    write_state,
)
from . import providers


DEFAULT_PORT = 8765


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    if args.command == "run":
        return command_run(args)
    if args.command == "serve":
        return command_serve(args)
    if args.command == "open":
        return command_open(args)
    if args.command == "status":
        return command_status(args)
    if args.command == "doctor":
        return command_doctor(args)
    if args.command == "prune":
        return command_prune(args)
    if args.command == "export-metrics":
        return command_export_metrics(args)
    if args.command == "providers":
        return command_providers(args)
    raise SystemExit("missing command")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="ctlens", description="Codex Trace Lens launcher")
    parser.add_argument("--home", type=Path, default=None, help="Trace Lens data home. Defaults to the platform local app-data directory.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run = subparsers.add_parser("run", help="Run a traced Codex task and show it in the live viewer.")
    run.add_argument("--prompt", required=True, help="Prompt to pass to codex exec through stdin.")
    run.add_argument("--workdir", type=Path, default=Path.cwd(), help="Working directory for the traced Codex task.")
    run.add_argument("--permission-profile", choices=("inspect", "edit", "full"), default="inspect")
    run.add_argument("--sandbox", choices=("read-only", "workspace-write", "danger-full-access"), default="")
    run.add_argument("--sandbox-probe", action="store_true")
    run.add_argument("--no-sandbox-probe-cache", action="store_true")
    run.add_argument("--model", default="")
    run.add_argument("--reasoning", default="")
    run.add_argument("--max-events", type=int, default=80)
    run.add_argument("--live-refresh-seconds", type=int, default=4)
    run.add_argument("--skip-git-repo-check", action="store_true")
    run.add_argument("--dry-run", action="store_true")
    run.add_argument("--no-open", action="store_true", help="Do not open the viewer when this command starts the server.")
    run.add_argument("--port", type=int, default=DEFAULT_PORT, help="Preferred live-server port.")
    run.add_argument("--include-project", action="append", default=[], help="Only show Desktop sessions for this project label. Repeat or comma-separate values.")

    serve = subparsers.add_parser("serve", help="Run the live server in the foreground using the global store.")
    serve.add_argument("--port", type=int, default=DEFAULT_PORT)
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--poll-seconds", type=float, default=0.5)
    serve.add_argument("--refresh-seconds", type=float, default=15.0)
    serve.add_argument("--max-runs", type=int, default=20)
    serve.add_argument("--include-project", action="append", default=[], help="Only show Desktop sessions for this project label. Repeat or comma-separate values.")

    open_cmd = subparsers.add_parser("open", help="Start or reuse the live server, then open the viewer.")
    open_cmd.add_argument("--port", type=int, default=DEFAULT_PORT)
    open_cmd.add_argument("--include-project", action="append", default=[], help="Only show Desktop sessions for this project label. Repeat or comma-separate values.")

    status = subparsers.add_parser("status", help="Print live-server status.")
    status.add_argument("--port", type=int, default=DEFAULT_PORT)

    doctor = subparsers.add_parser("doctor", help="Check local Trace Lens install and runtime paths.")
    doctor.add_argument("--port", type=int, default=DEFAULT_PORT)
    doctor.add_argument("--show-paths", action="store_true", help="Print full local paths for troubleshooting.")

    prune = subparsers.add_parser("prune", help="Prune old global trace artifacts.")
    prune.add_argument("--keep-days", type=int, required=True)
    prune.add_argument("--yes", action="store_true", help="Actually delete files. Without this, prune is a dry run.")

    export_metrics = subparsers.add_parser("export-metrics", help="Export aggregate local metrics for self-tuning or manual sharing.")
    export_metrics.add_argument("paths", type=Path, nargs="*", help="Comparison JSON, performance JSON, or trace JSONL inputs. Defaults to local runs.")
    export_metrics.add_argument("-o", "--output", type=Path, default=None, help="Write aggregate metrics JSON to this path.")
    export_metrics.add_argument("--privacy-level", choices=("aggregate",), default="aggregate", help="Only aggregate bundles are supported.")
    export_metrics.add_argument("--include-codex-sessions", action="store_true", help="Include local Codex Desktop rollout sessions in addition to Trace Lens wrapper runs.")
    export_metrics.add_argument("--since-days", type=float, default=None, help="Only include auto-discovered local runs and sessions modified within this many days.")
    export_metrics.add_argument("--session-limit", type=int, default=1000, help="Maximum number of Codex Desktop session JSONL files to auto-include.")

    provider_cmd = subparsers.add_parser("providers", help="Configure and probe external model providers.")
    provider_sub = provider_cmd.add_subparsers(dest="providers_command", required=True)

    configure = provider_sub.add_parser("configure-local", help="Store local key-file paths without copying API keys.")
    configure.add_argument("--deepseek-key-file", type=Path, default=None)
    configure.add_argument("--openai-key-file", type=Path, default=None)
    configure.add_argument("--provider", action="append", default=[], help="Provider name for a generic key-file entry.")
    configure.add_argument("--api-key-file", type=Path, action="append", default=[], help="Key file matching each --provider.")

    probe = provider_sub.add_parser("probe", help="Check configured provider auth and model endpoint reachability.")
    probe.add_argument("--provider", default="all")

    call = provider_sub.add_parser("call", help="Make one small provider call and print redacted JSON metadata.")
    call.add_argument("--provider", required=True)
    call.add_argument("--prompt", required=True)
    call.add_argument("--model", default="")
    call.add_argument("--max-output-tokens", type=int, default=256)
    call.add_argument("--hide-output", action="store_true", help="Omit provider text output from stdout.")
    return parser.parse_args(argv)


def command_run(args: argparse.Namespace) -> int:
    home = data_home(args.home)
    runs = runs_dir(home)
    runs.mkdir(parents=True, exist_ok=True)
    server: dict[str, object] = {}
    before_sources = {path.name for path in runs.glob("codex-run-*.jsonl")}

    if not args.dry_run:
        server = ensure_server(home, runs, args.port, args.include_project)
        if server.get("started") and not args.no_open:
            webbrowser.open(str(server["url"]))
        elif server.get("url"):
            print(f"Trace Lens viewer: {server['url']}", flush=True)

    command = [
        sys.executable,
        str(script_path("invoke_codex_traced.py")),
        "--prompt",
        args.prompt,
        "--workdir",
        str(args.workdir.resolve()),
        "--output-dir",
        str(runs),
        "--permission-profile",
        args.permission_profile,
        "--max-events",
        str(args.max_events),
        "--live-refresh-seconds",
        str(args.live_refresh_seconds),
        "--no-live-index",
    ]
    if args.sandbox:
        command.extend(["--sandbox", args.sandbox])
    if args.sandbox_probe:
        command.append("--sandbox-probe")
    if args.no_sandbox_probe_cache:
        command.append("--no-sandbox-probe-cache")
    if args.model:
        command.extend(["--model", args.model])
    if args.reasoning:
        command.extend(["--reasoning", args.reasoning])
    if args.skip_git_repo_check:
        command.append("--skip-git-repo-check")
    if args.dry_run:
        command.append("--dry-run")

    exit_code = subprocess.run(command, cwd=project_root()).returncode
    if not args.dry_run and server.get("url"):
        source = newest_new_trace_source(runs, before_sources)
        if source:
            print(f"Trace Lens run: {server['url']}?run={quote(source, safe='')}", flush=True)
    return exit_code


def command_serve(args: argparse.Namespace) -> int:
    home = data_home(args.home)
    runs = runs_dir(home)
    runs.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        str(script_path("serve_codex_trace_ui.py")),
        "--logs-dir",
        str(runs),
        "--host",
        args.host,
        "--port",
        str(args.port),
        "--poll-seconds",
        str(args.poll_seconds),
        "--refresh-seconds",
        str(args.refresh_seconds),
        "--max-runs",
        str(args.max_runs),
    ]
    for project in args.include_project or []:
        command.extend(["--include-project", project])
    return subprocess.run(command, cwd=project_root()).returncode


def command_open(args: argparse.Namespace) -> int:
    home = data_home(args.home)
    server = ensure_server(home, runs_dir(home), args.port, args.include_project)
    webbrowser.open(str(server["url"]))
    print(f"Trace Lens viewer: {server['url']}", flush=True)
    return 0


def command_status(args: argparse.Namespace) -> int:
    home = data_home(args.home)
    state = read_state(home)
    candidates = []
    if state.get("url"):
        candidates.append(str(state["url"]))
    candidates.append(f"http://127.0.0.1:{args.port}/")
    for url in dict.fromkeys(candidates):
        health = fetch_health(url)
        if is_trace_lens_server(health):
            print(json.dumps(health, ensure_ascii=False, indent=2), flush=True)
            return 0
    print("Trace Lens server is not running.", flush=True)
    return 1


def command_doctor(args: argparse.Namespace) -> int:
    home = data_home(args.home)
    payload = doctor_payload(home, args.port, show_paths=args.show_paths)
    print(json.dumps(payload, ensure_ascii=False, indent=2), flush=True)
    return 0 if payload["ok"] else 1


def command_prune(args: argparse.Namespace) -> int:
    home = data_home(args.home)
    runs = runs_dir(home).resolve()
    cutoff = time.time() - max(0, args.keep_days) * 24 * 60 * 60
    candidates = []
    if runs.is_dir():
        for path in runs.glob("codex-run-*"):
            if path.is_file() and path.stat().st_mtime < cutoff:
                candidates.append(path)
    print(f"Prune candidates: {len(candidates)} files older than {args.keep_days} days in {runs}", flush=True)
    if not args.yes:
        print("Dry run only. Re-run with --yes to delete.", flush=True)
        return 0
    deleted = 0
    for path in candidates:
        resolved = path.resolve()
        if not is_relative_to(resolved, runs):
            continue
        resolved.unlink()
        deleted += 1
    print(f"Deleted {deleted} files.", flush=True)
    return 0


def command_export_metrics(args: argparse.Namespace) -> int:
    home = data_home(args.home)
    inputs = export_metrics_inputs(
        home,
        explicit_paths=args.paths,
        include_codex_sessions=args.include_codex_sessions,
        since_days=args.since_days,
        session_limit=args.session_limit,
    )
    command = [
        sys.executable,
        str(script_path("build_metrics_bundle.py")),
        *[str(path) for path in inputs],
        "--privacy-level",
        args.privacy_level,
        "--install-kind",
        resource_root_kind(project_root()),
    ]
    if args.output:
        command.extend(["--output", str(args.output.expanduser().resolve())])
    return subprocess.run(command, cwd=project_root()).returncode


def command_providers(args: argparse.Namespace) -> int:
    home = data_home(args.home)
    if args.providers_command == "configure-local":
        if len(args.provider) != len(args.api_key_file):
            raise SystemExit("--provider and --api-key-file must be supplied in matching pairs")
        path = providers.write_local_config(
            home,
            deepseek_key_file=args.deepseek_key_file,
            openai_key_file=args.openai_key_file,
            provider_key_files=dict(zip(args.provider, args.api_key_file)),
        )
        print(
            json.dumps(
                {"config": "[configured]", "configFileName": path.name, "providers": providers.provider_summary(home)},
                ensure_ascii=False,
                indent=2,
            ),
            flush=True,
        )
        return 0
    if args.providers_command == "probe":
        names = providers.provider_names(home) if args.provider == "all" else [args.provider]
        try:
            results = [providers.probe_provider(name, home) for name in names]
        except providers.ProviderError as exc:
            print(f"provider error: {exc}", file=sys.stderr, flush=True)
            return 2
        print(json.dumps({"providers": results}, ensure_ascii=False, indent=2), flush=True)
        return 0 if all(item.get("status") == "ok" for item in results) else 1
    if args.providers_command == "call":
        try:
            result = providers.call_provider(
                args.provider,
                home,
                args.prompt,
                model=args.model or None,
                max_output_tokens=args.max_output_tokens,
            )
        except providers.ProviderError as exc:
            print(f"provider error: {exc}", file=sys.stderr, flush=True)
            return 2
        if args.hide_output:
            result = dict(result)
            result.pop("output_text", None)
        print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
        return 0 if 200 <= int(result.get("status") or 0) < 300 else 1
    raise SystemExit("missing providers command")


def ensure_server(home: Path, runs: Path, preferred_port: int, include_projects: list[str] | None = None) -> dict[str, object]:
    project_filter = normalize_project_filter(include_projects)
    state = read_state(home)
    if state.get("url"):
        health = fetch_health(str(state["url"]))
        if is_compatible_trace_server(health, runs, project_filter):
            if state.get("launcherVersion") and state.get("launcherVersion") != __version__:
                print("Trace Lens server is running from an older launcher state; restart if the UI looks stale.", flush=True)
            return {"started": False, "url": state["url"], "health": health}

    preferred_url = f"http://127.0.0.1:{preferred_port}/"
    preferred_health = fetch_health(preferred_url)
    if is_compatible_trace_server(preferred_health, runs, project_filter):
        write_state(
            home,
            {
                "server": "codex-trace-lens",
                "launcherVersion": __version__,
                "pid": None,
                "url": preferred_url,
                "port": preferred_port,
                "logsDir": str(runs),
                "projectFilter": sorted(project_filter),
                "startedAt": datetime.now(timezone.utc).isoformat(),
            },
        )
        return {"started": False, "url": preferred_url, "health": preferred_health}
    if is_trace_lens_server(preferred_health):
        print(
            f"Port {preferred_port} is already serving a different Trace Lens logsDir; starting another server.",
            flush=True,
        )

    port = first_available_port(preferred_port)
    url = f"http://127.0.0.1:{port}/"
    home.mkdir(parents=True, exist_ok=True)
    runs.mkdir(parents=True, exist_ok=True)
    log_path = home / "server.log"
    command = [
        sys.executable,
        str(script_path("serve_codex_trace_ui.py")),
        "--logs-dir",
        str(runs),
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--poll-seconds",
        "0.5",
    ]
    for project in sorted(project_filter):
        command.extend(["--include-project", project])
    creationflags = 0
    start_new_session = False
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        start_new_session = True
    stdout = log_path.open("a", encoding="utf-8")
    try:
        process = subprocess.Popen(
            command,
            cwd=project_root(),
            stdout=stdout,
            stderr=subprocess.STDOUT,
            text=True,
            creationflags=creationflags,
            start_new_session=start_new_session,
        )
    finally:
        stdout.close()
    deadline = time.time() + 10
    health: dict | None = None
    while time.time() < deadline:
        health = fetch_health(url)
        if is_trace_lens_server(health):
            break
        if process.poll() is not None:
            raise RuntimeError(f"Trace Lens server exited early with code {process.returncode}; see {log_path}")
        time.sleep(0.2)
    else:
        terminate_process(process)
        raise RuntimeError(f"Trace Lens server did not become healthy; see {log_path}")

    write_state(
        home,
        {
            "server": "codex-trace-lens",
            "launcherVersion": __version__,
            "pid": process.pid,
            "url": url,
            "port": port,
            "logsDir": str(runs),
            "projectFilter": sorted(project_filter),
            "startedAt": datetime.now(timezone.utc).isoformat(),
        },
    )
    print(f"Started Trace Lens server: {url}", flush=True)
    return {"started": True, "url": url, "health": health}


if __name__ == "__main__":
    raise SystemExit(main())
