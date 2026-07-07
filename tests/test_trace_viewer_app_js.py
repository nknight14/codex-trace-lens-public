import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import textwrap
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "serve_codex_trace_ui.py"
sys.path.insert(0, str(ROOT / "scripts"))
SPEC = importlib.util.spec_from_file_location("serve_codex_trace_ui", SCRIPT)
server = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(server)
APP_SOURCE_PATHS = [
    ROOT / "tools" / "codex-trace-viewer" / "viewer-config.js",
    ROOT / "tools" / "codex-trace-viewer" / "timeline-model.js",
    ROOT / "tools" / "codex-trace-viewer" / "viewer-state.js",
    ROOT / "tools" / "codex-trace-viewer" / "viewer-selectors.js",
    ROOT / "tools" / "codex-trace-viewer" / "viewer-render.js",
    ROOT / "tools" / "codex-trace-viewer" / "viewer-model.js",
    ROOT / "tools" / "codex-trace-viewer" / "viewer-timeline.js",
    ROOT / "tools" / "codex-trace-viewer" / "viewer-live.js",
    ROOT / "tools" / "codex-trace-viewer" / "app.js",
]


def write_test_app_bundle() -> pathlib.Path:
    path = pathlib.Path(tempfile.gettempdir()) / "codex-trace-viewer-test-app.js"
    path.write_text("\n".join(source.read_text(encoding="utf-8") for source in APP_SOURCE_PATHS), encoding="utf-8")
    return path


APP_JS = write_test_app_bundle()
CONCURRENT_DUAL = ROOT / "examples" / "fixtures" / "concurrent-dual-explorer.jsonl"


class TraceViewerAppJsTests(unittest.TestCase):
    def test_viewer_model_comparison_sort_contract_is_directly_testable(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const modelPath = process.argv[1];
            const modelCode = fs.readFileSync(modelPath, "utf8");
            const context = { window: {} };
            context.window.window = context.window;
            vm.runInNewContext(modelCode, context, { filename: modelPath });
            const model = context.window.TraceViewerModel;
            const rows = [
              { label: "Slow", durationMs: 900, tokens: 100, subagentCount: 2, commandCount: 1, lifecycleState: "completed", flags: [] },
              { label: "Fast", durationMs: 100, tokens: 900, subagentCount: 0, commandCount: 5, lifecycleState: "failed", flags: [{ code: "slow" }] },
            ];
            process.stdout.write(JSON.stringify({
              fallbackSort: model.normalizeComparisonSort({ field: "nope", direction: "asc" }),
              nextLabel: model.nextComparisonSort({ field: "duration", direction: "desc" }, "label"),
              flagged: rows.filter((row) => model.comparisonRowMatchesFilter(row, "flagged")).map((row) => row.label),
              byDuration: rows.slice().sort((a, b) => model.compareComparisonRows(a, b, { field: "duration", direction: "desc" })).map((row) => row.label),
              byLifecycle: rows.slice().sort((a, b) => model.compareComparisonRows(a, b, { field: "lifecycle", direction: "asc" })).map((row) => row.label),
            }));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(ROOT / "tools" / "codex-trace-viewer" / "viewer-model.js")], text=True, encoding="utf-8")
        parsed = json.loads(output)
        self.assertEqual(parsed["fallbackSort"], {"field": "duration", "direction": "asc"})
        self.assertEqual(parsed["nextLabel"], {"field": "label", "direction": "asc"})
        self.assertEqual(parsed["flagged"], ["Fast"])
        self.assertEqual(parsed["byDuration"], ["Slow", "Fast"])
        self.assertEqual(parsed["byLifecycle"], ["Fast", "Slow"])

    def test_viewer_timeline_size_contract_is_directly_testable(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const timelinePath = process.argv[1];
            const timelineCode = fs.readFileSync(timelinePath, "utf8");
            const context = { window: {} };
            context.window.window = context.window;
            vm.runInNewContext(timelineCode, context, { filename: timelinePath });
            const helpers = context.window.TraceViewerTimeline.createTimelineHelpers({
              axisPositions: [10, 30, 50, 70, 90],
              timelineClusterMinEvents: 24,
              timelineClusterGap: 0.018,
              desktopTurnActivityCategory(event) { return event.category || "model"; },
            });
            process.stdout.write(JSON.stringify({
              band: [helpers.timelineBandSizeClass(2.1), helpers.timelineBandSizeClass(6.2), helpers.timelineBandSizeClass(10.5), helpers.timelineBandSizeClass(20)],
              span: [helpers.spanWidthClass({ width: 2 }), helpers.spanWidthClass({ width: 4 }), helpers.spanWidthClass({ width: 8 }), helpers.spanWidthClass({ width: 20 })],
              density: [helpers.spanDensityClass({ densityLevel: 0 }), helpers.spanDensityClass({ densityLevel: 2.6 }), helpers.spanDensityClass({ densityLevel: 99 })],
              axis: helpers.axisPositionForRatio(0.5),
              gaps: [helpers.timelineClusterGap(20, true), helpers.timelineClusterGap(100, true), helpers.timelineEventClusterMaxGapMs({ category: "file" }, 300)],
            }));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(ROOT / "tools" / "codex-trace-viewer" / "viewer-timeline.js")], text=True, encoding="utf-8")
        parsed = json.loads(output)
        self.assertEqual(parsed["band"], ["dot-like", "narrow", "compact-band", ""])
        self.assertEqual(parsed["span"], ["dot-like", "narrow", "compact-band", ""])
        self.assertEqual(parsed["density"], ["", "density-3", "density-5"])
        self.assertEqual(parsed["axis"], 50)
        self.assertEqual(parsed["gaps"], [0.018, 0.016, 180000])

    def test_viewer_live_contract_is_directly_testable(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const livePath = process.argv[1];
            const liveCode = fs.readFileSync(livePath, "utf8");
            const context = { window: {}, URL, Date };
            context.window.window = context.window;
            vm.runInNewContext(liveCode, context, { filename: livePath });
            const live = context.window.TraceViewerLive;
            const pending = new Set(["run-2"]);
            process.stdout.write(JSON.stringify({
              available: live.apiIndexAvailable({ live: true, runsEndpoint: "/runs" }, { protocol: "http:" }),
              fileUnavailable: live.apiIndexAvailable({ live: true, runsEndpoint: "/runs" }, { protocol: "file:" }),
              endpoint: live.endpointUrl("/run/demo", "http://127.0.0.1:8765/viewer/"),
              pending: live.pendingLiveUpdateCountForCurrentView("run-2", pending),
              idle: live.pendingLiveUpdateCountForCurrentView("run-1", pending),
              fresh: live.generatedFreshnessLabel("2026-07-05T10:00:00.000Z", Date.parse("2026-07-05T10:00:02.000Z")),
              title: live.statusTitle("0.3.0", "parser", "2026-07-05T10:00:00Z", "abc123"),
            }));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(ROOT / "tools" / "codex-trace-viewer" / "viewer-live.js")], text=True, encoding="utf-8")
        parsed = json.loads(output)
        self.assertTrue(parsed["available"])
        self.assertFalse(parsed["fileUnavailable"])
        self.assertEqual(parsed["endpoint"], "http://127.0.0.1:8765/run/demo")
        self.assertEqual(parsed["pending"], 1)
        self.assertEqual(parsed["idle"], 0)
        self.assertEqual(parsed["fresh"], "synced just now")
        self.assertEqual(parsed["title"], "Viewer v0.3.0 · Parser parser · Generated 2026-07-05T10:00:00Z · Assets abc123")

    def test_live_status_uses_relative_freshness_not_clock_time(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });
            const api = context.window.TraceViewer;
            process.stdout.write(JSON.stringify({
              recent: api.generatedFreshnessLabel("2026-07-05T10:00:15.000Z", Date.parse("2026-07-05T10:01:00.000Z")),
              stale: api.generatedFreshnessLabel("2026-07-05T09:00:00.000Z", Date.parse("2026-07-05T10:00:00.000Z")),
              fresh: api.generatedFreshnessLabel("2026-07-05T10:00:00.000Z", Date.parse("2026-07-05T10:00:02.000Z")),
            }));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True, encoding="utf-8")
        parsed = json.loads(output)
        self.assertEqual(parsed["recent"], "synced 45s ago")
        self.assertEqual(parsed["stale"], "synced 1h ago")
        self.assertEqual(parsed["fresh"], "synced just now")

    def test_dirty_panel_set_normalizes_full_and_partial_renders(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });
            const api = context.window.TraceViewer;
            function asArray(value) {
              return value ? Array.from(value).sort() : null;
            }
            process.stdout.write(JSON.stringify({
              empty: asArray(api.dirtyPanelSet()),
              all: asArray(api.dirtyPanelSet(["timeline", "all"])),
              partial: asArray(api.dirtyPanelSet(["inspector", "", "timeline", "inspector"])),
            }));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True, encoding="utf-8")
        parsed = json.loads(output)

        self.assertIsNone(parsed["empty"])
        self.assertIsNone(parsed["all"])
        self.assertEqual(parsed["partial"], ["inspector", "timeline"])

    def test_live_index_refresh_uses_scoped_panels_for_same_active_run(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });
            const api = context.window.TraceViewer;
            function asArray(value) {
              return value ? Array.from(value).sort() : null;
            }
            process.stdout.write(JSON.stringify({
              same: asArray(api.dirtyPanelSet(api.liveIndexRenderPanels("run-1", "run-1"))),
              changed: asArray(api.dirtyPanelSet(api.liveIndexRenderPanels("run-1", "run-2"))),
              initial: asArray(api.dirtyPanelSet(api.liveIndexRenderPanels("", "run-1"))),
            }));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True, encoding="utf-8")
        parsed = json.loads(output)
        self.assertEqual(parsed["same"], ["attention", "delegationFit", "metrics", "rolloutSummary", "runs", "sessionComparison"])
        self.assertIsNone(parsed["changed"])
        self.assertIsNone(parsed["initial"])

    def test_live_reading_mode_only_follows_latest_turn_in_live_preset(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });
            const api = context.window.TraceViewer;
            const state = api.__testState;
            const run = {
              id: "run",
              turnSummaries: [
                { number: 1, startMs: 10, endMs: 19, targetIndex: 3 },
                { number: 2, startMs: 20, endMs: 30, targetIndex: 7 },
              ],
            };
            state.viewerMeta = { live: true };
            state.activeRunId = "run";
            state.userSelectedRun = false;
            state.selectedTurnKey = "";
            const auto = api.shouldFollowLiveReading(run);
            state.userSelectedRun = true;
            state.viewPreset = "review";
            const reviewSelectedRun = api.shouldFollowLiveReading(run);
            state.selectedTurnKey = api.turnKey(run.turnSummaries[1]);
            const reviewLatestTurn = api.shouldFollowLiveReading(run);
            state.selectedTurnKey = api.turnKey(run.turnSummaries[0]);
            const reviewOlderTurn = api.shouldFollowLiveReading(run);
            state.viewPreset = "live";
            state.selectedTurnKey = api.turnKey(run.turnSummaries[1]);
            const liveLatest = api.shouldFollowLiveReading(run);
            state.selectedTurnKey = api.turnKey(run.turnSummaries[0]);
            const liveOlder = api.shouldFollowLiveReading(run);
            process.stdout.write(JSON.stringify({ auto, reviewSelectedRun, reviewLatestTurn, reviewOlderTurn, liveLatest, liveOlder }));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True, encoding="utf-8")
        parsed = json.loads(output)
        self.assertTrue(parsed["auto"])
        self.assertFalse(parsed["reviewSelectedRun"])
        self.assertTrue(parsed["reviewLatestTurn"])
        self.assertFalse(parsed["reviewOlderTurn"])
        self.assertTrue(parsed["liveLatest"])
        self.assertFalse(parsed["liveOlder"])

    def test_live_reading_follows_running_turn_by_stable_turn_id(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });
            const api = context.window.TraceViewer;
            const state = api.__testState;
            const previousTurn = { turnId: "turn-live", number: 57, startMs: 1000, endMs: 2000, targetIndex: 20, open: true };
            const refreshedTurn = { turnId: "turn-live", number: 57, startMs: 1000, endMs: 5000, targetIndex: 50, open: true };
            const run = { id: "run", turnSummaries: [refreshedTurn] };
            state.viewerMeta = { live: true };
            state.activeRunId = "run";
            state.userSelectedRun = true;
            state.viewPreset = "live";
            state.selectedTurnKey = api.turnKey(previousTurn);
            const liveFollows = api.shouldFollowLiveReading(run);
            state.viewPreset = "review";
            process.stdout.write(JSON.stringify({
              previousKey: api.turnKey(previousTurn),
              refreshedKey: api.turnKey(refreshedTurn),
              liveFollows,
              reviewFollows: api.shouldFollowLiveReading(run),
            }));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True, encoding="utf-8")
        parsed = json.loads(output)
        self.assertEqual(parsed["previousKey"], "id:turn-live")
        self.assertEqual(parsed["previousKey"], parsed["refreshedKey"])
        self.assertTrue(parsed["liveFollows"])
        self.assertTrue(parsed["reviewFollows"])

    def test_pending_live_updates_are_scoped_to_active_run(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });
            const api = context.window.TraceViewer;
            const state = api.__testState;
            state.pendingLiveRunIds = new Set(["run-a"]);
            state.activeRunId = "run-b";
            const otherActive = api.pendingLiveUpdateCountForCurrentView();
            state.activeRunId = "run-a";
            const matchingActive = api.pendingLiveUpdateCountForCurrentView();
            api.prunePendingLiveUpdates(new Set(["run-b"]));
            const pruned = Array.from(state.pendingLiveRunIds);
            process.stdout.write(JSON.stringify({ otherActive, matchingActive, pruned }));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True, encoding="utf-8")
        parsed = json.loads(output)
        self.assertEqual(parsed["otherActive"], 0)
        self.assertEqual(parsed["matchingActive"], 1)
        self.assertEqual(parsed["pruned"], [])

    def test_assign_lanes_is_shared_for_event_and_span_modes(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });
            const api = context.window.TraceViewer;
            const rows = [
              { _index: 2, _time_ms: 20, _lane_key: "agent:reviewer", _lane_label: "Reviewer", _lane_detail: "gpt-5.4 high" },
              { _index: 1, _time_ms: 10, _lane_key: "agent:main", _lane_label: "Main", _lane_detail: "gpt-5.5 xhigh" },
              { _index: 3, _time_ms: 30, _lane_key: "agent:files", _lane_label: "File changes", _lane_detail: "" },
            ];
            const eventLanes = api.assignLanes(rows, "events");
            const spanLanes = api.assignLanes(rows.map((row) => Object.assign({ startMs: row._time_ms }, row)), "spans");
            process.stdout.write(JSON.stringify({
              eventKeys: eventLanes.map((lane) => lane.key),
              spanKeys: spanLanes.map((lane) => lane.key),
              eventBucket: eventLanes[0].events.length,
              spanBucket: spanLanes[0].bars.length,
            }));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True, encoding="utf-8")
        parsed = json.loads(output)
        self.assertEqual(parsed["eventKeys"], ["agent:main", "agent:reviewer", "agent:files"])
        self.assertEqual(parsed["spanKeys"], parsed["eventKeys"])
        self.assertEqual(parsed["eventBucket"], 1)
        self.assertEqual(parsed["spanBucket"], 1)

    def test_timeline_agent_type_classes_are_fixed_by_role(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });
            const api = context.window.TraceViewer;
            const rows = {
              main: api.timelineAgentClass({ key: "main", label: "Main", detail: "codex" }, { _actor: "main" }, []),
              explorer: api.timelineAgentClass({ key: "thread:exp", label: "Explorer #exp", detail: "subagent" }, { _collab_actor: "explorer" }, []),
              mech: api.timelineAgentClass({ key: "thread:mech", label: "Mech Executor #mech", detail: "subagent" }, { _collab_actor: "mech-executor" }, []),
              reviewer: api.timelineAgentClass({ key: "thread:review", label: "Reviewer #review", detail: "subagent" }, { _collab_actor: "reviewer" }, []),
              tool: api.timelineAgentClass({ key: "tools", label: "Tool calls", detail: "tool" }, { _actor: "shell" }, []),
              file: api.timelineAgentClass({ key: "files", label: "File changes", detail: "file" }, { _actor: "files" }, []),
              spanExplorer: api.spanAgentClass({ key: "thread:exp", label: "Explorer #exp", detail: "subagent" }, { kind: "subagent-run", agentType: "explorer" }),
            };
            process.stdout.write(JSON.stringify(rows));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True, encoding="utf-8")
        parsed = json.loads(output)
        self.assertEqual(parsed["main"], "agent-main")
        self.assertEqual(parsed["explorer"], "agent-explorer")
        self.assertEqual(parsed["mech"], "agent-mech-executor")
        self.assertEqual(parsed["reviewer"], "agent-reviewer")
        self.assertEqual(parsed["tool"], "agent-tool")
        self.assertEqual(parsed["file"], "agent-files")
        self.assertEqual(parsed["spanExplorer"], "agent-explorer")

    def test_timeline_width_classes_hide_text_for_tiny_bands(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });
            const api = context.window.TraceViewer;
            process.stdout.write(JSON.stringify([
              api.timelineBandSizeClass(2.1),
              api.timelineBandSizeClass(6.2),
              api.timelineBandSizeClass(10.5),
              api.timelineBandSizeClass(20),
            ]));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True, encoding="utf-8")
        parsed = json.loads(output)
        self.assertEqual(parsed, ["dot-like", "narrow", "compact-band", ""])

    def test_timeline_legend_counts_agent_types(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const api = context.window.TraceViewer;
            const events = [
              { _index: 0, _actor: "main", item: { type: "agent_message" } },
              { _index: 1, _actor: "main", _collab_actor: "explorer", item: { type: "collab_tool_call", receiver_thread_ids: ["exp"] } },
              { _index: 2, _actor: "tool", item: { type: "command_execution" } },
              { _index: 3, _actor: "files", item: { type: "file_change", path: "tools/app.js" } },
            ];
            process.stdout.write(JSON.stringify({
              items: api.timelineLegendItemsForEvents({}, events),
              validFilter: api.normalizeTimelineAgentFilter("explorer"),
              invalidFilter: api.normalizeTimelineAgentFilter("unknown"),
            }));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True)
        parsed = json.loads(output)

        self.assertEqual(parsed["validFilter"], "explorer")
        self.assertEqual(parsed["invalidFilter"], "all")
        self.assertEqual(
            parsed["items"],
            [
                {"type": "all", "label": "All", "count": 4},
                {"type": "main", "label": "Main", "count": 1},
                {"type": "explorer", "label": "Explorer", "count": 1},
                {"type": "tool", "label": "Tool calls", "count": 1},
                {"type": "files", "label": "File changes", "count": 1},
            ],
        )

    def test_turn_scoped_legend_uses_runtime_models_and_evidence_lanes(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const api = context.window.TraceViewer;
            const start = Date.parse("2026-07-05T08:00:00Z");
            const turn = { startMs: start, endMs: start + 60000 };
            const run = {
              traceMeta: { sourceKind: "codex-session" },
              _turnScoped: true,
              _selectedTurn: turn,
              runtimes: [
                { actor: "main", model: "gpt-5.5", reasoning: "xhigh" },
                { actor: "reviewer", model: "gpt-5.4", reasoning: "high" },
              ],
            };
            const events = [
              { _index: 0, _time_ms: start + 1000, _actor: "main", item: { type: "agent_message" } },
              { _index: 1, _time_ms: start + 2000, _actor: "tool", item: { type: "command_execution" } },
              { _index: 2, _time_ms: start + 3000, _actor: "files", item: { type: "file_change", path: "tools/app.js" } },
              { _index: 3, _time_ms: start + 4000, _actor: "reviewer", item: { type: "agent_message" } },
            ];
            process.stdout.write(JSON.stringify(api.timelineLegendItemsForEvents(run, events)));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True, encoding="utf-8")
        items = json.loads(output)
        labels = [item["label"] for item in items]

        self.assertEqual(items[0]["label"], "All")
        self.assertIn("gpt-5.5 · xhigh", labels)
        self.assertIn("gpt-5.4 · high", labels)
        self.assertIn("Tool calls", labels)
        self.assertIn("File changes", labels)
        self.assertEqual({item["type"] for item in items}, {"all", "main", "reviewer", "tool", "files"})

    def test_selected_turn_runtime_roles_ignore_thread_level_agents(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const api = context.window.TraceViewer;
            const start = Date.parse("2026-07-05T08:00:00Z");
            const mainOnlyRun = {
              events: [
                { _index: 0, _time_ms: start + 1000, _actor: "main", item: { type: "agent_message" } },
                { _index: 1, _time_ms: start + 2000, _actor: "tool", item: { type: "command_execution" } },
                { _index: 2, _time_ms: start + 3000, _actor: "files", item: { type: "file_change", path: "tools/app.js" } },
              ],
            };
            const delegatedRun = {
              events: mainOnlyRun.events.concat([
                {
                  _index: 3,
                  _time_ms: start + 4000,
                  _actor: "main",
                  _collab_actor: "reviewer",
                  item: { type: "collab_tool_call", tool: "spawn_agent", receiver_thread_ids: ["rev"] },
                },
              ]),
            };
            process.stdout.write(JSON.stringify({
              mainOnly: api.selectedTurnRuntimeAgentTypes(mainOnlyRun),
              delegated: api.selectedTurnRuntimeAgentTypes(delegatedRun),
              mainOnlyDelegation: api.summarizeDelegation(mainOnlyRun, { scope: "turn" }).subtitle,
              delegatedDelegation: api.summarizeDelegation(delegatedRun, { scope: "turn" }).subtitle,
            }));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True, encoding="utf-8")
        parsed = json.loads(output)

        self.assertEqual(parsed["mainOnly"], ["main"])
        self.assertEqual(parsed["delegated"], ["main", "reviewer"])
        self.assertEqual(parsed["mainOnlyDelegation"], "No captured subagent delegation in this turn")
        self.assertEqual(parsed["delegatedDelegation"], "1 delegated agent captured in selected turn")

    def test_recorded_coordination_mode_is_not_overridden_by_client_evidence(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const api = context.window.TraceViewer;
            const start = Date.parse("2026-07-05T08:00:00Z");
            const turn = {
              number: 1,
              startMs: start,
              endMs: start + 60000,
              coordinationMode: "main-only",
              toolCount: 0,
              fileCount: 0,
              subagentCount: 0,
              subagentRoles: [],
            };
            const run = {
              _turnScoped: true,
              _selectedTurn: turn,
              events: [
                { _index: 0, _time_ms: start + 1000, _actor: "files", item: { type: "file_change", path: "tools/app.js" } },
                { _index: 1, _time_ms: start + 2000, _actor: "reviewer", item: { type: "agent_message" } },
              ],
            };
            const recorded = api.coordinationSummaryForTurn(run, turn);
            const fallback = api.coordinationSummaryForTurn(run, { ...turn, coordinationMode: "" });
            process.stdout.write(JSON.stringify({
              recordedMode: recorded.mode,
              fallbackMode: fallback.mode,
              roles: recorded.roles,
            }));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True, encoding="utf-8")
        parsed = json.loads(output)

        self.assertEqual(parsed["recordedMode"], "main-only")
        self.assertEqual(parsed["fallbackMode"], "execute-review")
        self.assertEqual(parsed["roles"], ["reviewer"])

    def test_coordination_mode_parity_fallback_matches_server_inference(self):
        cases = [
            {"name": "main", "fileCount": 0, "subagentCount": 0, "roles": []},
            {"name": "explorer", "fileCount": 0, "subagentCount": 1, "roles": ["explorer"]},
            {"name": "generic subagent", "fileCount": 0, "subagentCount": 1, "roles": ["subagent"]},
            {"name": "file execution", "fileCount": 2, "subagentCount": 0, "roles": []},
            {"name": "mech execution", "fileCount": 0, "subagentCount": 1, "roles": ["mech-executor"]},
            {"name": "review only", "fileCount": 0, "subagentCount": 1, "roles": ["reviewer"]},
            {"name": "execute review", "fileCount": 1, "subagentCount": 1, "roles": ["reviewer"]},
            {"name": "agent execute review", "fileCount": 0, "subagentCount": 2, "roles": ["mech-executor", "reviewer"]},
            {"name": "multi round", "fileCount": 1, "subagentCount": 3, "roles": ["explorer", "mech-executor", "reviewer"]},
        ]
        expected = [
            server.infer_rollout_turn_coordination_mode(
                {
                    "fileCount": case["fileCount"],
                    "subagentCount": case["subagentCount"],
                    "subagentRoles": case["roles"],
                }
            )
            for case in cases
        ]
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const cases = JSON.parse(process.argv[2]);
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const api = context.window.TraceViewer;
            const actual = cases.map((entry) => api.inferCoordinationModeFromSignals({
              fileCount: entry.fileCount,
              subagentCount: entry.subagentCount,
              roles: entry.roles,
            }).mode);
            process.stdout.write(JSON.stringify(actual));
            """
        )
        output = subprocess.check_output(
            ["node", "-e", script, str(APP_JS), json.dumps(cases)],
            text=True,
            encoding="utf-8",
        )
        actual = json.loads(output)

        self.assertEqual(actual, expected)

    def test_collab_tool_calls_create_subagent_lanes_and_runtimes(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const events = [
              { type: "thread.started", thread_id: "main", _captured_at: "2026-07-02T10:00:00Z" },
              {
                type: "item.started",
                _captured_at: "2026-07-02T10:00:05Z",
                item: {
                  type: "collab_tool_call",
                  tool: "spawn_agent",
                  prompt: "目标：只读检查当前 repo，找出最佳插入点。",
                  receiver_thread_ids: [],
                  status: "in_progress",
                },
              },
              {
                type: "item.completed",
                _captured_at: "2026-07-02T10:00:10Z",
                item: {
                  type: "collab_tool_call",
                  tool: "spawn_agent",
                  prompt: "目标：只读检查当前 repo，找出最佳插入点。",
                  receiver_thread_ids: ["exp"],
                  status: "completed",
                },
              },
              {
                type: "item.completed",
                _captured_at: "2026-07-02T10:00:20Z",
                item: {
                  type: "collab_tool_call",
                  tool: "wait",
                  receiver_thread_ids: ["exp"],
                  status: "completed",
                },
              },
              {
                type: "item.completed",
                _captured_at: "2026-07-02T10:00:30Z",
                item: {
                  type: "collab_tool_call",
                  tool: "spawn_agent",
                  prompt: "任务：做最小 docs-only edit；Definition of Done 明确。",
                  receiver_thread_ids: ["mech"],
                  status: "completed",
                },
              },
              {
                type: "item.completed",
                _captured_at: "2026-07-02T10:00:40Z",
                item: {
                  type: "collab_tool_call",
                  tool: "spawn_agent",
                  prompt: "请 review 本次 docs-only 改动。",
                  receiver_thread_ids: ["review"],
                  status: "completed",
                },
              },
              {
                type: "item.started",
                _captured_at: "2026-07-02T10:00:45Z",
                item: {
                  type: "command_execution",
                  id: "tests",
                  command: "python -m unittest",
                  status: "started",
                },
              },
              {
                type: "item.completed",
                _captured_at: "2026-07-02T10:00:50Z",
                item: {
                  type: "command_execution",
                  id: "tests",
                  command: "python -m unittest",
                  exit_code: 0,
                  status: "completed",
                },
              },
              {
                type: "item.started",
                _captured_at: "2026-07-02T10:00:55Z",
                item: {
                  type: "command_execution",
                  command: "npm run lint",
                  status: "in_progress",
                },
              },
              { type: "turn.completed", usage: { input_tokens: 1000, output_tokens: 50 }, _captured_at: "2026-07-02T10:01:00Z" },
            ];
            const profiles = {
              main: { model: "gpt-5.5", reasoning: "xhigh", source: "config" },
              explorer: { model: "gpt-5.4-mini", reasoning: "low", source: "config" },
              "mech-executor": { model: "gpt-5.4-mini", reasoning: "medium", source: "config" },
              reviewer: { model: "gpt-5.4", reasoning: "high", source: "config" },
            };
            const normalized = context.window.TraceViewer.normalizeEvents(events);
            const run = context.window.TraceViewer.summarizeRun(normalized, "run", "Run", profiles);
            const performance = context.window.TraceViewer.summarizePerformance(run);
            const delegation = context.window.TraceViewer.summarizeDelegation(run);
            const spanBars = context.window.TraceViewer.timelineSpanBars(run);
            process.stdout.write(JSON.stringify({
              actors: run.actors,
              runtimeModels: Object.fromEntries(run.runtimes.map((runtime) => [
                runtime.actor,
                `${runtime.model} ${runtime.reasoning}`.trim(),
              ])),
              collabDetails: normalized
                .filter((event) => event._item_type === "collab_tool_call")
                .map((event) => [event._actor, event._detail]),
              timelineMode: run.timelineMode,
              timelineDurationMs: run.timelineDurationMs,
              lifecycle: run.lifecycle,
              performance: {
                subagents: performance.subagents.map((row) => [row.label, row.value, row.detail]),
                commands: performance.commands.map((row) => [row.label, row.value, row.detail]),
                idleGaps: performance.idleGaps.map((row) => [row.label, row.value, row.detail]),
              },
              delegation: {
                subtitle: delegation.subtitle,
                originDetail: delegation.originDetail,
                links: delegation.links.map((link) => ({
                  label: link.label,
                  state: link.state,
                  model: link.model,
                  reasoning: link.reasoning,
                  eventLabel: link.eventLabel,
                  durationLabel: link.durationLabel,
                  threadLabel: link.threadLabel,
                  roleInferred: link.roleInferred,
                  waitScopeLabel: link.waitScopeLabel,
                })),
              },
              spanBars: spanBars.lanes.map((lane) => ({
                label: lane.label,
                detail: lane.detail,
                bars: lane.bars.map((bar) => ({
                  kind: bar.kind,
                  label: bar.label,
                  durationLabel: bar.durationLabel,
                  batch: Boolean(bar.batch),
                  open: Boolean(bar.open),
                  targetIndex: bar.targetIndex,
                })),
              })),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)

        self.assertEqual(
            parsed["actors"],
            ["main", "explorer", "mech-executor", "reviewer", "shell"],
        )
        self.assertEqual(parsed["runtimeModels"]["explorer"], "gpt-5.4-mini low")
        self.assertEqual(parsed["runtimeModels"]["mech-executor"], "gpt-5.4-mini medium")
        self.assertEqual(parsed["runtimeModels"]["reviewer"], "gpt-5.4 high")
        self.assertIn(["explorer", "item.completed: Agent wait explorer"], parsed["collabDetails"])
        self.assertEqual(parsed["timelineMode"], "time")
        self.assertEqual(parsed["timelineDurationMs"], 60000)
        self.assertEqual(parsed["lifecycle"]["state"], "completed")
        self.assertEqual(parsed["lifecycle"]["label"], "Completed")
        self.assertIn(["Explorer #exp", "00:10", "2 events · run 00:10"], parsed["performance"]["subagents"])
        self.assertIn(["Mech Executor #mech", "Pending", "1 event"], parsed["performance"]["subagents"])
        self.assertIn(["Reviewer #review", "Pending", "1 event"], parsed["performance"]["subagents"])
        self.assertIn(["python -m unittest", "00:05", "exit 0"], parsed["performance"]["commands"])
        self.assertIn(["npm run lint", "00:05", "in progress"], parsed["performance"]["commands"])
        self.assertGreaterEqual(len(parsed["performance"]["idleGaps"]), 1)
        main_lane = next(row for row in parsed["spanBars"] if row["label"] == "Main")
        self.assertIn(
            {
                "kind": "main-turn",
                "label": "Turn",
                "durationLabel": "01:00",
                "batch": False,
                "open": False,
                "targetIndex": 9,
            },
            main_lane["bars"],
        )
        explorer_lane = next(row for row in parsed["spanBars"] if row["label"] == "Explorer")
        self.assertIn(
            {
                "kind": "subagent-run",
                "label": "Explorer run",
                "durationLabel": "00:10",
                "batch": False,
                "open": False,
                "targetIndex": 3,
            },
            explorer_lane["bars"],
        )
        mech_lane = next(row for row in parsed["spanBars"] if row["label"] == "Mech Executor")
        self.assertTrue(mech_lane["bars"][0]["open"])
        self.assertEqual(parsed["delegation"]["subtitle"], "3 delegated agents captured from collaboration events")
        self.assertEqual(parsed["delegation"]["originDetail"], "3 routes from main")
        self.assertEqual(len(parsed["delegation"]["links"]), 3)
        self.assertIn(
            {
                "label": "Explorer",
                "state": "completed",
                "model": "gpt-5.4-mini",
                "reasoning": "low",
                "eventLabel": "3",
                "durationLabel": "00:15",
                "threadLabel": "exp",
                "roleInferred": True,
                "waitScopeLabel": "",
            },
            parsed["delegation"]["links"],
        )
        self.assertIn(
            {
                "label": "Mech Executor",
                "state": "pending",
                "model": "gpt-5.4-mini",
                "reasoning": "medium",
                "eventLabel": "1",
                "durationLabel": "Pending",
                "threadLabel": "mech",
                "roleInferred": True,
                "waitScopeLabel": "",
            },
            parsed["delegation"]["links"],
        )

    def test_delegation_summary_marks_batch_wait_routes(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const fixturePath = process.argv[2];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const events = context.window.TraceViewer.normalizeEvents(
              context.window.TraceViewer.parseJsonl(fs.readFileSync(fixturePath, "utf8"))
            );
            const run = context.window.TraceViewer.summarizeRun(events, "concurrent", "Concurrent", {}, fixturePath);
            const delegation = context.window.TraceViewer.summarizeDelegation(run);
            const spanBars = context.window.TraceViewer.timelineSpanBars(run);
            process.stdout.write(JSON.stringify({
              links: delegation.links.map((link) => ({
                threadLabel: link.threadLabel,
                waitScopeLabel: link.waitScopeLabel,
              })),
              batchBars: spanBars.lanes
                .flatMap((lane) => lane.bars.map((bar) => ({ lane: lane.label, kind: bar.kind, batch: Boolean(bar.batch) })))
                .filter((bar) => bar.batch),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS), str(CONCURRENT_DUAL)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)

        self.assertEqual(len(parsed["links"]), 2)
        self.assertTrue(all(row["waitScopeLabel"] == "Batch wait" for row in parsed["links"]))
        subagent_batch = [row for row in parsed["batchBars"] if row["kind"] == "subagent-run"]
        main_wait_batch = [row for row in parsed["batchBars"] if row["kind"] == "main-wait"]
        self.assertEqual(len(subagent_batch), 2)
        self.assertEqual(len(main_wait_batch), 1)

    def test_turn_scoped_runtime_profiles_are_rebuilt_from_loaded_turn_events(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });
            const api = context.window.TraceViewer;
            const state = api.__testState;
            state.agentProfiles = {
              main: { model: "gpt-5.5", reasoning: "xhigh", source: "config" },
              explorer: { model: "gpt-5.4-mini", reasoning: "low", source: "config" },
              reviewer: { model: "gpt-5.4", reasoning: "high", source: "config" },
            };
            const start = Date.parse("2026-07-07T08:14:00Z");
            const turn = { number: 61, turnId: "turn-61", startMs: start, endMs: start + 300000, eventCount: 4 };
            const rawEvents = [
              { type: "turn.started", _captured_at: "2026-07-07T08:14:00Z", turn_id: "turn-61" },
              { type: "SubagentStart", _captured_at: "2026-07-07T08:14:20Z", thread_id: "exp", subagent_type: "explorer" },
              { type: "SubagentStop", _captured_at: "2026-07-07T08:15:20Z", thread_id: "exp", subagent_type: "explorer" },
              { type: "SubagentStart", _captured_at: "2026-07-07T08:16:00Z", thread_id: "rev", subagent_type: "reviewer", model: "gpt-5.4", reasoning: "high" },
              { type: "SubagentStop", _captured_at: "2026-07-07T08:18:00Z", thread_id: "rev", subagent_type: "reviewer", model: "gpt-5.4", reasoning: "high" },
            ];
            const normalized = api.normalizeEvents(rawEvents);
            const run = {
              id: "session-main",
              source: "main.jsonl",
              traceMeta: { sourceKind: "codex-session" },
              turnSummaries: [turn],
              events: [],
              runtimes: [],
              timelineMode: "time",
              timelineStartMs: start,
              timelineDurationMs: 300000,
              _turnsLoaded: true,
              _detailsLoaded: false,
              _turnEventCache: { [api.turnKey(turn)]: normalized },
            };
            state.selectedTurnKey = api.turnKey(turn);
            const scoped = api.timelineRunForDisplay(run);
            const delegation = api.summarizeDelegation(scoped, { scope: "turn" });
            const lanes = api.timelineSpanBars(scoped).lanes.map((lane) => ({ label: lane.label, detail: lane.detail }));
            process.stdout.write(JSON.stringify({
              runtimes: scoped.runtimes.map((runtime) => [runtime.actor, runtime.model, runtime.reasoning]),
              links: delegation.links.map((link) => [link.label, link.model, link.reasoning]),
              lanes,
            }));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True, encoding="utf-8")
        parsed = json.loads(output)
        self.assertIn(["explorer", "gpt-5.4-mini", "low"], parsed["runtimes"])
        self.assertIn(["reviewer", "gpt-5.4", "high"], parsed["runtimes"])
        self.assertIn(["Explorer", "gpt-5.4-mini", "low"], parsed["links"])
        self.assertIn(["Reviewer", "gpt-5.4", "high"], parsed["links"])
        by_label = {row["label"]: row for row in parsed["lanes"]}
        self.assertEqual(by_label["Explorer"]["detail"], "gpt-5.4-mini · low")
        self.assertEqual(by_label["Reviewer"]["detail"], "gpt-5.4 · high")

    def test_turn_stream_event_merge_deduplicates_by_line_number(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });
            const api = context.window.TraceViewer;
            const existing = api.normalizeEvents([
              { type: "turn.started", _captured_at: "2026-07-07T08:14:00Z", _line_number: 10 },
              { type: "item.completed", _captured_at: "2026-07-07T08:14:01Z", _line_number: 11 },
            ]);
            const incoming = api.normalizeEvents([
              { type: "item.completed", _captured_at: "2026-07-07T08:14:01Z", _line_number: 11 },
              { type: "item.completed", _captured_at: "2026-07-07T08:14:02Z", _line_number: 12 },
            ]);
            const merged = api.mergeTurnStreamEvents(existing, incoming);
            process.stdout.write(JSON.stringify({
              lines: merged.map((event) => event._line_number),
              lastLine: api.turnStreamLastLine(merged),
            }));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True, encoding="utf-8")
        parsed = json.loads(output)
        self.assertEqual(parsed["lines"], [10, 11, 12])
        self.assertEqual(parsed["lastLine"], 12)

    def test_turn_stream_event_merge_deduplicates_subagent_lifecycle_key_drift(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });
            const api = context.window.TraceViewer;
            const existing = api.normalizeEvents([
              {
                type: "SubagentStop",
                _captured_at: "2026-07-07T08:18:01Z",
                thread_id: "locke-thread",
                subagent_type: "reviewer",
                agent_nickname: "Locke",
              },
            ]);
            const incoming = api.normalizeEvents([
              {
                type: "SubagentStop",
                timestamp: "2026-07-07T08:18:00Z",
                _captured_at: "2026-07-07T08:18:02Z",
                _line_number: 88,
                thread_id: "locke-thread",
                subagent_type: "reviewer",
                agent_nickname: "Locke",
                model: "gpt-5.4",
                reasoning: "high",
              },
            ]);
            const merged = api.mergeTurnStreamEvents(existing, incoming);
            process.stdout.write(JSON.stringify({
              count: merged.length,
              lines: merged.map((event) => event._line_number || 0),
              models: merged.map((event) => event.model || ""),
              threadIds: merged.map((event) => event.thread_id || ""),
            }));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True, encoding="utf-8")
        parsed = json.loads(output)
        self.assertEqual(parsed["count"], 1)
        self.assertEqual(parsed["lines"], [88])
        self.assertEqual(parsed["models"], ["gpt-5.4"])
        self.assertEqual(parsed["threadIds"], ["locke-thread"])

    def test_turn_scoped_subagent_lifecycle_fragments_coalesce_by_thread(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });
            const api = context.window.TraceViewer;
            const start = Date.parse("2026-07-07T08:14:00Z");
            const turn = { number: 61, turnId: "turn-61", startMs: start, endMs: start + 10 * 60 * 1000 };
            const rawEvents = [
              { type: "SubagentStart", _captured_at: "2026-07-07T08:15:00Z", _line_number: 20, thread_id: "locke-thread", subagent_type: "reviewer", agent_nickname: "Locke" },
              { type: "SubagentStop", _captured_at: "2026-07-07T08:20:00Z", _line_number: 30, thread_id: "locke-thread", subagent_type: "reviewer", agent_nickname: "Locke" },
              { type: "SubagentStop", _captured_at: "2026-07-07T08:20:30Z", _line_number: 31, thread_id: "locke-thread", subagent_type: "reviewer", agent_nickname: "Locke" },
              { type: "SubagentStop", _captured_at: "2026-07-07T08:21:00Z", _line_number: 32, thread_id: "locke-thread", subagent_type: "reviewer", agent_nickname: "Locke" },
            ];
            const run = {
              id: "session-main",
              traceMeta: { sourceKind: "codex-session" },
              timelineMode: "time",
              timelineStartMs: start,
              timelineDurationMs: 10 * 60 * 1000,
              runtimes: [{ actor: "reviewer", model: "gpt-5.4", reasoning: "high" }],
              _turnScoped: true,
              _selectedTurn: turn,
              events: api.normalizeEvents(rawEvents),
            };
            const summary = api.timelineSpanBars(run);
            const reviewerLane = summary.lanes.find((lane) => lane.label === "Reviewer");
            process.stdout.write(JSON.stringify({
              laneCount: summary.lanes.length,
              reviewerBars: reviewerLane ? reviewerLane.bars.map((bar) => ({
                label: bar.label,
                eventCount: bar.eventCount,
                startMs: bar.startMs,
                endMs: bar.endMs,
              })) : [],
            }));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True, encoding="utf-8")
        parsed = json.loads(output)
        self.assertEqual(len(parsed["reviewerBars"]), 1)
        self.assertEqual(parsed["reviewerBars"][0]["label"], "Reviewer · Locke")
        self.assertEqual(parsed["reviewerBars"][0]["eventCount"], 4)

    def test_turn_stream_summary_key_drift_migrates_cached_events(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                setTimeout() {},
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });
            const api = context.window.TraceViewer;
            const state = api.__testState;
            const oldKey = "1:1000:2000:";
            const newKey = "id:turn-live";
            const run = {
              id: "run-live",
              source: "session:live.jsonl",
              turnSummaries: [{ number: 1, startMs: 1000, endMs: 2000, eventCount: 1, open: true }],
              _turnEventCache: {},
            };
            run._turnEventCache[oldKey] = api.normalizeEvents([
              { type: "turn.started", _captured_at: "2026-07-07T08:14:00Z", _line_number: 10 },
            ]);
            state.runs = [run];
            state.activeRunId = run.id;
            state.selectedTurnKey = oldKey;
            state.turnStreamRunId = run.id;
            state.turnStreamKey = oldKey;
            api.handleTurnStreamSummary(run.id, oldKey, JSON.stringify({
              turn: { number: 1, turnId: "turn-live", startMs: 1000, endMs: 3000, eventCount: 2, open: true },
              eventCount: 2,
              lastLine: 11,
            }));
            api.handleTurnStreamEvents(run.id, oldKey, JSON.stringify({
              lastLine: 12,
              events: [
                { type: "item.completed", _captured_at: "2026-07-07T08:14:02Z", _line_number: 12 },
              ],
            }));
            const selectedAfterDrift = state.selectedTurnKey;
            state.selectedTurnKey = "2:4000:5000:";
            api.handleTurnStreamEvents(run.id, oldKey, JSON.stringify({
              lastLine: 13,
              events: [
                { type: "item.completed", _captured_at: "2026-07-07T08:14:03Z", _line_number: 13 },
              ],
            }));
            process.stdout.write(JSON.stringify({
              selectedTurnKey: selectedAfterDrift,
              streamKey: state.turnStreamKey,
              streamCacheKey: state.turnStreamCacheKey,
              newLines: run._turnEventCache[newKey].map((event) => event._line_number),
              newLastLine: api.turnStreamLastLine(run._turnEventCache[newKey]),
            }));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True, encoding="utf-8")
        parsed = json.loads(output)
        self.assertEqual(parsed["selectedTurnKey"], "id:turn-live")
        self.assertEqual(parsed["streamKey"], "1:1000:2000:")
        self.assertEqual(parsed["streamCacheKey"], "id:turn-live")
        self.assertEqual(parsed["newLines"], [10, 12])
        self.assertEqual(parsed["newLastLine"], 12)

    def test_delegation_summary_reports_main_only_traces_clearly(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const events = [
              { type: "thread.started", thread_id: "main", _captured_at: "2026-07-02T10:00:00Z" },
              { type: "item.completed", _captured_at: "2026-07-02T10:00:03Z", item: { type: "agent_message", text: "hello" } },
              { type: "turn.completed", usage: { input_tokens: 100, output_tokens: 5 }, _captured_at: "2026-07-02T10:00:06Z" },
            ];
            const run = context.window.TraceViewer.summarizeRun(
              context.window.TraceViewer.normalizeEvents(events),
              "main-only",
              "Main Only",
              { main: { model: "gpt-5.5", reasoning: "xhigh", source: "config" } }
            );
            const delegation = context.window.TraceViewer.summarizeDelegation(run);
            process.stdout.write(JSON.stringify({
              links: delegation.links,
              subtitle: delegation.subtitle,
              originDetail: delegation.originDetail,
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)
        self.assertEqual(parsed["links"], [])
        self.assertEqual(parsed["subtitle"], "No captured subagent delegation in this thread")
        self.assertEqual(parsed["originDetail"], "No routes captured")

    def test_markdown_export_uses_project_and_prompt_summary(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const run = context.window.TraceViewer.summarizeRun(
              context.window.TraceViewer.normalizeEvents([
                { type: "thread.started", _captured_at: "2026-07-02T10:00:00Z" },
                { type: "item.completed", _captured_at: "2026-07-02T10:00:03Z", item: { type: "agent_message", text: "summarize useful work" } },
                { type: "turn.completed", usage: { input_tokens: 1200, cached_input_tokens: 400, output_tokens: 80 }, _captured_at: "2026-07-02T10:00:06Z" },
              ]),
              "session",
              "Session",
              {}
            );
            run.traceMeta = { sourceKind: "codex-session", cwd: "C:/work/chem-tools", originator: "Codex Desktop" };
            run.project = context.window.TraceViewer.projectFromTraceMeta(run.traceMeta);
            process.stdout.write(JSON.stringify({
              project: run.project,
              subtitle: context.window.TraceViewer.runSubtitleFromMeta(run),
              prompt: context.window.TraceViewer.runPromptSummary(run),
              markdown: context.window.TraceViewer.markdownForRun(run),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)
        self.assertEqual(parsed["project"], "chem-tools")
        self.assertEqual(parsed["subtitle"], "chem-tools · main")
        self.assertIn("summarize useful work", parsed["prompt"])
        self.assertIn("# Session", parsed["markdown"])
        self.assertIn("- Context: chem-tools · main", parsed["markdown"])
        self.assertIn("- Project: chem-tools", parsed["markdown"])

    def test_indexed_usage_labels_are_visible_before_detail_load(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const indexedRun = {
              source: "session:run.jsonl",
              _detailsLoaded: false,
              _detailsLoading: false,
              usage: { input_tokens: 142000, output_tokens: 2600 },
            };
            const unloadedRun = {
              source: "session:empty.jsonl",
              _detailsLoaded: false,
              _detailsLoading: false,
              usage: {},
            };
            process.stdout.write(JSON.stringify({
              indexed: context.window.TraceViewer.runUsageLabels(indexedRun),
              unloaded: context.window.TraceViewer.runUsageLabels(unloadedRun),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)
        self.assertEqual(parsed["indexed"]["tokenLabel"], "145K")
        self.assertEqual(parsed["indexed"]["inputLabel"], "142K")
        self.assertEqual(parsed["indexed"]["outputLabel"], "2.6K")
        self.assertTrue(parsed["indexed"]["showTokenRow"])
        self.assertFalse(parsed["unloaded"]["showTokenRow"])
        self.assertEqual(parsed["unloaded"]["tokenLabel"], "")
        self.assertEqual(parsed["unloaded"]["inputLabel"], "")
        self.assertEqual(parsed["unloaded"]["outputLabel"], "")

    def test_short_thread_id_sanitizes_display_prefixes(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            process.stdout.write(JSON.stringify({
              doubled: context.window.TraceViewer.shortThreadId("##996c4e"),
              agent: context.window.TraceViewer.shortThreadId("thread-agent-12"),
              uuid: context.window.TraceViewer.shortThreadId("abc-def-123456789"),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)
        self.assertEqual(parsed["doubled"], "#996c4e")
        self.assertEqual(parsed["agent"], "#12")
        self.assertEqual(parsed["uuid"], "#456789")

    def test_run_list_fragments_hide_placeholder_data_but_preserve_source_context(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });
            const api = context.window.TraceViewer;

            const unloaded = {
              id: "session-empty",
              label: "Unloaded Desktop Thread",
              source: "session:empty.jsonl",
              traceMeta: { sourceKind: "codex-session", cwd: "C:/repo", threadId: "##996c4e" },
              events: [],
              eventCount: 29,
              usage: {},
            };
            const unloadedThread = {
              id: "thread-empty",
              label: "Indexed Desktop Thread",
              source: "thread:abc123",
              traceMeta: { sourceKind: "codex-session", objectKind: "codex-thread", cwd: "C:/repo", threadId: "thread-abc123" },
              events: [],
              eventCount: 0,
              usage: {},
            };
            const desktop = { id: "desktop", label: "Desktop", traceMeta: { sourceKind: "codex-session" }, usage: { input_tokens: 1 } };
            const captured = { id: "captured", label: "Captured", traceMeta: { sourceKind: "captured-trace" }, usage: { input_tokens: 1 } };
            process.stdout.write(JSON.stringify({
              unloadedHtml: api.runCardInnerHtml(unloaded, false),
              unloadedThreadHtml: api.runCardInnerHtml(unloadedThread, false),
              mixedHtml: api.runCardInnerHtml(captured, true),
              sameSourceHeading: api.runGroupHeadingHtml({ project: "dev", runs: [unloaded, desktop] }),
              mixedHeading: api.runGroupHeadingHtml({ project: "dev", runs: [unloaded, captured] }),
              sameShowsCards: api.shouldShowRunSourceBadges([unloaded, desktop]),
              mixedShowsCards: api.shouldShowRunSourceBadges([unloaded, captured]),
              timelineEmpty: api.timelineDetailEmptyHtml(unloaded, 24000),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)
        self.assertNotIn("run-token-row", parsed["unloadedHtml"])
        self.assertNotIn("N/A", parsed["unloadedHtml"])
        self.assertNotIn("Load tok", parsed["unloadedHtml"])
        self.assertIn("Not loaded", parsed["unloadedThreadHtml"])
        self.assertNotIn("0 events", parsed["unloadedThreadHtml"])
        self.assertFalse(parsed["sameShowsCards"])
        self.assertTrue(parsed["mixedShowsCards"])
        self.assertIn("Desktop", parsed["sameSourceHeading"])
        self.assertIn("Mixed sources", parsed["mixedHeading"])
        self.assertIn("run-source", parsed["mixedHtml"])
        self.assertIn('data-action="load-timeline-detail"', parsed["timelineEmpty"])
        self.assertIn("Load raw event detail (24K)", parsed["timelineEmpty"])

    def test_project_visibility_filters_runs_without_rewriting_them(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
                localStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const runs = [
              { id: "a", project: "demo-project", traceMeta: {} },
              { id: "b", traceMeta: { cwd: "C:/work/personal-project" } },
              { id: "c", traceMeta: { project: "demo-project" } },
            ];
            const hidden = new Set(["personal-project"]);
            process.stdout.write(JSON.stringify({
              rows: context.window.TraceViewer.projectVisibilityRows(runs, hidden),
              visibleIds: context.window.TraceViewer.projectFilteredRuns(runs, hidden).map((run) => run.id),
              totalIds: runs.map((run) => run.id),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)
        self.assertEqual(
            parsed["rows"],
            [
                {"project": "demo-project", "count": 2, "visible": True},
                {"project": "personal-project", "count": 1, "visible": False},
            ],
        )
        self.assertEqual(parsed["visibleIds"], ["a", "c"])
        self.assertEqual(parsed["totalIds"], ["a", "b", "c"])

    def test_event_count_display_prefers_indexed_raw_count(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const syntheticDetailRun = {
              eventCount: 17666,
              events: [{ type: "trace_lens.meta" }, { type: "thread.started" }, { type: "turn.completed" }],
            };
            const ordinaryRun = {
              events: [{ type: "thread.started" }, { type: "turn.completed" }],
            };
            process.stdout.write(JSON.stringify({
              synthetic: context.window.TraceViewer.eventCountForDisplay(syntheticDetailRun),
              ordinary: context.window.TraceViewer.eventCountForDisplay(ordinaryRun),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)
        self.assertEqual(parsed["synthetic"], 17666)
        self.assertEqual(parsed["ordinary"], 2)

    def test_rollout_summary_mode_suppresses_trace_performance_flags(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const rollout = context.window.TraceViewer.summarizeRun(
              context.window.TraceViewer.normalizeEvents([
                { type: "trace_lens.meta", _captured_at: "2026-07-02T10:00:00Z" },
                { type: "thread.started", _captured_at: "2026-07-02T10:00:00Z" },
                { type: "turn.completed", usage: { input_tokens: 400000000, output_tokens: 1000000 }, _captured_at: "2026-07-03T12:00:00Z" },
              ]),
              "rollout",
              "Rollout",
              {}
            );
            rollout.traceMeta = { sourceKind: "codex-session", cwd: "C:/work/project" };
            rollout.eventCount = 18000;
            rollout.usage = { input_tokens: 400000000, output_tokens: 1000000 };
            rollout.usageTelemetry = context.window.TraceViewer.usageTelemetry(rollout.events, rollout.usage, rollout.lifecycle);

            const normal = context.window.TraceViewer.summarizeRun(
              context.window.TraceViewer.normalizeEvents([
                { type: "thread.started", _captured_at: "2026-07-02T10:00:00Z" },
                { type: "turn.completed", usage: { input_tokens: 400000, output_tokens: 1000 }, _captured_at: "2026-07-02T10:05:00Z" },
              ]),
              "normal",
              "Normal",
              {}
            );
            const comparison = context.window.TraceViewer.summarizeSessionComparison([rollout, normal], "rollout");
            process.stdout.write(JSON.stringify({
              rolloutMode: context.window.TraceViewer.isRolloutSummaryMode(rollout),
              rows: comparison.rows.map((row) => ({ id: row.id, flags: row.flags.map((flag) => flag.code) })),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)
        self.assertTrue(parsed["rolloutMode"])
        by_id = {row["id"]: row["flags"] for row in parsed["rows"]}
        self.assertEqual(by_id["rollout"], [])
        self.assertIn("token-heavy", by_id["normal"])

    def test_extract_time_prefers_captured_at_over_event_timestamp(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            process.stdout.write(JSON.stringify({
              timeMs: context.window.TraceViewer.extractTimeMs({
                _captured_at: "2026-07-02T10:00:00Z",
                timestamp: "2026-07-02T10:10:00Z",
              }),
              expected: Date.parse("2026-07-02T10:00:00Z"),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)
        self.assertEqual(parsed["timeMs"], parsed["expected"])

    def test_session_comparison_ranks_multiple_runs(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            function summarize(events, id, label, source) {
              return context.window.TraceViewer.summarizeRun(
                context.window.TraceViewer.normalizeEvents(events),
                id,
                label,
                {},
                source
              );
            }

            const fast = summarize([
              { type: "thread.started", _captured_at: "2026-07-02T10:00:00Z" },
              { type: "item.completed", _captured_at: "2026-07-02T10:00:05Z", item: { type: "command_execution", command: "node --check app.js", status: "completed" } },
              { type: "turn.completed", _captured_at: "2026-07-02T10:00:10Z", usage: { input_tokens: 500, output_tokens: 50 } },
            ], "fast", "Fast Run", "fast.jsonl");
            const slow = summarize([
              { type: "thread.started", _captured_at: "2026-07-02T11:00:00Z" },
              {
                type: "item.completed",
                _captured_at: "2026-07-02T11:00:20Z",
                item: { type: "collab_tool_call", tool: "spawn_agent", receiver_thread_ids: ["exp"], status: "completed" },
              },
              {
                type: "item.completed",
                _captured_at: "2026-07-02T11:01:20Z",
                item: { type: "collab_tool_call", tool: "wait", receiver_thread_ids: ["exp"], status: "completed" },
              },
              { type: "item.completed", _captured_at: "2026-07-02T11:02:00Z", item: { type: "command_execution", command: "python -m unittest", status: "completed" } },
              { type: "turn.completed", _captured_at: "2026-07-02T11:02:30Z", usage: { input_tokens: 3000, output_tokens: 500 } },
            ], "slow", "Slow Run", "slow.jsonl");
            const running = summarize([
              { type: "thread.started", _captured_at: "2026-07-02T12:00:00Z" },
              { type: "item.completed", _captured_at: "2026-07-02T12:00:15Z", item: { type: "agent_message", text: "still working" } },
            ], "running", "Running Run", "running.jsonl");
            running.lifecycle = { state: "running", label: "Running", detail: "Still active" };
            const comparison = context.window.TraceViewer.summarizeSessionComparison([fast, slow], "fast");
            const delegationFit = context.window.TraceViewer.summarizeDelegationFit([fast, slow, running], "running");
            const byTokensAsc = context.window.TraceViewer.summarizeSessionComparison(
              [fast, slow],
              "fast",
              { field: "tokens", direction: "asc" }
            );
            const byLifecycleAsc = context.window.TraceViewer.summarizeSessionComparison(
              [fast, slow, running],
              "running",
              { field: "lifecycle", direction: "asc" }
            );
            const filteredRunning = context.window.TraceViewer.summarizeSessionComparison(
              [fast, slow, running],
              "running",
              { field: "duration", direction: "desc" },
              "running"
            );
            const filteredStale = context.window.TraceViewer.summarizeSessionComparison(
              [fast, slow, running],
              "running",
              { field: "duration", direction: "desc" },
              "stale"
            );
            const filteredFlagged = context.window.TraceViewer.summarizeSessionComparison(
              [fast, slow, running],
              "running",
              { field: "duration", direction: "desc" },
              "flagged"
            );
            const exportPayload = context.window.TraceViewer.comparisonExportPayload(
              [fast, slow, running],
              "running",
              { field: "duration", direction: "desc" },
              "all"
            );
            const runningExportPayload = context.window.TraceViewer.comparisonExportPayload(
              [fast, slow, running],
              "running",
              { field: "duration", direction: "desc" },
              "running"
            );
            const flaggedExportPayload = context.window.TraceViewer.comparisonExportPayload(
              [fast, slow, running],
              "running",
              { field: "duration", direction: "desc" },
              "flagged"
            );
            process.stdout.write(JSON.stringify({
              sessionCount: comparison.sessionCount,
              allSessionCount: comparison.allSessionCount,
              totalTokens: comparison.totalTokens,
              totalDurationMs: comparison.totalDurationMs,
              flagCounts: comparison.flagCounts,
              delegationFit: {
                runCount: delegationFit.runCount,
                over: delegationFit.overdelegationCandidateCount,
                under: delegationFit.underdelegationCandidateCount,
                lifecycle: delegationFit.lifecycleIssueCount,
                reasonable: delegationFit.reasonableDelegationCount,
              },
              sort: comparison.sort,
              filter: comparison.filter,
              rows: comparison.rows.map((row) => ({
                id: row.id,
                label: row.label,
                active: row.active,
                durationLabel: row.durationLabel,
                tokenLabel: row.tokenLabel,
                lifecycleLabel: row.lifecycleLabel,
                subagentCount: row.subagentCount,
                commandCount: row.commandCount,
                flags: row.flags.map((flag) => [flag.code, flag.evidence, flag.targetIndex]),
              })),
              byTokensAsc: byTokensAsc.rows.map((row) => row.id),
              byLifecycleAsc: byLifecycleAsc.rows.map((row) => [row.id, row.lifecycleLabel]),
              filteredRunning: {
                filter: filteredRunning.filter,
                sessionCount: filteredRunning.sessionCount,
                allSessionCount: filteredRunning.allSessionCount,
                rows: filteredRunning.rows.map((row) => [row.id, row.lifecycleLabel]),
              },
              filteredStale: {
                sessionCount: filteredStale.sessionCount,
                rows: filteredStale.rows.map((row) => row.id),
              },
              filteredFlagged: {
                filter: filteredFlagged.filter,
                sessionCount: filteredFlagged.sessionCount,
                rows: filteredFlagged.rows.map((row) => [row.id, row.flags.map((flag) => [flag.code, flag.evidence, flag.targetIndex])]),
              },
              exportPayload: {
                schema: exportPayload.schema_version,
                runCount: exportPayload.run_count,
                allRunCount: exportPayload.all_run_count,
                totalTokens: exportPayload.totals.total_tokens,
                cachedInputTokens: exportPayload.totals.cached_input_tokens,
                pendingUsageRuns: exportPayload.totals.pending_usage_runs,
                flaggedRuns: exportPayload.totals.flagged_runs,
                flagCounts: exportPayload.totals.flag_counts,
                longest: exportPayload.leaders.longest_duration.id,
                mostTokens: exportPayload.leaders.most_tokens.id,
                firstRow: exportPayload.rows[0],
                firstSlowPath: exportPayload.rows[0].slow_path,
              },
              runningExportPayload: {
                runCount: runningExportPayload.run_count,
                filter: runningExportPayload.filter,
                rows: runningExportPayload.rows.map((row) => [row.id, row.usage_state, row.flags.map((flag) => [flag.code, flag.evidence])]),
              },
              flaggedExportPayload: {
                runCount: flaggedExportPayload.run_count,
                filter: flaggedExportPayload.filter,
                rows: flaggedExportPayload.rows.map((row) => row.id),
              },
              insights: comparison.insights.map((insight) => [insight.label, insight.value]),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)

        self.assertEqual(parsed["sessionCount"], 2)
        self.assertEqual(parsed["allSessionCount"], 2)
        self.assertEqual(parsed["totalTokens"], 4050)
        self.assertEqual(parsed["totalDurationMs"], 160000)
        self.assertEqual(parsed["flagCounts"], {"slow": 1, "small-task-delegated": 1})
        self.assertEqual(parsed["delegationFit"], {"runCount": 3, "over": 1, "under": 0, "lifecycle": 0, "reasonable": 0})
        self.assertEqual(parsed["sort"], {"field": "duration", "direction": "desc"})
        self.assertEqual(parsed["filter"], "all")
        self.assertEqual([row["id"] for row in parsed["rows"]], ["slow", "fast"])
        self.assertEqual(parsed["rows"][0]["durationLabel"], "02:30")
        self.assertEqual(parsed["rows"][0]["tokenLabel"], "3.5K")
        self.assertEqual(parsed["rows"][0]["lifecycleLabel"], "Completed")
        self.assertEqual(parsed["rows"][0]["subagentCount"], 1)
        self.assertEqual(parsed["rows"][0]["commandCount"], 1)
        self.assertEqual(parsed["rows"][0]["flags"][0][0], "slow")
        self.assertIn("threshold 02:00", parsed["rows"][0]["flags"][0][1])
        self.assertIn("Largest segment", parsed["rows"][0]["flags"][0][1])
        self.assertIsInstance(parsed["rows"][0]["flags"][0][2], int)
        self.assertTrue(parsed["rows"][1]["active"])
        self.assertEqual(parsed["byTokensAsc"], ["fast", "slow"])
        self.assertEqual(parsed["byLifecycleAsc"][0], ["running", "Running"])
        self.assertEqual(parsed["filteredRunning"]["filter"], "running")
        self.assertEqual(parsed["filteredRunning"]["sessionCount"], 1)
        self.assertEqual(parsed["filteredRunning"]["allSessionCount"], 3)
        self.assertEqual(parsed["filteredRunning"]["rows"], [["running", "Running"]])
        self.assertEqual(parsed["filteredStale"]["sessionCount"], 0)
        self.assertEqual(parsed["filteredStale"]["rows"], [])
        self.assertEqual(parsed["filteredFlagged"]["filter"], "flagged")
        self.assertEqual(parsed["filteredFlagged"]["sessionCount"], 2)
        self.assertEqual(parsed["filteredFlagged"]["rows"][0][0], "slow")
        self.assertEqual(parsed["filteredFlagged"]["rows"][0][1][0][0], "slow")
        self.assertEqual(parsed["filteredFlagged"]["rows"][1][0], "running")
        self.assertEqual(parsed["filteredFlagged"]["rows"][1][1][0][0], "usage-pending")
        self.assertEqual(parsed["exportPayload"]["schema"], "codex.trace.performance.compare.v1")
        self.assertEqual(parsed["exportPayload"]["runCount"], 3)
        self.assertEqual(parsed["exportPayload"]["allRunCount"], 3)
        self.assertEqual(parsed["exportPayload"]["totalTokens"], 4050)
        self.assertEqual(parsed["exportPayload"]["cachedInputTokens"], 0)
        self.assertEqual(parsed["exportPayload"]["pendingUsageRuns"], 1)
        self.assertEqual(parsed["exportPayload"]["flaggedRuns"], 2)
        self.assertEqual(parsed["exportPayload"]["flagCounts"], {"slow": 1, "small-task-delegated": 1, "usage-pending": 1})
        self.assertEqual(parsed["exportPayload"]["longest"], "slow")
        self.assertEqual(parsed["exportPayload"]["mostTokens"], "slow")
        self.assertEqual(parsed["exportPayload"]["firstRow"]["id"], "slow")
        self.assertEqual(parsed["exportPayload"]["firstRow"]["source"], "slow.jsonl")
        self.assertEqual(parsed["exportPayload"]["firstRow"]["subagent_count"], 1)
        self.assertIn("tokens_per_command", parsed["exportPayload"]["firstRow"])
        self.assertIn("completed_command_count", parsed["exportPayload"]["firstRow"])
        self.assertEqual(parsed["exportPayload"]["firstRow"]["flags"][0]["code"], "slow")
        self.assertIn("threshold 02:00", parsed["exportPayload"]["firstRow"]["flags"][0]["evidence"])
        self.assertIn("Largest segment", parsed["exportPayload"]["firstRow"]["flags"][0]["evidence"])
        self.assertIsInstance(parsed["exportPayload"]["firstRow"]["flags"][0]["target_index"], int)
        self.assertIsNotNone(parsed["exportPayload"]["firstSlowPath"])
        self.assertIn(parsed["exportPayload"]["firstSlowPath"]["kind"], ["subagent", "idle_gap"])
        self.assertIsInstance(parsed["exportPayload"]["firstSlowPath"]["target_index"], int)
        self.assertEqual(parsed["runningExportPayload"]["runCount"], 1)
        self.assertEqual(parsed["runningExportPayload"]["filter"], "running")
        self.assertEqual(parsed["runningExportPayload"]["rows"][0][0], "running")
        self.assertEqual(parsed["runningExportPayload"]["rows"][0][1], "pending")
        self.assertEqual(parsed["runningExportPayload"]["rows"][0][2][0][0], "usage-pending")
        self.assertIn("turn.completed", parsed["runningExportPayload"]["rows"][0][2][0][1])
        self.assertEqual(parsed["flaggedExportPayload"]["runCount"], 2)
        self.assertEqual(parsed["flaggedExportPayload"]["filter"], "flagged")
        self.assertEqual(parsed["flaggedExportPayload"]["rows"], ["slow", "running"])
        self.assertIn(["Slowest", "Slow Run · 02:30"], parsed["insights"])
        self.assertIn(["Top flag", "Slow · 1 hit"], parsed["insights"])

    def test_delegation_fit_scout_candidate_ignores_non_file_item_names(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const run = context.window.TraceViewer.summarizeRun(
              context.window.TraceViewer.normalizeEvents([
                { type: "thread.started", _captured_at: "2026-07-02T10:00:00Z" },
                { type: "item.completed", _captured_at: "2026-07-02T10:00:01Z", item: { type: "agent_message", name: "alpha" } },
                { type: "item.completed", _captured_at: "2026-07-02T10:00:02Z", item: { type: "agent_message", name: "beta" } },
                { type: "item.completed", _captured_at: "2026-07-02T10:00:03Z", item: { type: "agent_message", name: "gamma" } },
                { type: "item.completed", _captured_at: "2026-07-02T10:00:04Z", item: { type: "agent_message", name: "delta" } },
                { type: "turn.completed", _captured_at: "2026-07-02T10:00:05Z", usage: { input_tokens: 10, output_tokens: 1 } },
              ]),
              "names",
              "Names",
              {},
              "names.jsonl"
            );
            const comparison = context.window.TraceViewer.summarizeSessionComparison([run], "names");
            const exportRow = context.window.TraceViewer.comparisonExportPayload([run], "names").rows[0];
            process.stdout.write(JSON.stringify({
              flags: comparison.rows[0].flags.map((flag) => flag.code),
              fileTouchCount: exportRow.file_touch_count,
              readBreadthCount: exportRow.read_breadth_count,
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)

        self.assertNotIn("scout-missing-candidate", parsed["flags"])
        self.assertEqual(parsed["fileTouchCount"], 0)
        self.assertIsNone(parsed["readBreadthCount"])

    def test_session_lifecycle_classifies_live_states(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const now = Date.parse("2026-07-02T12:00:00Z");
            function lifecycle(events) {
              const normalized = context.window.TraceViewer.normalizeEvents(events);
              const last = normalized.filter((event) => Number.isFinite(event._time_ms)).pop();
              return context.window.TraceViewer.sessionLifecycle(normalized, last ? last._time_ms : NaN, now);
            }
            function lifecycleWithThreshold(events, staleAfterMs) {
              const normalized = context.window.TraceViewer.normalizeEvents(events);
              const last = normalized.filter((event) => Number.isFinite(event._time_ms)).pop();
              return context.window.TraceViewer.sessionLifecycle(normalized, last ? last._time_ms : NaN, now, staleAfterMs);
            }

            const oldLiveEvents = [
              { type: "thread.started", _captured_at: "2026-07-02T11:54:00Z" },
              { type: "item.completed", _captured_at: "2026-07-02T11:55:00Z", item: { type: "agent_message", text: "waiting" } },
            ];

            process.stdout.write(JSON.stringify({
              completed: lifecycle([
                { type: "thread.started", _captured_at: "2026-07-02T11:59:00Z" },
                { type: "turn.completed", _captured_at: "2026-07-02T11:59:30Z" },
              ]),
              running: lifecycle([
                { type: "thread.started", _captured_at: "2026-07-02T11:59:20Z" },
                { type: "item.completed", _captured_at: "2026-07-02T11:59:30Z", item: { type: "agent_message", text: "still working" } },
              ]),
              stale: lifecycle(oldLiveEvents),
              staleWithWideThreshold: lifecycleWithThreshold(oldLiveEvents, 600000),
              failed: lifecycle([
                { type: "thread.started", _captured_at: "2026-07-02T11:59:00Z" },
                { type: "item.failed", _captured_at: "2026-07-02T11:59:40Z", item: { type: "command_execution", status: "failed" } },
              ]),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)

        self.assertEqual(parsed["completed"]["state"], "completed")
        self.assertEqual(parsed["running"]["state"], "running")
        self.assertEqual(parsed["running"]["detail"], "Last update 30s ago")
        self.assertEqual(parsed["stale"]["state"], "stale")
        self.assertEqual(parsed["stale"]["detail"], "No update for 5m")
        self.assertEqual(parsed["staleWithWideThreshold"]["state"], "running")
        self.assertEqual(parsed["staleWithWideThreshold"]["detail"], "Last update 5m ago")
        self.assertEqual(parsed["failed"]["state"], "failed")

    def test_codex_session_lifecycle_never_uses_terminal_completion(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const api = context.window.TraceViewer;
            const now = Date.parse("2026-07-02T12:00:00Z");
            const recent = {
              traceMeta: { sourceKind: "codex-session" },
              lastEventMs: Date.parse("2026-07-02T11:59:30Z"),
              events: [{ type: "turn.completed", _time_ms: Date.parse("2026-07-02T11:59:30Z") }],
            };
            const old = {
              traceMeta: { sourceKind: "codex-session" },
              lastEventMs: Date.parse("2026-07-02T11:55:00Z"),
              events: [{ type: "turn.completed", _time_ms: Date.parse("2026-07-02T11:55:00Z") }],
            };
            process.stdout.write(JSON.stringify({
              recent: api.codexSessionLifecycle(recent, now, 120000),
              old: api.codexSessionLifecycle(old, now, 120000),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)
        self.assertEqual(parsed["recent"]["state"], "running")
        self.assertEqual(parsed["recent"]["label"], "Active")
        self.assertEqual(parsed["old"]["state"], "stale")
        self.assertEqual(parsed["old"]["label"], "Idle")
        self.assertIn("Idle since", parsed["old"]["detail"])

    def test_attention_counts_name_desktop_idle_separately_from_stale(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });
            const api = context.window.TraceViewer;
            const counts = api.lifecycleCounts([
              { lifecycle: { state: "stale", label: "Idle" } },
              { lifecycle: { state: "stale", label: "Stale" } },
            ]);
            process.stdout.write(JSON.stringify({
              counts,
              title: api.attentionTitle(counts),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)
        self.assertEqual(parsed["counts"]["idle"], 1)
        self.assertEqual(parsed["counts"]["stale"], 1)
        self.assertEqual(parsed["title"], "[1 idle] Codex Trace Viewer")

    def test_view_presets_hide_noisy_panels(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const api = context.window.TraceViewer;
            process.stdout.write(JSON.stringify({
              fallback: api.normalizeViewPreset("nope"),
              liveTrend: api.panelVisibleForPreset("trendPanel", "live"),
              liveTimeline: api.panelVisibleForPreset("timelinePanel", "live"),
              performanceTimeline: api.panelVisibleForPreset("timelinePanel", "performance"),
              performancePanel: api.panelVisibleForPreset("performancePanel", "performance"),
              reviewDistribution: api.panelVisibleForPreset("distributionPanel", "review"),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)
        self.assertEqual(parsed["fallback"], "review")
        self.assertFalse(parsed["liveTrend"])
        self.assertTrue(parsed["liveTimeline"])
        self.assertFalse(parsed["performanceTimeline"])
        self.assertTrue(parsed["performancePanel"])
        self.assertTrue(parsed["reviewDistribution"])

    def test_usage_telemetry_distinguishes_reported_pending_and_missing(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const reported = context.window.TraceViewer.usageTelemetry(
              [{ type: "turn.completed", usage: { input_tokens: 1200, output_tokens: 300 } }],
              { input_tokens: 1200, output_tokens: 300, cached_input_tokens: 200 },
              { state: "completed" }
            );
            const partial = context.window.TraceViewer.usageTelemetry(
              [{ type: "turn.completed", usage: { input_tokens: 1000, output_tokens: 100 } }],
              { input_tokens: 1000, output_tokens: 100 },
              { state: "running" }
            );
            const pending = context.window.TraceViewer.usageTelemetry(
              [{ type: "thread.started" }],
              {},
              { state: "running" }
            );
            const missing = context.window.TraceViewer.usageTelemetry(
              [{ type: "turn.completed" }],
              {},
              { state: "completed" }
            );
            process.stdout.write(JSON.stringify({ reported, partial, pending, missing }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)

        self.assertEqual(parsed["reported"]["state"], "reported")
        self.assertEqual(parsed["reported"]["label"], "Reported")
        self.assertEqual(parsed["reported"]["totalTokens"], 1500)
        self.assertEqual(parsed["reported"]["usageEventCount"], 1)
        self.assertEqual(parsed["partial"]["state"], "partial")
        self.assertIn("active run may change", parsed["partial"]["detail"])
        self.assertEqual(parsed["pending"]["state"], "pending")
        self.assertEqual(parsed["pending"]["valueLabel"], "Pending")
        self.assertIn("turn completes", parsed["pending"]["detail"])
        self.assertEqual(parsed["missing"]["state"], "missing")
        self.assertEqual(parsed["missing"]["valueLabel"], "Unreported")
        self.assertIn("No usage object", parsed["missing"]["detail"])

    def test_trend_json_payloads_are_normalized_for_viewer(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const comparison = {
              schema_version: "codex.trace.performance.compare.v1",
              generated_at: "2026-07-02T00:00:00+00:00",
              run_count: 2,
              totals: {
                duration_ms: 720000,
                total_tokens: 2350,
                input_tokens: 2000,
                output_tokens: 350,
                cached_input_tokens: 0,
                subagent_count: 1,
                command_count: 1,
                completed_command_count: 1,
                tokens_per_command: 2350,
                reported_usage_runs: 2,
                pending_usage_runs: 0,
                missing_usage_runs: 0,
                flagged_runs: 1,
                flag_counts: { slow: 1 },
              },
              leaders: {
                longest_duration: { id: "slow", value: 540000 },
                most_tokens: { id: "slow", value: 1800 },
                most_subagents: { id: "slow", value: 1 },
                most_commands: { id: "fast", value: 1 },
              },
              rows: [
                { id: "fast", total_tokens: 550, subagent_count: 0, command_count: 1, completed_command_count: 1 },
                { id: "slow", total_tokens: 1800, subagent_count: 1, command_count: 0, completed_command_count: 0 },
              ],
            };
            const trends = {
              schema_version: "codex.trace.performance.trends.v1",
              generated_at: "2026-07-03T00:00:00+00:00",
              snapshot_count: 2,
              snapshots: [
                {
                  id: "first",
                  source: "first.json",
                  generated_at: "2026-07-01T00:00:00+00:00",
                  run_count: 1,
                  duration_ms: 8000,
                  total_tokens: 550,
                  input_tokens: 500,
                  output_tokens: 50,
                  cached_input_tokens: 0,
                  subagent_count: 0,
                  command_count: 1,
                  completed_command_count: 1,
                  tokens_per_command: 550,
                  estimated_spawn_overhead_tokens: null,
                  spawn_overhead_sample_count: 1,
                  reported_usage_runs: 1,
                  pending_usage_runs: 0,
                  missing_usage_runs: 0,
                  flagged_runs: 0,
                  flag_counts: {},
                  longest_duration_id: "fast",
                  most_tokens_id: "fast",
                  most_subagents_id: "",
                  most_commands_id: "fast",
                  delta: { run_count: 0, duration_ms: 0, total_tokens: 0, subagent_count: 0, command_count: 0, completed_command_count: 0, flagged_runs: 0, flag_counts: {} },
                },
                {
                  id: "second",
                  source: "second.json",
                  generated_at: "2026-07-02T00:00:00+00:00",
                  run_count: 2,
                  duration_ms: 720000,
                  total_tokens: 2350,
                  input_tokens: 2000,
                  output_tokens: 350,
                  cached_input_tokens: 0,
                  subagent_count: 1,
                  command_count: 1,
                  completed_command_count: 1,
                  tokens_per_command: 2350,
                  estimated_spawn_overhead_tokens: 1250,
                  spawn_overhead_sample_count: 2,
                  reported_usage_runs: 2,
                  pending_usage_runs: 0,
                  missing_usage_runs: 0,
                  flagged_runs: 1,
                  flag_counts: { slow: 1 },
                  longest_duration_id: "slow",
                  most_tokens_id: "slow",
                  most_subagents_id: "slow",
                  most_commands_id: "fast",
                  delta: { run_count: 1, duration_ms: 712000, total_tokens: 1800, subagent_count: 1, command_count: 0, completed_command_count: 0, flagged_runs: 1, flag_counts: { slow: 1 } },
                },
              ],
              summary: {
                first_snapshot: "first",
                latest_snapshot: "second",
                run_count_delta: 1,
                duration_ms_delta: 712000,
                total_tokens_delta: 1800,
                subagent_count_delta: 1,
                command_count_delta: 0,
                completed_command_count_delta: 0,
                estimated_spawn_overhead_tokens: 1250,
                spawn_overhead_sample_count: 2,
                flagged_runs_delta: 1,
                flag_counts_delta: { slow: 1 },
              },
            };
            const fromComparison = context.window.TraceViewer.trendReportFromPayload(comparison, "comparison", "Comparison", "comparison.json");
            const fromTrends = context.window.TraceViewer.trendReportFromPayload(trends, "trends", "Trends", "trends.json");
            process.stdout.write(JSON.stringify({
              comparisonSnapshotCount: fromComparison.snapshots.length,
              comparisonSource: fromComparison.snapshots[0].source,
              comparisonTokens: fromComparison.snapshots[0].totalTokens,
              comparisonFlagged: fromComparison.snapshots[0].flaggedRuns,
              comparisonFlagCounts: fromComparison.snapshots[0].flagCounts,
              comparisonMostTokens: fromComparison.snapshots[0].mostTokensId,
              comparisonSpawnOverhead: fromComparison.summary.estimatedSpawnOverheadTokens,
              comparisonSpawnSampleCount: fromComparison.summary.spawnOverheadSampleCount,
              trendsSnapshotCount: fromTrends.snapshots.length,
              trendsLatest: fromTrends.summary.latestSnapshot,
              trendsDelta: fromTrends.summary.totalTokensDelta,
              trendsFlagged: fromTrends.snapshots[1].flaggedRuns,
              trendsFlagCounts: fromTrends.snapshots[1].flagCounts,
              trendsFlagCountDelta: fromTrends.summary.flagCountsDelta,
              trendsFlaggedDelta: fromTrends.summary.flaggedRunsDelta,
              trendsSpawnOverhead: fromTrends.summary.estimatedSpawnOverheadTokens,
              trendsSpawnSampleCount: fromTrends.summary.spawnOverheadSampleCount,
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)

        self.assertEqual(parsed["comparisonSnapshotCount"], 1)
        self.assertEqual(parsed["comparisonSource"], "comparison.json")
        self.assertEqual(parsed["comparisonTokens"], 2350)
        self.assertEqual(parsed["comparisonFlagged"], 1)
        self.assertEqual(parsed["comparisonFlagCounts"], {"slow": 1})
        self.assertEqual(parsed["comparisonMostTokens"], "slow")
        self.assertEqual(parsed["comparisonSpawnOverhead"], 1250)
        self.assertEqual(parsed["comparisonSpawnSampleCount"], 2)
        self.assertEqual(parsed["trendsSnapshotCount"], 2)
        self.assertEqual(parsed["trendsLatest"], "second")
        self.assertEqual(parsed["trendsDelta"], 1800)
        self.assertEqual(parsed["trendsFlagged"], 1)
        self.assertEqual(parsed["trendsFlagCounts"], {"slow": 1})
        self.assertEqual(parsed["trendsFlagCountDelta"], {"slow": 1})
        self.assertEqual(parsed["trendsFlaggedDelta"], 1)
        self.assertEqual(parsed["trendsSpawnOverhead"], 1250)
        self.assertEqual(parsed["trendsSpawnSampleCount"], 2)

    def test_desktop_turn_overview_uses_turn_bars_for_codex_sessions(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const start = Date.parse("2026-07-02T10:00:00Z");
            function event(type, index, offsetMs) {
              return { type, _index: index, _time_ms: start + offsetMs };
            }
            function run(events) {
              return {
                events,
                traceMeta: { sourceKind: "codex-session" },
                timelineMode: "time",
                timelineStartMs: start,
                timelineDurationMs: 60 * 60 * 1000,
              };
            }
            const small = [
              event("turn.started", 0, 0),
              event("turn.completed", 1, 60 * 1000),
            ];
            const large = [event("turn.started", 0, 0)];
            for (let index = 1; index < 1000; index += 1) {
              large.push(event("item.completed", index, index * 100));
            }
            large.push(event("turn.completed", 1000, 30 * 60 * 1000));
            const smallSummary = context.window.TraceViewer.timelineSpanBars(run(small));
            const largeSummary = context.window.TraceViewer.timelineSpanBars(run(large));
            const largeTurns = context.window.TraceViewer.desktopTurnSummaries(run(large));
            process.stdout.write(JSON.stringify({
              smallKind: smallSummary.kind,
              smallBars: smallSummary.bars.map((bar) => bar.kind),
              largeKind: largeSummary.kind,
              largeBars: largeSummary.bars.map((bar) => ({
                kind: bar.kind,
                eventCount: bar.eventCount,
                densityLevel: bar.densityLevel,
              })),
              largeTurns: largeTurns.map((turn) => ({
                number: turn.number,
                eventCount: turn.eventCount,
                eventLabel: turn.eventLabel,
                durationLabel: turn.durationLabel,
              })),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)

        self.assertEqual(parsed["smallKind"], "desktop-turns")
        self.assertEqual(parsed["smallBars"], ["desktop-turn"])
        self.assertEqual(parsed["largeKind"], "desktop-turns")
        self.assertEqual(parsed["largeBars"], [{"kind": "desktop-turn", "eventCount": 1001, "densityLevel": 5}])
        self.assertEqual(parsed["largeTurns"], [{"number": 1, "eventCount": 1001, "eventLabel": "1K events", "durationLabel": "30:00"}])

    def test_desktop_turn_overview_keeps_significant_turns_only(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const start = Date.parse("2026-07-02T10:00:00Z");
            let index = 0;
            const events = [];
            function push(type, offsetMs, actor = "main", item = {}) {
              events.push(Object.assign({ type, _index: index, _time_ms: start + offsetMs, _actor: actor }, item));
              index += 1;
            }
            const hour = 60 * 60 * 1000;
            const minute = 60 * 1000;
            for (let turn = 0; turn < 30; turn += 1) {
                const turnStart = turn * hour;
                push("turn.started", turnStart);
                const highSignal = turn % 7 === 0 || turn >= 24;
                const eventTotal = highSignal ? 60 : 4;
                for (let item = 1; item <= eventTotal; item += 1) {
                  const actor = turn === 29 ? "files" : highSignal && item % 2 === 0 ? "tool" : "main";
                  const payload =
                    actor === "tool"
                      ? { item: { type: "command_execution" } }
                      : actor === "files"
                        ? { item: { type: "file_change", path: `tools/file-${turn}-${item}.js` } }
                        : {};
                  push("item.completed", turnStart + item * 1000, actor, payload);
                }
                if (turn >= 24) {
                  push("item.completed", turnStart + 62000, "files", { item: { type: "file_change", path: `tools/file-${turn}.js` } });
                }
                push("turn.completed", turnStart + 2 * minute);
            }
            const run = {
              events,
              traceMeta: { sourceKind: "codex-session" },
              timelineMode: "time",
              timelineStartMs: start,
              timelineDurationMs: 30 * hour,
            };
            const summary = context.window.TraceViewer.timelineSpanBars(run);
            const lane = summary.lanes[0];
            const layout = context.window.TraceViewer.layoutSpanBarsForLane(lane.bars, { disableClustering: lane.disableClustering });
            process.stdout.write(JSON.stringify({
              kind: summary.kind,
              activeTimeAxis: summary.activeTimeAxis,
              hiddenIdleMs: summary.hiddenIdleMs,
              totalTurnCount: summary.totalTurnCount,
              hiddenLowSignalTurns: summary.hiddenLowSignalTurns,
              rawBars: summary.bars.length,
              disableClustering: Boolean(lane.disableClustering),
              renderedBars: layout.bars.map((bar) => ({
                kind: bar.kind,
                label: bar.label,
                agentType: bar.agentType,
                eventCount: bar.eventCount,
              })),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)

        self.assertEqual(parsed["kind"], "desktop-turns")
        self.assertTrue(parsed["activeTimeAxis"])
        self.assertGreater(parsed["hiddenIdleMs"], 0)
        self.assertEqual(parsed["totalTurnCount"], 30)
        self.assertEqual(parsed["hiddenLowSignalTurns"], 14)
        self.assertEqual(parsed["rawBars"], 16)
        self.assertFalse(parsed["disableClustering"])
        self.assertEqual(len(parsed["renderedBars"]), 16)
        self.assertEqual({row["agentType"] for row in parsed["renderedBars"]}, {"main"})

    def test_turn_scoped_timeline_separates_model_tool_and_file_activity(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const start = Date.parse("2026-07-02T10:00:00Z");
            function event(type, index, offsetMs, actor, item = {}) {
              return Object.assign({ type, _index: index, _time_ms: start + offsetMs, _actor: actor || "main" }, item);
            }
            const turn = {
              number: 7,
              title: "修复 timeline 选择状态",
              startMs: start,
              endMs: start + 120000,
              durationMs: 120000,
              eventCount: 8,
              targetIndex: 5,
            };
            const run = {
              traceMeta: { sourceKind: "codex-session" },
              timelineMode: "time",
              timelineStartMs: start,
              timelineDurationMs: 120000,
              runtimes: [
                { actor: "main", model: "gpt-5.5", reasoning: "xhigh" },
                { actor: "explorer", model: "gpt-5.4-mini", reasoning: "low" },
              ],
              turns: 1,
              turnSummaries: [turn],
              _turnScoped: true,
              _selectedTurn: turn,
              events: [
                event("turn.started", 0, 0, "main"),
                event("item.completed", 1, 10000, "main", { item: { type: "agent_message", text: "working" } }),
                event("item.started", 2, 20000, "tool", { item: { type: "command_execution", command: "python -m unittest" } }),
                event("item.completed", 3, 30000, "tool", { item: { type: "command_execution", status: "completed" } }),
                event("item.completed", 4, 50000, "files", { item: { type: "file_change", path: "tools/app.js" } }),
                event("item.completed", 5, 60000, "main", {
                  _collab_actor: "explorer",
                  item: { type: "collab_tool_call", tool: "spawn_agent", receiver_thread_ids: ["exp"], status: "completed" },
                }),
                event("item.completed", 6, 90000, "main", {
                  _collab_actor: "explorer",
                  item: { type: "collab_tool_call", tool: "wait", receiver_thread_ids: ["exp"], status: "completed" },
                }),
                event("turn.completed", 7, 120000, "main"),
              ],
            };
            const summary = context.window.TraceViewer.timelineSpanBars(run);
            process.stdout.write(JSON.stringify({
              kind: summary.kind,
              lanes: summary.lanes.map((lane) => ({
                label: lane.label,
                detail: lane.detail,
                bars: lane.bars.map((bar) => ({ kind: bar.kind, label: bar.label, displayLabel: bar.displayLabel, eventCount: bar.eventCount })),
              })),
              eventsLegend: context.window.TraceViewer.timelineLegendItemsForEvents(run, run.events).map((item) => item.type),
              spansLegend: context.window.TraceViewer.timelineLegendItemsForSpanSummary(summary).map((item) => item.type),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)

        self.assertEqual(parsed["kind"], "turn-detail")
        main_lane = next(row for row in parsed["lanes"] if row["label"] == "Main")
        self.assertEqual(main_lane["detail"], "gpt-5.5 · xhigh")
        self.assertGreater(len(main_lane["bars"]), 1)
        self.assertIn("model-activity", [row["kind"] for row in main_lane["bars"]])
        self.assertNotIn("tool-activity", [row["kind"] for row in main_lane["bars"]])
        self.assertNotIn("file-activity", [row["kind"] for row in main_lane["bars"]])
        self.assertIn("Main model", [row["label"] for row in main_lane["bars"]])
        tool_lane = next(row for row in parsed["lanes"] if row["label"] == "Tool calls")
        self.assertEqual(tool_lane["detail"], "")
        self.assertEqual({row["kind"] for row in tool_lane["bars"]}, {"tool-activity"})
        file_lane = next(row for row in parsed["lanes"] if row["label"] == "File changes")
        self.assertEqual(file_lane["detail"], "")
        self.assertEqual({row["kind"] for row in file_lane["bars"]}, {"file-activity"})
        explorer_lane = next(row for row in parsed["lanes"] if row["label"].startswith("Explorer"))
        self.assertEqual(explorer_lane["detail"], "gpt-5.4-mini · low")
        self.assertEqual(explorer_lane["bars"][0]["kind"], "subagent-run")
        self.assertEqual(explorer_lane["bars"][0]["label"], "Explorer run")
        self.assertEqual(set(parsed["eventsLegend"]), set(parsed["spansLegend"]))
        self.assertIn("tool", parsed["eventsLegend"])
        self.assertIn("files", parsed["eventsLegend"])

    def test_turn_scoped_model_spans_split_by_agent_type(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const start = Date.parse("2026-07-05T06:07:00Z");
            const turn = { startMs: start, endMs: start + 180000 };
            function event(type, index, offsetMs, actor, extra = {}) {
              return Object.assign({
                type,
                _index: index,
                _time_ms: start + offsetMs,
                _actor: actor,
                item: { type: "agent_message", status: "completed", text: actor + " work" },
              }, extra);
            }
            const run = {
              traceMeta: { sourceKind: "codex-session" },
              timelineMode: "time",
              timelineStartMs: start,
              timelineDurationMs: 180000,
              runtimes: [
                { actor: "main", model: "gpt-5.5", reasoning: "xhigh" },
                { actor: "reviewer", model: "gpt-5.4", reasoning: "high" },
                { actor: "mech-executor", model: "gpt-5.4-mini", reasoning: "medium" },
                { actor: "explorer", model: "gpt-5.4-mini", reasoning: "low" },
              ],
              _turnScoped: true,
              _selectedTurn: turn,
              events: [
                event("item.completed", 0, 10000, "main"),
                event("item.completed", 1, 20000, "reviewer"),
                event("item.completed", 2, 30000, "mech-executor"),
                event("item.completed", 3, 40000, "explorer"),
              ],
            };
            const summary = context.window.TraceViewer.timelineSpanBars(run);
            process.stdout.write(JSON.stringify(summary.lanes.map((lane) => ({
              label: lane.label,
              detail: lane.detail,
              bars: lane.bars.map((bar) => ({ label: bar.label, agentType: bar.agentType, kind: bar.kind, effortClass: bar.effortClass, modelLabel: bar.modelLabel })),
            }))));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        lanes = json.loads(completed.stdout)

        labels = [lane["label"] for lane in lanes]
        self.assertIn("Main", labels)
        self.assertIn("Reviewer", labels)
        self.assertIn("Mech Executor", labels)
        self.assertIn("Explorer", labels)
        by_label = {lane["label"]: lane for lane in lanes}
        self.assertEqual(by_label["Main"]["detail"], "gpt-5.5 · xhigh")
        self.assertEqual(by_label["Reviewer"]["detail"], "gpt-5.4 · high")
        self.assertEqual(by_label["Mech Executor"]["detail"], "gpt-5.4-mini · medium")
        self.assertEqual(by_label["Explorer"]["detail"], "gpt-5.4-mini · low")
        self.assertEqual(by_label["Main"]["bars"][0]["agentType"], "main")
        self.assertEqual(by_label["Main"]["bars"][0]["effortClass"], "effort-xhigh")
        self.assertEqual(by_label["Main"]["bars"][0]["modelLabel"], "gpt-5.5 · xhigh")
        self.assertEqual(by_label["Reviewer"]["bars"][0]["agentType"], "reviewer")
        self.assertEqual(by_label["Reviewer"]["bars"][0]["effortClass"], "effort-high")
        self.assertEqual(by_label["Mech Executor"]["bars"][0]["agentType"], "mech-executor")
        self.assertEqual(by_label["Mech Executor"]["bars"][0]["effortClass"], "effort-medium")
        self.assertEqual(by_label["Explorer"]["bars"][0]["agentType"], "explorer")
        self.assertEqual(by_label["Explorer"]["bars"][0]["effortClass"], "effort-low")

    def test_turn_scoped_model_spans_do_not_collapse_long_turn_envelope(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const start = Date.parse("2026-07-05T06:07:00Z");
            const turn = { startMs: start, endMs: start + 32 * 60 * 1000 + 17000 };
            const events = [];
            let index = 0;
            function push(offsetMs, itemType, text = "") {
              events.push({
                type: itemType === "turn.started" || itemType === "turn.completed" ? itemType : "item.completed",
                _index: index++,
                _time_ms: start + offsetMs,
                _actor: "main",
                item: itemType === "turn.started" || itemType === "turn.completed" ? {} : { type: itemType, status: "completed", text },
              });
            }
            push(0, "turn.started");
            for (let offset = 30000; offset <= 30 * 60 * 1000; offset += 30000) {
              push(offset, offset % 90000 === 0 ? "token_count" : "plan_update", "step");
            }
            push(32 * 60 * 1000 + 17000, "turn.completed");

            const bars = context.window.TraceViewer.desktopTurnActivitySpanBars(events, turn, "model");
            process.stdout.write(JSON.stringify({
              count: bars.length,
              labels: Array.from(new Set(bars.map((bar) => bar.label))),
              maxDurationMs: Math.max(...bars.map((bar) => bar.endMs - bar.startMs)),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)

        self.assertGreater(parsed["count"], 3)
        self.assertLess(parsed["count"], 12)
        self.assertEqual(parsed["labels"], ["Main model"])
        self.assertLess(parsed["maxDurationMs"], 6 * 60 * 1000)

    def test_turn_scoped_file_activity_groups_by_directory(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const api = context.window.TraceViewer;
            const start = Date.parse("2026-07-02T10:00:00Z");
            const turn = { startMs: start, endMs: start + 120000 };
            function file(index, offsetMs, path) {
              return {
                type: "item.completed",
                _index: index,
                _time_ms: start + offsetMs,
                _actor: "files",
                item: { type: "file_change", path },
              };
            }
            const bars = api.desktopTurnActivitySpanBars(
              [
                file(1, 10000, "tools/app.js"),
                file(2, 14000, "tools/styles.css"),
                file(3, 26000, "tests/test_app.py"),
              ],
              turn,
              "file"
            );
            process.stdout.write(JSON.stringify(bars.map((bar) => ({
              label: bar.label,
              detail: bar.detail,
              eventLabel: bar.eventLabel,
              secondaryLabel: bar.secondaryLabel,
            }))));
            """
        )
        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True)
        parsed = json.loads(output)

        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["label"], "3 files")
        self.assertEqual(parsed[0]["eventLabel"], "3 files")
        self.assertEqual(parsed[0]["secondaryLabel"], "2 dirs")
        self.assertIn("3 events", parsed[0]["detail"])

    def test_execution_timeline_contract_keeps_file_activity_semantic_items_below_cluster_threshold(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const api = context.window.TraceViewer;
            const start = Date.parse("2026-07-02T10:00:00Z");
            const turn = { startMs: start, endMs: start + 120000 };
            function file(index, offsetMs) {
              return {
                type: "item.completed",
                _index: index,
                _time_ms: start + offsetMs,
                _actor: "files",
                item: { type: "file_change", path: `tools/codex-trace-viewer/file-${index}.js` },
              };
            }
            const raw = [];
            for (let i = 0; i < 18; i += 1) raw.push(file(i, 10000 + i * 2500));
            raw.push({ type: "item.completed", _index: 20, _time_ms: start + 70000, _actor: "main", item: { type: "agent_message", text: "done" } });
            const events = api.rebaseTimelineEventsForWindow(raw, turn.startMs, turn.endMs);
            const run = {
              traceMeta: { sourceKind: "codex-session" },
              timelineMode: "time",
              timelineStartMs: turn.startMs,
              timelineDurationMs: turn.endMs - turn.startMs,
              runtimes: [{ actor: "main", model: "gpt-5.5", reasoning: "xhigh" }],
              _turnScoped: true,
              _selectedTurn: turn,
            };
            const items = api.selectedTurnSemanticTimelineItems(events, run);
            const fileItems = items.filter((item) => item._semantic_category === "file");
            const lanes = api.assignLanes(items, "events");
            process.stdout.write(JSON.stringify({
              totalItems: items.length,
              fileItemCount: fileItems.length,
              fileSourceCount: fileItems.reduce((sum, item) => sum + item._semantic_source_count, 0),
              labels: fileItems.map((item) => item._semantic_label),
              lanes: fileItems.map((item) => item._lane_agent_type),
              laneKeys: lanes.map((lane) => lane.key),
              hasSpanGeometry: fileItems.every((item) => item._semantic_end_position > item._semantic_start_position),
              viewAliases: {
                events: api.normalizeTimelineView("events"),
                activity: api.normalizeTimelineView("activity"),
                spans: api.normalizeTimelineView("spans"),
                execution: api.normalizeTimelineView("execution"),
              },
            }));
            """
        )

        output = subprocess.check_output(["node", "-e", script, str(APP_JS)], text=True)
        parsed = json.loads(output)

        self.assertLess(parsed["fileItemCount"], 18)
        self.assertEqual(parsed["fileSourceCount"], 18)
        self.assertEqual(parsed["labels"], ["18 files"])
        self.assertEqual(parsed["lanes"], ["files"])
        self.assertIn("agent:files", parsed["laneKeys"])
        self.assertTrue(parsed["hasSpanGeometry"])
        self.assertEqual(
            parsed["viewAliases"],
            {"events": "execution", "activity": "execution", "spans": "execution", "execution": "execution"},
        )

    def test_turn_scoped_events_rebase_timeline_labels_to_turn_window(self):
        script = textwrap.dedent(
            """
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const sessionStart = Date.parse("2026-07-02T10:00:00Z");
            const turnStart = sessionStart + 62 * 60 * 60 * 1000;
            const turnEnd = turnStart + 5 * 60 * 1000;
            const sourceEvents = [
              { _index: 10, _time_ms: turnStart, _timeline_label: "62:00:00", _timeline_position: 0.9 },
              { _index: 11, _time_ms: turnStart + 150000, _timeline_label: "62:02:30", _timeline_position: 0.95 },
              { _index: 12, _time_ms: turnEnd, _timeline_label: "62:05:00", _timeline_position: 1 },
            ];
            const rebased = context.window.TraceViewer.rebaseTimelineEventsForWindow(sourceEvents, turnStart, turnEnd);
            process.stdout.write(JSON.stringify(rebased.map((event) => ({
              index: event._index,
              label: event._timeline_label,
              position: Number(event._timeline_position.toFixed(3)),
            }))));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)

        self.assertEqual(
            parsed,
            [
                {"index": 10, "label": "00:00", "position": 0},
                {"index": 11, "label": "02:30", "position": 0.5},
                {"index": 12, "label": "05:00", "position": 1},
            ],
        )

    def test_desktop_turn_titles_and_token_deltas(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });

            const start = Date.parse("2026-07-02T10:00:00Z");
            function event(type, index, offsetMs, extra = {}) {
              return Object.assign({ type, _index: index, _time_ms: start + offsetMs }, extra);
            }
            const run = {
              traceMeta: { sourceKind: "codex-session" },
              timelineMode: "time",
              timelineStartMs: start,
              timelineDurationMs: 120000,
              events: [
                event("turn.started", 0, 0),
                event("item.completed", 1, 1000, {
                  rollout_payload_type: "user_message",
                  item: { type: "agent_message", text: "<environment_context>\n# Files mentioned by the user:\n## codex-clipboard-a.png: C:/tmp/a.png\n第一轮真实请求：整理层级关系。" },
                }),
                event("item.completed", 2, 20000, {
                  item: { type: "token_count" },
                  token_total_usage: { input_tokens: 1000, output_tokens: 50 },
                }),
                event("turn.completed", 3, 30000),
                event("turn.started", 4, 40000),
                event("item.completed", 5, 41000, {
                  rollout_payload_type: "user_message",
                  item: { type: "agent_message", text: "# Files mentioned by the user:\n## codex-clipboard-b.png: C:/tmp/b.png\nMy request for Codex:\n第二轮真实请求：修复 token 口径。" },
                }),
                event("item.completed", 6, 70000, {
                  item: { type: "token_count" },
                  token_total_usage: { input_tokens: 1350, output_tokens: 80 },
                }),
                event("item.completed", 7, 75000, {
                  _actor: "files",
                  item: { type: "file_change", path: "tools/codex-trace-viewer/app.js" },
                }),
                event("turn.completed", 8, 80000),
              ],
            };
            const turns = context.window.TraceViewer.desktopTurnSummaries(run);
            process.stdout.write(JSON.stringify(turns.map((turn) => ({
              number: turn.number,
              title: turn.title,
              tokenLabel: turn.tokenLabel,
              eventCount: turn.eventCount,
              fileCount: turn.fileCount,
              coordinationMode: turn.coordinationMode,
            }))));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)

        self.assertEqual(
            parsed,
            [
                {
                    "number": 1,
                    "title": "第一轮真实请求：整理层级关系。",
                    "tokenLabel": "1.1K tok",
                    "eventCount": 4,
                    "fileCount": 0,
                    "coordinationMode": "main-only",
                },
                {
                    "number": 2,
                    "title": "第二轮真实请求：修复 token 口径。",
                    "tokenLabel": "380 tok",
                    "eventCount": 5,
                    "fileCount": 1,
                    "coordinationMode": "execute-only",
                },
            ],
        )

    def test_selected_turn_lazy_detail_uses_turn_endpoint_and_ignores_stale_cache(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const pending = [];
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              fetch(url) {
                return new Promise((resolve) => pending.push({ url: String(url), resolve }));
              },
              window: {
                location: { pathname: "/", href: "http://127.0.0.1:8765/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            context.window.fetch = context.fetch;
            vm.runInNewContext(appCode, context, { filename: appPath });

            (async () => {
              const api = context.window.TraceViewer;
              const state = api.__testState;
              const start = Date.parse("2026-07-05T10:00:00Z");
              const turnA = { number: 1, startMs: start, endMs: start + 60000, targetIndex: 10, title: "Turn A", eventCount: 2 };
              const turnB = { number: 2, startMs: start + 60000, endMs: start + 120000, targetIndex: 20, title: "Turn B", eventCount: 2 };
              const keyA = api.turnKey(turnA);
              const keyB = api.turnKey(turnB);
              const run = {
                id: "run-1",
                source: "session:main.jsonl",
                traceMeta: { sourceKind: "codex-session" },
                turnSummaries: [turnA, turnB],
                events: [],
                eventCount: 4,
                _turnsLoaded: true,
              };
              state.runs = [run];
              state.activeRunId = "";
              state.viewerMeta = { turnEndpoint: "/api/turn/", runEndpoint: "/api/run/" };

              state.selectedTurnKey = keyA;
              const requestA = api.loadSelectedTurnDetails("run-1", keyA);
              state.selectedTurnKey = keyB;
              const requestB = api.loadSelectedTurnDetails("run-1", keyB);
              if (pending.length !== 2) throw new Error(`expected 2 turn requests, got ${pending.length}`);

              pending[1].resolve({
                ok: true,
                json: async () => ({ run: { events: [{ _captured_at: "2026-07-05T10:01:10Z", _actor: "main", marker: "B", item: { type: "agent_message" } }] } }),
              });
              await requestB;
              pending[0].resolve({
                ok: true,
                json: async () => ({ run: { events: [{ _captured_at: "2026-07-05T10:00:10Z", _actor: "main", marker: "A", item: { type: "agent_message" } }] } }),
              });
              await requestA;

              state.selectedTurnKey = keyB;
              const scopedB = api.timelineRunForDisplay(run);
              state.selectedTurnKey = keyA;
              const scopedA = api.timelineRunForDisplay(run);
              process.stdout.write(JSON.stringify({
                urls: pending.map((entry) => entry.url),
                cacheKeys: Object.keys(run._turnEventCache || {}).sort(),
                selectedBMarkers: scopedB.events.map((event) => event.marker),
                selectedAMarkers: scopedA.events.map((event) => event.marker),
                turnBLoaded: scopedB._turnDetailLoaded,
                loadingKey: run._turnDetailsLoadingKey || "",
              }));
            })().catch((error) => {
              console.error(error && error.stack ? error.stack : error);
              process.exit(1);
            });
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)

        self.assertEqual(len(parsed["urls"]), 2)
        self.assertTrue(all("/api/turn/session%3Amain.jsonl?turn=" in url for url in parsed["urls"]))
        self.assertFalse(any("/api/run/" in url for url in parsed["urls"]))
        self.assertEqual(len(parsed["cacheKeys"]), 2)
        self.assertEqual(parsed["selectedBMarkers"], ["B"])
        self.assertEqual(parsed["selectedAMarkers"], ["A"])
        self.assertTrue(parsed["turnBLoaded"])
        self.assertEqual(parsed["loadingKey"], "")

    def test_selected_turn_reconciles_when_live_summary_key_changes(self):
        script = textwrap.dedent(
            r"""
            const fs = require("fs");
            const vm = require("vm");
            const appPath = process.argv[1];
            const appCode = fs.readFileSync(appPath, "utf8");
            const context = {
              console,
              setInterval() {},
              clearInterval() {},
              URL,
              window: {
                location: { pathname: "/" },
                sessionStorage: { getItem() { return null; }, setItem() {} },
              },
              document: { addEventListener() {} },
            };
            context.window.window = context.window;
            context.window.document = context.document;
            vm.runInNewContext(appCode, context, { filename: appPath });
            const api = context.window.TraceViewer;
            const state = api.__testState;
            const start = Date.parse("2026-07-05T10:00:00Z");
            const oldTurn = { number: 47, startMs: start, endMs: start + 44000, targetIndex: 44, title: "Live turn", eventCount: 44 };
            const refreshedTurn = { number: 47, startMs: start, endMs: start + 47000, targetIndex: 47, title: "Live turn", eventCount: 47 };
            const run = {
              id: "run-1",
              source: "session:main.jsonl",
              traceMeta: { sourceKind: "codex-session" },
              turnSummaries: [refreshedTurn],
              events: [],
              eventCount: 47,
            };
            state.selectedTurnKey = api.turnKey(oldTurn);
            const matched = api.reconcileSelectedTurnSelection(run, state.selectedTurnKey);
            process.stdout.write(JSON.stringify({
              matchedNumber: matched && matched.number,
              selectedKey: state.selectedTurnKey,
              refreshedKey: api.turnKey(refreshedTurn),
            }));
            """
        )

        completed = subprocess.run(
            ["node", "-e", script, str(APP_JS)],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        parsed = json.loads(completed.stdout)

        self.assertEqual(parsed["matchedNumber"], 47)
        self.assertEqual(parsed["selectedKey"], parsed["refreshedKey"])


if __name__ == "__main__":
    unittest.main()
