"""Smoke test Codex Trace Viewer in a real browser.

The script renders sanitized trace fixtures into a temporary viewer, opens the
page with Playwright, and verifies the UI behaviors that parser-only tests
cannot cover: first render, comparison export, trend JSON import, console
health, and a mobile reload.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import compare_codex_trace_performance as comparison  # noqa: E402
import render_codex_trace_ui as renderer  # noqa: E402
import summarize_codex_trace_trends as trends  # noqa: E402
import validate_codex_trace_contracts as contracts  # noqa: E402


COMPARISON_SCHEMA = "codex.trace.performance.compare.v1"
TRENDS_SCHEMA = "codex.trace.performance.trends.v1"


class SmokeUnavailable(RuntimeError):
    """Raised when the local environment cannot launch the browser smoke."""


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--node", type=Path, help="Explicit node executable. Defaults to PATH or Codex bundled Node.")
    parser.add_argument(
        "--node-modules",
        type=Path,
        action="append",
        default=[],
        help="Node module directory containing Playwright. Can be supplied multiple times.",
    )
    parser.add_argument("--browser-executable", type=Path, help="Explicit Chrome/Edge executable path.")
    parser.add_argument("--artifacts-dir", type=Path, help="Directory for generated smoke artifacts. Defaults to a temp directory.")
    parser.add_argument("--keep-artifacts", action="store_true", help="Keep temporary smoke artifacts after success.")
    parser.add_argument("--headed", action="store_true", help="Run the browser visibly.")
    parser.add_argument("--timeout-seconds", type=float, default=60.0, help="Overall Node smoke timeout in seconds.")
    parser.add_argument(
        "--skip-if-unavailable",
        action="store_true",
        help="Exit 0 when Node, Playwright, or a launchable browser is unavailable.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    try:
        return run_smoke(args)
    except SmokeUnavailable as exc:
        if args.skip_if_unavailable:
            print(f"browser smoke skipped: {exc}", flush=True)
            return 0
        print(f"browser smoke unavailable: {exc}", file=sys.stderr, flush=True)
        return 2
    except RuntimeError as exc:
        print(f"browser smoke failed: {exc}", file=sys.stderr, flush=True)
        return 1


def run_smoke(args: argparse.Namespace) -> int:
    node = find_node(args.node)
    node_paths = playwright_node_paths(args.node_modules)
    probe_playwright(node, node_paths)
    browser_executable = find_browser_executable(args.browser_executable)

    if args.artifacts_dir:
        artifacts_dir = args.artifacts_dir.resolve()
        artifacts_dir.mkdir(parents=True, exist_ok=True)
        temp_manager: tempfile.TemporaryDirectory[str] | None = None
    else:
        if args.keep_artifacts:
            temp_manager = None
            artifacts_dir = Path(tempfile.mkdtemp(prefix="codex-trace-lens-browser-smoke-"))
        else:
            temp_manager = tempfile.TemporaryDirectory(prefix="codex-trace-lens-browser-smoke-")
            artifacts_dir = Path(temp_manager.name)

    try:
        assets = build_smoke_assets(artifacts_dir)
        node_script = artifacts_dir / "browser-smoke.js"
        node_script.write_text(browser_smoke_js(), encoding="utf-8")
        payload = {
            "htmlPath": str(assets["html"]),
            "trendsPath": str(assets["trends"]),
            "exportPath": str(artifacts_dir / "comparison-export.browser.json"),
            "desktopScreenshot": str(artifacts_dir / "smoke-desktop.png"),
            "diagnosticsScreenshot": str(artifacts_dir / "smoke-diagnostics.png"),
            "delegationScreenshot": str(artifacts_dir / "smoke-delegation.png"),
            "mobileScreenshot": str(artifacts_dir / "smoke-mobile.png"),
            "browserExecutable": str(browser_executable) if browser_executable else "",
            "headed": bool(args.headed),
        }
        env = node_env(node_paths)
        completed = subprocess.run(
            [str(node), str(node_script), json.dumps(payload, ensure_ascii=False)],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(5, args.timeout_seconds),
        )
        if completed.returncode != 0:
            message = compact_process_failure(completed)
            if args.skip_if_unavailable and looks_like_browser_unavailable(message):
                print(f"browser smoke skipped: {message}", flush=True)
                return 0
            raise RuntimeError(message)

        result = json.loads(completed.stdout)
        validate_exported_comparison(Path(result["exportPath"]))
        print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
        return 0
    finally:
        if args.artifacts_dir is None and args.keep_artifacts:
            print(f"browser smoke artifacts kept: {artifacts_dir}", flush=True)
        if temp_manager is not None:
            temp_manager.cleanup()


def find_node(explicit: Path | None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(explicit)
    env_node = os.environ.get("CODEX_TRACE_NODE") or os.environ.get("NODE_EXE")
    if env_node:
        candidates.append(Path(env_node))
    path_node = shutil.which("node")
    if path_node:
        candidates.append(Path(path_node))
    # Codex desktop/runtime fallback; external users should prefer PATH, --node,
    # or CODEX_TRACE_NODE so the smoke does not depend on a personal cache path.
    candidates.append(Path.home() / ".cache" / "codex-runtimes" / "codex-primary-runtime" / "dependencies" / "node" / "bin" / "node.exe")
    candidates.append(Path.home() / ".cache" / "codex-runtimes" / "codex-primary-runtime" / "dependencies" / "node" / "bin" / "node")

    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise SmokeUnavailable("Node.js was not found. Set --node or CODEX_TRACE_NODE.")


def playwright_node_paths(explicit_dirs: list[Path]) -> list[Path]:
    candidates: list[Path] = []
    for value in os.environ.get("CODEX_TRACE_NODE_MODULES", "").split(os.pathsep):
        if value:
            candidates.append(Path(value))
    for value in os.environ.get("PLAYWRIGHT_NODE_MODULES", "").split(os.pathsep):
        if value:
            candidates.append(Path(value))
    candidates.extend(explicit_dirs)
    candidates.append(ROOT / "node_modules")
    # Codex bundled Playwright fallback; CODEX_TRACE_NODE_MODULES or
    # PLAYWRIGHT_NODE_MODULES should be used for portable local setups.
    candidates.append(Path.home() / ".cache" / "codex-runtimes" / "codex-primary-runtime" / "dependencies" / "node" / "node_modules")

    resolved: list[Path] = []
    seen: set[Path] = set()
    for candidate in candidates:
        if not candidate:
            continue
        for path in [candidate, candidate / ".pnpm" / "node_modules"]:
            try:
                current = path.resolve()
            except OSError:
                continue
            if current.is_dir() and current not in seen:
                seen.add(current)
                resolved.append(current)
    return resolved


def node_env(node_paths: list[Path]) -> dict[str, str]:
    env = os.environ.copy()
    existing = [entry for entry in env.get("NODE_PATH", "").split(os.pathsep) if entry]
    env["NODE_PATH"] = os.pathsep.join([str(path) for path in node_paths] + existing)
    return env


def probe_playwright(node: Path, node_paths: list[Path]) -> None:
    if not node_paths:
        raise SmokeUnavailable("No node_modules directory was found for Playwright.")
    probe = "require('module').Module._initPaths(); const pw=require('playwright'); console.log(typeof pw.chromium.launch);"
    completed = subprocess.run(
        [str(node), "-e", probe],
        cwd=ROOT,
        env=node_env(node_paths),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
    )
    if completed.returncode != 0 or "function" not in completed.stdout:
        raise SmokeUnavailable(compact_process_failure(completed))


def find_browser_executable(explicit: Path | None) -> Path | None:
    candidates: list[Path] = []
    if explicit:
        candidates.append(explicit)
    for key in ["PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH", "CHROME_PATH", "EDGE_PATH"]:
        value = os.environ.get(key)
        if value:
            candidates.append(Path(value))
    candidates.extend(
        [
            Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
            Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
            Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
            Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
            Path("/usr/bin/google-chrome"),
            Path("/usr/bin/google-chrome-stable"),
            Path("/usr/bin/chromium"),
            Path("/usr/bin/chromium-browser"),
            Path("/snap/bin/chromium"),
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
        ]
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return None


def build_smoke_assets(artifacts_dir: Path) -> dict[str, Path]:
    demo = ROOT / "examples" / "demo-subagent-run.jsonl"
    threshold_live = artifacts_dir / "threshold-live-run.jsonl"
    write_threshold_live_trace(threshold_live)
    in_progress = ROOT / "examples" / "fixtures" / "in-progress-run.jsonl"
    malformed = ROOT / "examples" / "fixtures" / "malformed-partial-run.jsonl"
    sources = [demo, threshold_live, in_progress, malformed]
    html_path = artifacts_dir / "browser-smoke.html"
    comparison_one_path = artifacts_dir / "comparison-one.json"
    comparison_two_path = artifacts_dir / "comparison-two.json"
    trends_path = artifacts_dir / "trends.json"

    runs = [
        {
            "name": source.stem,
            "label": renderer.friendly_label(source),
            "source": source.name,
            "events": renderer.load_events(source),
        }
        for source in sources
    ]
    meta = renderer.default_viewer_meta(run_count=len(runs))
    meta["smokeTest"] = True
    html_path.write_text(renderer.build_html_for_runs(runs, viewer_meta=meta), encoding="utf-8")

    comparison_one = comparison.compare([demo])
    comparison_two = comparison.compare([demo, in_progress])
    contracts.validate_payload(comparison_one)
    contracts.validate_payload(comparison_two)
    comparison_one_path.write_text(json.dumps(comparison_one, ensure_ascii=False, indent=2), encoding="utf-8")
    comparison_two_path.write_text(json.dumps(comparison_two, ensure_ascii=False, indent=2), encoding="utf-8")

    trend_payload = trends.build_trends([comparison_one_path, comparison_two_path])
    contracts.validate_payload(trend_payload)
    trends_path.write_text(json.dumps(trend_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"html": html_path, "trends": trends_path}


def write_threshold_live_trace(path: Path) -> None:
    last_update = datetime.now(timezone.utc) - timedelta(minutes=3)
    start = last_update - timedelta(minutes=3)
    events = [
        {"type": "thread.started", "thread_id": "main", "_captured_at": start.isoformat().replace("+00:00", "Z")},
        {"type": "turn.started", "_captured_at": (start + timedelta(seconds=2)).isoformat().replace("+00:00", "Z")},
        {
            "type": "item.completed",
            "_captured_at": last_update.isoformat().replace("+00:00", "Z"),
            "item": {"type": "agent_message", "text": "Still running; threshold smoke fixture.", "status": "completed"},
        },
    ]
    path.write_text("\n".join(json.dumps(event, ensure_ascii=False) for event in events) + "\n", encoding="utf-8")


def validate_exported_comparison(path: Path) -> None:
    payload = json.loads(path.read_text(encoding="utf-8"))
    contracts.validate_payload(payload)
    if payload.get("schema_version") != COMPARISON_SCHEMA:
        raise RuntimeError(f"unexpected exported schema: {payload.get('schema_version')!r}")
    if payload.get("run_count", 0) < 2:
        raise RuntimeError(f"expected at least two exported rows, got {payload.get('run_count')!r}")


def compact_process_failure(completed: subprocess.CompletedProcess[str]) -> str:
    text = "\n".join(part.strip() for part in [completed.stdout, completed.stderr] if part.strip())
    lines = [line for line in text.splitlines() if line.strip()]
    suffix = "\n".join(lines[-20:])
    return f"exit {completed.returncode}: {suffix}" if suffix else f"exit {completed.returncode}"


def looks_like_browser_unavailable(message: str) -> bool:
    needles = [
        "Executable doesn't exist",
        "browserType.launch",
        "Failed to launch",
        "Playwright was just installed or updated",
    ]
    return any(needle in message for needle in needles)


def browser_smoke_js() -> str:
    return textwrap.dedent(
        r"""
        const fs = require("node:fs");
        const path = require("node:path");
        const { pathToFileURL } = require("node:url");
        require("module").Module._initPaths();
        const { chromium } = require("playwright");

        function assert(condition, message) {
          if (!condition) throw new Error(message);
        }

        async function visibleText(locator) {
          return (await locator.innerText()).replace(/\s+/g, " ").trim();
        }

        async function hidden(page, selector) {
          return await page.locator(selector).evaluate((element) => element.hidden);
        }

        async function waitForRender(page) {
          await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
        }

        async function main() {
          const config = JSON.parse(process.argv[2]);
          const launchOptions = {
            headless: !config.headed,
            args: ["--disable-gpu", "--no-first-run", "--no-default-browser-check"],
          };
          if (config.browserExecutable) launchOptions.executablePath = config.browserExecutable;
          const browser = await chromium.launch(launchOptions);
          const context = await browser.newContext({ acceptDownloads: true, viewport: { width: 1440, height: 1000 } });
          const page = await context.newPage();
          const consoleMessages = [];
          page.on("console", (message) => {
            if (["error", "warning"].includes(message.type())) {
              consoleMessages.push({ type: message.type(), text: message.text() });
            }
          });
          page.on("pageerror", (error) => {
            consoleMessages.push({ type: "pageerror", text: error.message });
          });

          const checks = {};
          await page.goto(pathToFileURL(config.htmlPath).href, { waitUntil: "domcontentloaded" });
          await page.waitForSelector("#metricPanel", { state: "visible" });
          checks.title = await page.title();
          assert(checks.title === "Codex Trace Viewer", `unexpected title: ${checks.title}`);

          const bodyText = await visibleText(page.locator("body"));
          assert(bodyText.includes("Codex Trace Viewer"), "brand text missing");
          assert(bodyText.includes("Execution Timeline"), "timeline section missing");
          assert(bodyText.includes("Agent Runtime"), "runtime section missing");
          assert(bodyText.includes("Delegation Map"), "delegation map section missing");

          const metricText = await visibleText(page.locator("#metricPanel"));
          assert(metricText.includes("Token Use"), "token metric missing");
          const comparisonHidden = await page.locator("#comparisonPanel").evaluate((element) => element.hidden);
          assert(!comparisonHidden, "comparison panel should be visible for multiple runs");
          checks.comparisonRows = await page.locator(".comparison-row").count();
          assert(checks.comparisonRows >= 2, `expected comparison rows, got ${checks.comparisonRows}`);
          const thresholdRun = page.locator(".run-card").filter({ hasText: "Threshold Live Run" });
          const thresholdBefore = await visibleText(thresholdRun);
          assert(thresholdBefore.includes("Stale"), `threshold fixture should start stale: ${thresholdBefore}`);
          await page.locator("#staleThresholdControl").selectOption("900000");
          await waitForRender(page);
          const thresholdAfter = await visibleText(thresholdRun);
          checks.thresholdControl = thresholdAfter.includes("Running") ? "Running" : thresholdAfter;
          assert(thresholdAfter.includes("Running"), `threshold fixture should become running: ${thresholdAfter}`);
          await page.locator("#comparisonStateFilter").selectOption("flagged");
          await waitForRender(page);
          checks.flaggedComparisonRows = await page.locator(".comparison-row").count();
          assert(checks.flaggedComparisonRows > 0, "flagged comparison filter should show rows");
          assert(checks.flaggedComparisonRows < checks.comparisonRows, "flagged filter should narrow comparison rows");
          const flaggedSubtitle = await visibleText(page.locator("#comparisonSubtitle"));
          assert(flaggedSubtitle.includes("Flagged"), `flagged subtitle missing: ${flaggedSubtitle}`);
          await page.locator(".comparison-row").first().click();
          await waitForRender(page);
          const diagnosticsText = await visibleText(page.locator("#inspectorBody"));
          checks.runDiagnostics = diagnosticsText.includes("Run Diagnostics") && diagnosticsText.includes("Usage pending");
          assert(checks.runDiagnostics, `run diagnostics missing: ${diagnosticsText}`);
          const jumpButton = page.locator(".diagnostic-jump").first();
          checks.diagnosticJumpButtons = await jumpButton.count();
          if (checks.diagnosticJumpButtons > 0) {
            await jumpButton.click();
            await waitForRender(page);
            checks.diagnosticJump = await page.locator(".span-bar.selected, #eventTableBody tr.selected-row").count();
            checks.diagnosticRawEventsVisible = !(await hidden(page, "#distributionPanel"));
            assert(checks.diagnosticJump > 0 && checks.diagnosticRawEventsVisible, "diagnostic jump did not select raw event evidence");
          } else {
            checks.diagnosticJump = 0;
          }
          await page.locator("#inspectorBody").scrollIntoViewIfNeeded();
          await page.screenshot({ path: config.diagnosticsScreenshot, fullPage: false });
          await page.locator("#comparisonStateFilter").selectOption("all");
          await waitForRender(page);
          await page.locator(".comparison-row").filter({ hasText: "Demo Subagent Run" }).first().click();
          await waitForRender(page);
          await page.locator("#viewPresetControl").selectOption("live");
          await waitForRender(page);
          checks.livePreset = {
            performanceHidden: await hidden(page, "#performancePanel"),
            distributionHidden: await hidden(page, "#distributionPanel"),
            timelineHidden: await hidden(page, "#timelinePanel"),
          };
          assert(checks.livePreset.performanceHidden, "live preset should hide performance panel");
          assert(checks.livePreset.distributionHidden, "live preset should hide distribution panel");
          assert(!checks.livePreset.timelineHidden, "live preset should keep timeline visible");
          await page.locator("#viewPresetControl").selectOption("performance");
          await waitForRender(page);
          checks.performancePreset = {
            performanceHidden: await hidden(page, "#performancePanel"),
            timelineHidden: await hidden(page, "#timelinePanel"),
            distributionHidden: await hidden(page, "#distributionPanel"),
          };
          assert(!checks.performancePreset.performanceHidden, "performance preset should show performance panel");
          assert(checks.performancePreset.timelineHidden, "performance preset should hide timeline panel");
          assert(checks.performancePreset.distributionHidden, "performance preset should hide distribution panel");
          const performanceText = await visibleText(page.locator("#performancePanel"));
          checks.subagentSplit = performanceText.toLowerCase().includes("run ");
          assert(checks.subagentSplit, "subagent run split missing from performance panel");
          await page.locator("#viewPresetControl").selectOption("review");
          await waitForRender(page);
          assert(!(await hidden(page, "#timelinePanel")), "review preset should restore timeline panel");
          checks.spanBars = await page.locator(".span-bar").count();
          assert(checks.spanBars > 0, "execution timeline did not render duration bars");
          const spansText = await visibleText(page.locator("#timelinePanel"));
          assert(spansText.includes("bar"), "execution timeline subtitle missing");
          await page.locator("#rawEventsButton").click();
          await waitForRender(page);
          checks.rawEventsVisible = !(await hidden(page, "#distributionPanel"));
          assert(checks.rawEventsVisible, "raw events button did not reveal event evidence");
          checks.delegationCards = await page.locator(".delegation-card").count();
          assert(checks.delegationCards >= 3, `expected delegation cards, got ${checks.delegationCards}`);
          await page.locator("#delegationPanel").scrollIntoViewIfNeeded();
          const delegationText = await visibleText(page.locator("#delegationPanel"));
          assert(delegationText.includes("Main"), "delegation origin missing");
          assert(delegationText.includes("Explorer"), "delegation explorer card missing");
          await page.screenshot({ path: config.delegationScreenshot, fullPage: false });

          const nodesBeforeSearch = await page.locator(".span-bar").count();
          await page.locator("#searchInput").fill("agent");
          await waitForRender(page);
          checks.nodesAfterSearch = await page.locator(".span-bar").count();
          assert(checks.nodesAfterSearch > 0, "search removed every execution bar");
          assert(checks.nodesAfterSearch <= nodesBeforeSearch, "search should not increase execution bars");
          await page.locator("#searchInput").fill("");

          const downloadPromise = page.waitForEvent("download");
          await page.locator("#comparisonExportButton").click();
          const download = await downloadPromise;
          await download.saveAs(config.exportPath);
          const exported = JSON.parse(fs.readFileSync(config.exportPath, "utf8"));
          checks.exportSchema = exported.schema_version;
          checks.exportedRows = exported.run_count;
          checks.exportedFlaggedRows = exported.totals && exported.totals.flagged_runs;
          checks.exportedFlagCodes = exported.totals && exported.totals.flag_counts ? Object.keys(exported.totals.flag_counts).length : 0;
          assert(exported.schema_version === "codex.trace.performance.compare.v1", `bad export schema: ${exported.schema_version}`);
          assert(exported.run_count >= 2, `bad exported row count: ${exported.run_count}`);
          assert(Number.isInteger(exported.totals.flagged_runs), "exported flagged_runs missing");
          assert(exported.totals.flag_counts && typeof exported.totals.flag_counts === "object", "exported flag_counts missing");
          assert(exported.rows.some((row) => Array.isArray(row.flags)), "exported rows should include flags arrays");
          assert(exported.rows.some((row) => Array.isArray(row.flags) && row.flags.length > 0), "expected at least one exported flag");

          await page.locator("#fileInput").setInputFiles(config.trendsPath);
          await page.waitForFunction(() => {
            const panel = document.querySelector("#trendPanel");
            return panel && !panel.hidden && panel.innerText.includes("Performance Trends");
          });
          const trendText = await visibleText(page.locator("#trendPanel"));
          checks.trendVisible = trendText.includes("snapshot");
          assert(checks.trendVisible, "trend snapshot text missing");
          checks.trendFlaggedDelta = trendText.toLowerCase().includes("flagged delta");
          assert(checks.trendFlaggedDelta, "trend flagged delta missing");
          checks.trendTopFlag = trendText.toLowerCase().includes("top flag");
          assert(checks.trendTopFlag, "trend top flag insight missing");
          await page.screenshot({ path: config.desktopScreenshot, fullPage: false });

          await page.setViewportSize({ width: 390, height: 844 });
          await page.reload({ waitUntil: "domcontentloaded" });
          await page.waitForSelector("#metricPanel", { state: "visible" });
          const mobileText = await visibleText(page.locator("body"));
          assert(mobileText.includes("Execution Timeline"), "mobile reload missing timeline");
          await page.screenshot({ path: config.mobileScreenshot, fullPage: false });

          await browser.close();
          const relevantConsole = consoleMessages.filter((entry) => !/favicon/i.test(entry.text));
          assert(relevantConsole.length === 0, `console errors/warnings: ${JSON.stringify(relevantConsole)}`);

          process.stdout.write(JSON.stringify({
            ok: true,
            checks,
            exportPath: config.exportPath,
            screenshots: {
              desktop: config.desktopScreenshot,
              diagnostics: config.diagnosticsScreenshot,
              delegation: config.delegationScreenshot,
              mobile: config.mobileScreenshot,
            },
            consoleMessages: relevantConsole.length,
          }, null, 2));
        }

        main().catch((error) => {
          console.error(error && error.stack ? error.stack : String(error));
          process.exit(1);
        });
        """
    ).strip()


if __name__ == "__main__":
    raise SystemExit(main())
