from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
from importlib import metadata
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen


DIST_NAME = "codex-trace-lens"
DATA_ROOT_NAME = "codex_trace_lens_data"
STATE_FILE = "server-state.json"


def data_home(explicit: Path | None = None) -> Path:
    if explicit:
        return explicit.expanduser().resolve()
    env_home = os.environ.get("CODEX_TRACE_LENS_HOME")
    if env_home:
        return Path(env_home).expanduser().resolve()
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return (base / "codex-trace-lens").resolve()


def runs_dir(home: Path) -> Path:
    env_runs = os.environ.get("CODEX_TRACE_LENS_RUNS_DIR")
    return Path(env_runs).expanduser().resolve() if env_runs else home / "runs"


def normalize_project_filter(values: list[str] | None) -> set[str]:
    projects: set[str] = set()
    env_value = os.environ.get("CODEX_TRACE_LENS_INCLUDE_PROJECTS", "")
    for value in [env_value, *(values or [])]:
        for part in str(value or "").split(","):
            text = part.strip()
            if text:
                projects.add(text.casefold())
    return projects


def viewer_url_from_state(home: Path, preferred_port: int) -> str:
    state = read_state(home)
    return str(state.get("url") or f"http://127.0.0.1:{preferred_port}/")


def project_root() -> Path:
    explicit = os.environ.get("CODEX_TRACE_LENS_REPO")
    if explicit:
        return Path(explicit).expanduser().resolve()
    here = Path(__file__).resolve()
    for parent in [here.parent, *here.parents]:
        if (parent / "scripts" / "serve_codex_trace_ui.py").is_file():
            return parent
    bundled = bundled_resource_root()
    if bundled:
        return bundled
    return here.parents[1]


def bundled_resource_root() -> Path | None:
    for root in metadata_resource_roots():
        if has_trace_lens_resources(root):
            return root
    for base in {Path(sys.prefix), Path(getattr(sys, "base_prefix", sys.prefix))}:
        root = base / DATA_ROOT_NAME
        if has_trace_lens_resources(root):
            return root
    return None


def metadata_resource_roots() -> list[Path]:
    try:
        files = metadata.files(DIST_NAME)
    except metadata.PackageNotFoundError:
        return []
    roots: list[Path] = []
    for item in files or []:
        item_text = str(item).replace("\\", "/")
        if item_text.endswith(f"{DATA_ROOT_NAME}/scripts/serve_codex_trace_ui.py"):
            roots.append(Path(str(item.locate())).resolve().parents[1])
    return roots


def has_trace_lens_resources(root: Path) -> bool:
    viewer = root / "tools" / "codex-trace-viewer"
    return (
        (root / "config" / "role-inference-rules.json").is_file()
        and (root / "scripts" / "serve_codex_trace_ui.py").is_file()
        and (root / "scripts" / "invoke_codex_traced.py").is_file()
        and (viewer / "index.html").is_file()
        and (viewer / "app.js").is_file()
        and (viewer / "styles.css").is_file()
        and (viewer / "timeline-model.js").is_file()
        and (viewer / "viewer-state.js").is_file()
        and (viewer / "viewer-selectors.js").is_file()
        and (viewer / "viewer-render.js").is_file()
        and (viewer / "viewer-model.js").is_file()
        and (viewer / "viewer-timeline.js").is_file()
        and (viewer / "viewer-live.js").is_file()
    )


def script_path(name: str) -> Path:
    path = project_root() / "scripts" / name
    if not path.is_file():
        raise RuntimeError(
            f"Trace Lens script not found: {path}. Reinstall codex-trace-lens or set CODEX_TRACE_LENS_REPO to the source checkout."
        )
    return path


def read_state(home: Path) -> dict:
    try:
        payload = json.loads((home / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def write_state(home: Path, payload: dict) -> None:
    home.mkdir(parents=True, exist_ok=True)
    (home / STATE_FILE).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def fetch_health(url: str, timeout: float = 1.0) -> dict | None:
    try:
        request = Request(url.rstrip("/") + "/api/health", headers={"Host": "127.0.0.1"})
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, URLError, TimeoutError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def is_trace_lens_server(health: dict | None) -> bool:
    return bool(health and health.get("server") == "codex-trace-lens")


def is_compatible_trace_server(health: dict | None, runs: Path, project_filter: set[str] | None = None) -> bool:
    if not is_trace_lens_server(health):
        return False
    try:
        same_runs = Path(str(health.get("logsDir", ""))).resolve() == runs.resolve()
    except OSError:
        return False
    current_filter = {str(value).casefold() for value in health.get("projectFilter", []) if str(value).strip()}
    return same_runs and current_filter == set(project_filter or set())


def newest_new_trace_source(runs: Path, before_sources: set[str]) -> str:
    candidates = [
        path
        for path in runs.glob("codex-run-*.jsonl")
        if path.name not in before_sources and path.is_file()
    ]
    if not candidates:
        candidates = [path for path in runs.glob("codex-run-*.jsonl") if path.is_file()]
    if not candidates:
        return ""
    candidates.sort(key=lambda path: path.stat().st_mtime_ns, reverse=True)
    return candidates[0].name


def first_available_port(start: int) -> int:
    for port in range(start, start + 100):
        if is_port_available(port):
            return port
    raise RuntimeError(f"No available localhost port in range {start}-{start + 99}")


def is_port_available(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.2)
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def terminate_process(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False
