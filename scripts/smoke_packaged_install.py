"""Smoke-test a non-editable Codex Trace Lens install."""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import venv
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="ctlens-install-smoke-") as tmp:
        root = Path(tmp)
        venv_dir = root / "venv"
        home = root / "home"
        runs = root / "runs"
        venv.create(venv_dir, with_pip=True)
        python = venv_executable(venv_dir, "python")
        ctlens = venv_executable(venv_dir, "ctlens")
        env = smoke_env(home, runs)

        run([str(python), "-m", "pip", "install", "--disable-pip-version-check", str(ROOT)], env=env, cwd=root)
        run([str(python), "-c", "import codex_trace_lens.server.rollout_turns"], env=env, cwd=root)
        doctor = run([str(ctlens), "--home", str(home), "doctor"], env=env, cwd=root, capture=True)
        payload = json.loads(doctor.stdout)
        if not payload.get("ok"):
            raise SystemExit(f"ctlens doctor failed after package install: {doctor.stdout}")
        if payload.get("resourceRootKind") != "packaged-data":
            raise SystemExit(f"ctlens doctor used {payload.get('resourceRootKind')} resources instead of packaged data: {doctor.stdout}")
        run_packaged_server_smoke(python, home, runs, env, cwd=root)
        run(
            [
                str(ctlens),
                "--home",
                str(home),
                "run",
                "--prompt",
                "Packaged install dry-run.",
                "--workdir",
                str(ROOT),
                "--dry-run",
                "--no-open",
            ],
            env=env,
            cwd=root,
        )
    return 0


def run_packaged_server_smoke(python: Path, home: Path, runs: Path, env: dict[str, str], *, cwd: Path) -> None:
    port = unused_localhost_port()
    home.mkdir(parents=True, exist_ok=True)
    creationflags = 0
    start_new_session = False
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        start_new_session = True
    process = subprocess.Popen(
        [
            str(python),
            "-m",
            "codex_trace_lens.cli",
            "--home",
            str(home),
            "serve",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--max-runs",
            "0",
        ],
        cwd=cwd,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        text=True,
        creationflags=creationflags,
        start_new_session=start_new_session,
    )
    try:
        health = wait_for_health(port)
        if health.get("server") != "codex-trace-lens":
            raise RuntimeError(f"unexpected health payload: {health}")
        if Path(str(health.get("logsDir", ""))).resolve() != runs.resolve():
            raise RuntimeError(f"server used wrong runs dir: {health}")
    finally:
        terminate_process_tree(process)


def wait_for_health(port: int) -> dict:
    deadline = time.time() + 15
    last_error = ""
    while time.time() < deadline:
        try:
            with urlopen(Request(f"http://127.0.0.1:{port}/api/health"), timeout=1) as response:
                return json.loads(response.read().decode("utf-8"))
        except (OSError, URLError, json.JSONDecodeError) as exc:
            last_error = str(exc)
            time.sleep(0.2)
    raise RuntimeError(f"packaged ctlens serve did not become healthy on port {port}: {last_error}")


def unused_localhost_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def terminate_process_tree(process: subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        if os.name != "nt":
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        else:
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        process.wait(timeout=10)


def smoke_env(home: Path, runs: Path) -> dict[str, str]:
    env = dict(os.environ)
    env.pop("CODEX_TRACE_LENS_REPO", None)
    env["CODEX_TRACE_LENS_HOME"] = str(home)
    env["CODEX_TRACE_LENS_RUNS_DIR"] = str(runs)
    return env


def venv_executable(venv_dir: Path, name: str) -> Path:
    if os.name == "nt":
        suffix = ".exe" if name != "python" else ".exe"
        return venv_dir / "Scripts" / f"{name}{suffix}"
    return venv_dir / "bin" / name


def run(command: list[str], *, env: dict[str, str], cwd: Path = ROOT, capture: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        check=True,
        text=True,
        encoding="utf-8",
        capture_output=capture,
    )


if __name__ == "__main__":
    raise SystemExit(main())
