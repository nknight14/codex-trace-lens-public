"""Run the Codex Trace Lens quality gate."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def run(command: list[str]) -> None:
    print("+ " + " ".join(command), flush=True)
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    completed = subprocess.run(
        command,
        cwd=ROOT,
        check=False,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if completed.stdout:
        print(completed.stdout, end="" if completed.stdout.endswith("\n") else "\n")
    completed.check_returncode()


def assert_contains(path: Path, text: str) -> None:
    content = path.read_text(encoding="utf-8")
    if text not in content:
        raise AssertionError(f"{path} does not contain expected text: {text!r}")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--level",
        choices=("quick", "core", "full"),
        default="core",
        help="Gate depth: quick=syntax and focused unit tests, core=default product contracts, full=core plus browser smoke.",
    )
    parser.add_argument(
        "--browser-smoke",
        action="store_true",
        help="Also run the optional Playwright browser smoke for rendered UI flows. Equivalent to --level full.",
    )
    parser.add_argument(
        "--skip-browser-if-unavailable",
        action="store_true",
        help="When combined with --browser-smoke, skip browser smoke if Node, Playwright, or a browser is unavailable.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    level = "full" if args.browser_smoke else args.level
    with tempfile.TemporaryDirectory(prefix="codex-trace-lens-check-") as tmp:
        temp_dir = Path(tmp)
        html_path = temp_dir / "demo.html"
        report_path = temp_dir / "demo-report.md"
        performance_path = temp_dir / "demo-performance.json"
        comparison_path = temp_dir / "demo-comparison.json"
        trends_path = temp_dir / "demo-trends.json"
        scorecard_path = temp_dir / "demo-scorecard.json"
        metrics_bundle_path = temp_dir / "demo-metrics-bundle.json"
        fixture_html_path = temp_dir / "fixture-shapes.html"
        fixture_comparison_path = temp_dir / "fixture-comparison.json"
        demo_jsonl = ROOT / "examples" / "demo-subagent-run.jsonl"
        fixture_paths = sorted((ROOT / "examples" / "fixtures").glob("*.jsonl"))
        planner_artifact_paths = sorted((ROOT / "examples" / "planner-artifacts").glob("*.json"))

        run(["node", "--check", "tools/codex-trace-viewer/viewer-config.js"])
        run(["node", "--check", "tools/codex-trace-viewer/timeline-model.js"])
        run(["node", "--check", "tools/codex-trace-viewer/viewer-state.js"])
        run(["node", "--check", "tools/codex-trace-viewer/viewer-selectors.js"])
        run(["node", "--check", "tools/codex-trace-viewer/viewer-render.js"])
        run(["node", "--check", "tools/codex-trace-viewer/viewer-model.js"])
        run(["node", "--check", "tools/codex-trace-viewer/viewer-timeline.js"])
        run(["node", "--check", "tools/codex-trace-viewer/viewer-live.js"])
        run(["node", "--check", "tools/codex-trace-viewer/app.js"])
        run([sys.executable, "scripts/check_module_boundaries.py"])
        if level == "quick":
            run([sys.executable, "-m", "unittest", "tests.test_trace_viewer_app_js"])
            print("quality gate passed (quick)", flush=True)
            return 0

        run([sys.executable, "-m", "unittest", "discover", "-s", "tests"])
        run([sys.executable, "scripts/check_public_hygiene.py"])
        run([sys.executable, "scripts/invoke_codex_traced.py", "--prompt", "Dry-run capture contract.", "--output-dir", str(temp_dir / "capture"), "--dry-run"])
        run([sys.executable, "scripts/render_codex_trace_ui.py", str(demo_jsonl), "-o", str(html_path)])
        assert_contains(html_path, "Codex Trace Viewer")
        assert_contains(html_path, "Stale 2m")
        assert_contains(html_path, "Performance")
        assert_contains(html_path, "Delegation Map")
        assert_contains(html_path, "Agent spawn")

        run([sys.executable, "scripts/visualize_codex_jsonl.py", str(demo_jsonl), "-o", str(report_path)])
        assert_contains(report_path, "Agent wait reviewer")
        assert_contains(report_path, "```mermaid")

        run([sys.executable, "scripts/analyze_codex_trace_performance.py", str(demo_jsonl), "-o", str(performance_path)])
        run([sys.executable, "scripts/validate_codex_trace_contracts.py", str(performance_path)])
        performance = json.loads(performance_path.read_text(encoding="utf-8"))
        if performance.get("duration_ms") != 72000:
            raise AssertionError(f"unexpected duration_ms: {performance.get('duration_ms')!r}")
        if len(performance.get("subagents", [])) != 3:
            raise AssertionError("demo trace should include 3 subagent spans")
        if not any("run_ms" in span for span in performance.get("subagents", [])):
            raise AssertionError("subagent spans should include run_ms split")

        run(
            [
                sys.executable,
                "scripts/compare_codex_trace_performance.py",
                str(demo_jsonl),
                str(performance_path),
                "-o",
                str(comparison_path),
            ]
        )
        run([sys.executable, "scripts/validate_codex_trace_contracts.py", str(comparison_path)])
        comparison = json.loads(comparison_path.read_text(encoding="utf-8"))
        if comparison.get("schema_version") != "codex.trace.performance.compare.v1":
            raise AssertionError(f"unexpected comparison schema: {comparison.get('schema_version')!r}")
        if comparison.get("run_count") != 2:
            raise AssertionError(f"unexpected comparison run_count: {comparison.get('run_count')!r}")
        if not isinstance((comparison.get("totals") or {}).get("flagged_runs"), int):
            raise AssertionError("comparison totals should include flagged_runs")
        if not isinstance((comparison.get("totals") or {}).get("flag_counts"), dict):
            raise AssertionError("comparison totals should include flag_counts")
        run([sys.executable, "scripts/summarize_codex_trace_trends.py", str(comparison_path), "-o", str(trends_path)])
        run([sys.executable, "scripts/validate_codex_trace_contracts.py", str(trends_path)])
        trends = json.loads(trends_path.read_text(encoding="utf-8"))
        if trends.get("schema_version") != "codex.trace.performance.trends.v1":
            raise AssertionError(f"unexpected trends schema: {trends.get('schema_version')!r}")
        if trends.get("snapshot_count") != 1:
            raise AssertionError(f"unexpected trends snapshot_count: {trends.get('snapshot_count')!r}")
        run([sys.executable, "scripts/build_delegation_scorecard.py", str(comparison_path), "-o", str(scorecard_path)])
        run([sys.executable, "scripts/validate_codex_trace_contracts.py", str(scorecard_path)])
        scorecard = json.loads(scorecard_path.read_text(encoding="utf-8"))
        if scorecard.get("schema_version") != "codex.trace.delegation_scorecard.v1":
            raise AssertionError(f"unexpected scorecard schema: {scorecard.get('schema_version')!r}")
        run([sys.executable, "scripts/build_metrics_bundle.py", str(comparison_path), "-o", str(metrics_bundle_path)])
        run([sys.executable, "scripts/validate_codex_trace_contracts.py", str(metrics_bundle_path)])
        metrics_bundle = json.loads(metrics_bundle_path.read_text(encoding="utf-8"))
        if metrics_bundle.get("schema_version") != "codex.trace.metrics_bundle.v1":
            raise AssertionError(f"unexpected metrics bundle schema: {metrics_bundle.get('schema_version')!r}")
        if metrics_bundle.get("privacy_level") != "aggregate":
            raise AssertionError("metrics bundle must be aggregate privacy level")
        if len(fixture_paths) < 2:
            raise AssertionError("expected at least two fixture trace shapes")
        if len(planner_artifact_paths) < 4:
            raise AssertionError("expected planner artifact examples for matrix calibration")
        run([sys.executable, "scripts/validate_codex_trace_contracts.py", *[str(path) for path in planner_artifact_paths]])
        run([sys.executable, "scripts/render_codex_trace_ui.py", *[str(path) for path in fixture_paths], "-o", str(fixture_html_path)])
        assert_contains(fixture_html_path, "In Progress Run")
        assert_contains(fixture_html_path, "Malformed Partial Run")
        run([sys.executable, "scripts/compare_codex_trace_performance.py", *[str(path) for path in fixture_paths], "-o", str(fixture_comparison_path)])
        run([sys.executable, "scripts/validate_codex_trace_contracts.py", str(fixture_comparison_path)])

    if level == "full":
        browser_command = [sys.executable, "scripts/smoke_codex_trace_viewer_browser.py"]
        if args.skip_browser_if_unavailable:
            browser_command.append("--skip-if-unavailable")
        run(browser_command)

    print(f"quality gate passed ({level})", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
