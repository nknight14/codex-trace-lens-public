"""Render a self-contained Codex Trace Viewer HTML snapshot from JSONL traces."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tomllib
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

from codex_trace_lens import thresholds
from codex_trace_lens.source_paths import expand_globbed_paths


DIST_NAME = "codex-trace-lens"


def resource_root() -> Path:
    source_root = Path(__file__).resolve().parents[1]
    if (source_root / "tools" / "codex-trace-viewer" / "index.html").is_file():
        return source_root
    try:
        distribution = metadata.distribution(DIST_NAME)
        for file in metadata.files(DIST_NAME) or []:
            if file.as_posix().endswith("codex_trace_lens_data/tools/codex-trace-viewer/index.html"):
                return Path(distribution.locate_file(file)).parents[2]
    except metadata.PackageNotFoundError:
        pass
    return source_root


ROOT = resource_root()
VIEWER_DIR = ROOT / "tools" / "codex-trace-viewer"
VIEWER_VERSION = "0.3.0"
PARSER_VERSION = "collab-v2"
DEFAULT_MAX_RUNS = 20
ROLE_RULES_PATH = ROOT / "config" / "role-inference-rules.json"


def viewer_asset_paths() -> list[Path]:
    return [
        VIEWER_DIR / "index.html",
        VIEWER_DIR / "styles.css",
        *viewer_script_paths(),
    ]


def viewer_script_paths() -> list[Path]:
    return [
        VIEWER_DIR / "viewer-config.js",
        VIEWER_DIR / "timeline-model.js",
        VIEWER_DIR / "viewer-state.js",
        VIEWER_DIR / "viewer-selectors.js",
        VIEWER_DIR / "viewer-render.js",
        VIEWER_DIR / "viewer-model.js",
        VIEWER_DIR / "viewer-timeline.js",
        VIEWER_DIR / "viewer-live.js",
        VIEWER_DIR / "app.js",
    ]


def load_events(path: Path) -> list[dict]:
    events: list[dict] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            raw = line.strip()
            if not raw:
                continue
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as exc:
                events.append({"type": "parse_error", "line_number": line_number, "error": str(exc)})
                continue
            if isinstance(parsed, dict):
                parsed.setdefault("_line_number", line_number)
                events.append(parsed)
            else:
                events.append(
                    {
                        "type": "non_object_json",
                        "line_number": line_number,
                        "value_type": type(parsed).__name__,
                    }
                )
    return events


def friendly_label(source: Path) -> str:
    text = source.stem.replace("-", " ").replace("_", " ").strip()
    return " ".join(part.capitalize() for part in text.split()) or "Session"


def load_agent_profiles(home: Path | None = None, root: Path | None = None) -> dict[str, dict[str, str]]:
    home_dir = home if home is not None else Path.home()
    root_dir = root if root is not None else ROOT
    profiles: dict[str, dict[str, str]] = {}
    main_profile: dict[str, str] = {}
    for config_path in [home_dir / ".codex" / "config.toml", root_dir / ".codex" / "config.toml"]:
        data = load_toml(config_path)
        model = data.get("model") if isinstance(data, dict) else None
        reasoning = data.get("model_reasoning_effort") if isinstance(data, dict) else None
        if model or reasoning:
            if model:
                main_profile["model"] = str(model)
            if reasoning:
                main_profile["reasoning"] = str(reasoning)
            main_profile["source"] = "config"
    if main_profile:
        profiles["main"] = {
            "model": main_profile.get("model", ""),
            "reasoning": main_profile.get("reasoning", ""),
            "source": main_profile.get("source", "config"),
        }
    for agents_dir in [home_dir / ".codex" / "agents", root_dir / ".codex" / "agents"]:
        if not agents_dir.is_dir():
            continue
        for path in sorted(agents_dir.glob("*.toml")):
            data = load_toml(path)
            if not isinstance(data, dict):
                continue
            name = str(data.get("name") or path.stem)
            profiles[name] = {
                "model": str(data.get("model") or ""),
                "reasoning": str(data.get("model_reasoning_effort") or data.get("reasoning_effort") or ""),
                "source": "config",
            }
    return profiles


def load_toml(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def default_viewer_meta(
    live: bool = False,
    refresh_seconds: float = 4.0,
    run_count: int = 0,
    total_run_count: int | None = None,
    run_limit: int = DEFAULT_MAX_RUNS,
    truncated_run_count: int = 0,
    live_endpoint: str = "",
) -> dict:
    meta = {
        "live": live,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "refreshIntervalMs": max(1000, int(refresh_seconds * 1000)),
        "runCount": run_count,
        "totalRunCount": run_count if total_run_count is None else total_run_count,
        "runLimit": run_limit,
        "truncatedRunCount": truncated_run_count,
        "thresholds": thresholds.viewer_thresholds(),
        "roleInference": load_role_inference_config(),
        "viewerVersion": VIEWER_VERSION,
        "parserVersion": PARSER_VERSION,
    }
    if live_endpoint:
        meta["liveEndpoint"] = live_endpoint
    return meta


def build_html_for_runs(
    runs: list[dict],
    agent_profiles: dict[str, dict[str, str]] | None = None,
    viewer_meta: dict | None = None,
) -> str:
    index_path = VIEWER_DIR / "index.html"
    styles_path = VIEWER_DIR / "styles.css"
    index_html = index_path.read_text(encoding="utf-8")
    styles = styles_path.read_text(encoding="utf-8")
    app_js = "\n".join(path.read_text(encoding="utf-8") for path in viewer_script_paths())
    profiles = agent_profiles if agent_profiles is not None else load_agent_profiles()
    meta = dict(viewer_meta if viewer_meta is not None else default_viewer_meta(run_count=len(runs)))
    meta.setdefault("viewerVersion", VIEWER_VERSION)
    meta.setdefault("parserVersion", PARSER_VERSION)
    meta.setdefault("thresholds", thresholds.viewer_thresholds())
    meta.setdefault("roleInference", load_role_inference_config())
    meta.setdefault("assetHash", viewer_asset_hash(index_html, styles, app_js))
    if len(runs) == 1:
        embedded_payload = {**runs[0], "agentProfiles": profiles}
    else:
        embedded_payload = {"runs": runs, "agentProfiles": profiles}
    embedded = script_safe_json(embedded_payload)
    meta_json = script_safe_json(meta)
    html = index_html.replace(
        '<link rel="stylesheet" href="./styles.css" />',
        f"<style>\n{styles}\n</style>",
    )
    inline_app = (
        f"<script>window.__TRACE_VIEWER_META__ = {meta_json};</script>\n"
        f"<script>window.__TRACE_VIEWER_EMBEDDED__ = {embedded};</script>\n"
        f"<script>\n{app_js}\n</script>"
    )
    script_paths = viewer_script_paths()
    for script_path in script_paths[:-1]:
        html = html.replace(f'    <script src="./{script_path.name}"></script>\n', "")
        html = html.replace(f'<script src="./{script_path.name}"></script>\n', "")
        html = html.replace(f'    <script src="./{script_path.name}"></script>', "")
        html = html.replace(f'<script src="./{script_path.name}"></script>', "")
    app_script = script_paths[-1]
    html = html.replace(f'    <script src="./{app_script.name}"></script>', inline_app)
    html = html.replace(f'<script src="./{app_script.name}"></script>', inline_app)
    return html


def script_safe_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")


def viewer_asset_hash(*parts: str) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(part.encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()[:12]


def load_role_inference_config() -> dict:
    try:
        data = json.loads(ROLE_RULES_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def build_html(events: list[dict], source: Path) -> str:
    return build_html_for_runs(
        [
            {
                "name": source.stem,
                "label": friendly_label(source),
                "source": source.name,
                "events": events,
            }
        ]
    )


def expand_sources(paths: list[Path]) -> list[Path]:
    return expand_globbed_paths(paths, sort_matches=sort_sources)


def sort_sources(paths: list[Path]) -> list[Path]:
    def sort_key(path: Path) -> tuple[int, str]:
        try:
            return (-path.stat().st_mtime_ns, path.name)
        except OSError:
            return (0, path.name)

    return sorted(paths, key=sort_key)


def limit_runs(runs: list, max_runs: int) -> tuple[list, int]:
    if max_runs <= 0:
        return runs, 0
    limited = runs[:max_runs]
    return limited, max(0, len(runs) - len(limited))


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jsonl", type=Path, nargs="+", help="Path(s) to codex exec --json JSONL files.")
    parser.add_argument("-o", "--output", type=Path, required=True, help="Output self-contained HTML path.")
    parser.add_argument("--live", action="store_true", help="Mark the HTML as a live fixed entry that auto-refreshes when regenerated.")
    parser.add_argument("--refresh-seconds", type=float, default=4.0, help="Live page polling interval in seconds.")
    parser.add_argument("--live-endpoint", default="", help="Optional EventSource endpoint for localhost live refresh.")
    parser.add_argument("--max-runs", type=int, default=DEFAULT_MAX_RUNS, help="Maximum newest runs to embed. Use 0 for unlimited.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    sources = expand_sources(args.jsonl)
    all_runs = [
        {
            "name": path.stem,
            "label": friendly_label(path),
            "source": path.name,
            "events": load_events(path),
        }
        for path in sources
    ]
    runs, truncated = limit_runs(all_runs, args.max_runs)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    meta = default_viewer_meta(
        live=args.live,
        refresh_seconds=args.refresh_seconds,
        run_count=len(runs),
        total_run_count=len(all_runs),
        run_limit=args.max_runs,
        truncated_run_count=truncated,
        live_endpoint=args.live_endpoint,
    )
    args.output.write_text(build_html_for_runs(runs, viewer_meta=meta), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
