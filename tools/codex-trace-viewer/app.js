(function () {
  "use strict";

  const viewerConfig = window.TraceViewerConfig || {};
  const DISTRIBUTION_PALETTE = viewerConfig.distributionPalette || ["#276ef1", "#2f9e44", "#f59f00", "#7950f2", "#0ca6a6", "#6b7280", "#e03131"];
  const AXIS_POSITIONS = viewerConfig.axisPositions || [10, 30, 50, 70, 90];
  const TOOL_ACTORS = new Set(viewerConfig.toolActors || ["shell", "tool", "files", "web"]);
  const VIEWER_VERSION = viewerConfig.viewerVersion || "0.3.0";
  const PARSER_VERSION = viewerConfig.parserVersion || "collab-v2";
  const COMPARISON_SCHEMA_VERSION = viewerConfig.comparisonSchemaVersion || "codex.trace.performance.compare.v1";
  const TREND_SCHEMA_VERSION = viewerConfig.trendSchemaVersion || "codex.trace.performance.trends.v1";
  const VIEW_STATE_KEY = `codex-trace-viewer:${window.location.pathname}`;
  const PROJECT_VISIBILITY_KEY = `codex-trace-viewer-projects:${window.location.pathname}`;
  const DEFAULT_THRESHOLDS = viewerConfig.thresholds || {
    staleAfterMs: 120000,
    comparisonSlowRunMs: 120000,
    comparisonTokenHeavyTokens: 100000,
    idleGapMs: 1000,
    staleOptionsMs: [120000, 300000, 900000, 1800000],
  };
  const DEFAULT_STALE_AFTER_MS = DEFAULT_THRESHOLDS.staleAfterMs;
  const DEFAULT_ROLE_INFERENCE = viewerConfig.roleInference || {
    fallbackRole: "subagent",
    rules: [
      { role: "reviewer", keywords: ["reviewer", "请 review", "review 本次", "审查"] },
      { role: "explorer", keywords: ["只读检查", "best insertion point", "最佳插入点", "推荐插入位置", "explorer"] },
      { role: "mech-executor", keywords: ["docs-only edit", "只能编辑", "make the smallest", "做最小", "definition of done"] },
      { role: "researcher", keywords: ["role: researcher"] },
      { role: "extractor", keywords: ["role: extractor"] },
      { role: "analyst", keywords: ["role: analyst"] },
      { role: "validator", keywords: ["role: validator"] },
      { role: "drafter", keywords: ["role: drafter"] },
      { role: "editor", keywords: ["role: editor"] },
      { role: "fact-checker", keywords: ["role: fact-checker"] },
      { role: "risk-checker", keywords: ["role: risk-checker"] },
      { role: "triager", keywords: ["role: triager"] },
      { role: "state-scout", keywords: ["role: state-scout"] },
      { role: "evidence-mapper", keywords: ["role: evidence-mapper"] },
    ],
  };
  const TIMELINE_CLUSTER_MIN_EVENTS = viewerConfig.timelineClusterMinEvents || 24;
  const TIMELINE_CLUSTER_GAP = viewerConfig.timelineClusterGap || 0.018;
  const TIMELINE_LARGE_EVENT_THRESHOLD = viewerConfig.timelineLargeEventThreshold || 1000;
  const TIMELINE_SPAN_CLUSTER_MIN_BARS = viewerConfig.timelineSpanClusterMinBars || 18;
  const DESKTOP_IDLE_GAP_THRESHOLD_MS = viewerConfig.desktopIdleGapThresholdMs || 5 * 60 * 1000;
  const DESKTOP_ACTIVE_IDLE_GAP_MS = viewerConfig.desktopActiveIdleGapMs || 3 * 60 * 1000;
  const DESKTOP_ACTIVE_SMALL_GAP_MS = viewerConfig.desktopActiveSmallGapMs || 12 * 1000;
  const DESKTOP_OVERVIEW_SIGNIFICANT_TURN_LIMIT = viewerConfig.desktopOverviewSignificantTurnLimit || 16;
  const DETAIL_AUTO_LOAD_EVENT_LIMIT = viewerConfig.detailAutoLoadEventLimit || 750;
  const EVENT_TABLE_ROW_LIMIT = viewerConfig.eventTableRowLimit || 500;
  const SLOW_SEGMENT_MIN_FRACTION = viewerConfig.slowSegmentMinFraction || 0.2;
  const TIMELINE_AGENT_TYPES = viewerConfig.timelineAgentTypes || ["main", "explorer", "mech-executor", "reviewer", "subagent", "tool", "files"];
  const RUN_LAYOUT_PANELS = ["attentionBar", "metricPanel", "rolloutSummaryPanel", "sessionContextPanel", "threadTurnsPanel", "runtimePanel", "delegationPanel", "performancePanel", "timelinePanel", "distributionPanel", "comparisonPanel", "delegationFitPanel", "trendPanel"];
  const timelineModel = window.TraceViewerTimelineModel || {};
  const assignLanes = timelineModel.assignLanes;
  const agentThemeStyle = timelineModel.agentThemeStyle;
  if (typeof assignLanes !== "function" || typeof agentThemeStyle !== "function") {
    throw new Error("TraceViewerTimelineModel.assignLanes and agentThemeStyle are required");
  }
  const stateModule = window.TraceViewerState || {};
  const selectorModule = window.TraceViewerSelectors || {};
  const renderModule = window.TraceViewerRender || {};
  const modelModule = window.TraceViewerModel || {};
  const timelineModule = window.TraceViewerTimeline || {};
  const liveModule = window.TraceViewerLive || {};
  if (typeof stateModule.createInitialState !== "function") {
    throw new Error("TraceViewerState.createInitialState is required");
  }
  if (typeof selectorModule.createSelectors !== "function") {
    throw new Error("TraceViewerSelectors.createSelectors is required");
  }
  if (typeof renderModule.createRenderHelpers !== "function") {
    throw new Error("TraceViewerRender.createRenderHelpers is required");
  }
  if (typeof modelModule.normalizeComparisonSort !== "function") {
    throw new Error("TraceViewerModel.normalizeComparisonSort is required");
  }
  if (typeof timelineModule.createTimelineHelpers !== "function") {
    throw new Error("TraceViewerTimeline.createTimelineHelpers is required");
  }
  if (typeof liveModule.generatedFreshnessLabel !== "function" || typeof liveModule.endpointUrl !== "function") {
    throw new Error("TraceViewerLive generatedFreshnessLabel and endpointUrl are required");
  }
  const RUN_LAYOUT_ORDERS = {
    live: {
      attentionBar: 10,
      timelinePanel: 20,
      metricPanel: 30,
      runtimePanel: 40,
      delegationPanel: 50,
      performancePanel: 60,
      distributionPanel: 70,
      comparisonPanel: 90,
      delegationFitPanel: 95,
      trendPanel: 100,
    },
    review: {
      attentionBar: 10,
      metricPanel: 20,
      runtimePanel: 30,
      timelinePanel: 40,
      delegationPanel: 50,
      performancePanel: 60,
      distributionPanel: 70,
      comparisonPanel: 90,
      delegationFitPanel: 95,
      trendPanel: 100,
    },
    desktop: {
      attentionBar: 10,
      sessionContextPanel: 20,
      threadTurnsPanel: 30,
      metricPanel: 40,
      runtimePanel: 50,
      timelinePanel: 60,
      delegationPanel: 70,
      distributionPanel: 80,
      comparisonPanel: 90,
      delegationFitPanel: 95,
      trendPanel: 100,
    },
  };
  const VIEW_PRESET_HIDDEN_PANELS = {
    live: ["trendPanel", "performancePanel", "distributionPanel"],
    review: [],
    performance: ["timelinePanel", "distributionPanel"],
  };
  const VIEW_PRESET_PANELS = ["metricPanel", "comparisonPanel", "delegationFitPanel", "trendPanel", "runtimePanel", "delegationPanel", "performancePanel", "timelinePanel", "distributionPanel"];
  const EVENT_DETAIL_PANELS = ["timeline", "distribution", "inspector"];
  const TURN_DETAIL_PANELS = ["threadTurns", "runtime", "delegation", "performance", "timeline", "distribution", "inspector"];
  const RUN_SELECTION_PANELS = ["attention", "runs", "metrics", "rolloutSummary", "sessionContext", "threadTurns", "sessionComparison", "delegationFit", "runtime", "delegation", "performance", "timeline", "distribution", "inspector"];
  const LIVE_INDEX_PANELS = ["attention", "runs", "metrics", "rolloutSummary", "sessionComparison", "delegationFit"];
  const SAMPLE_AGENT_PROFILES = {
    main: { model: "gpt-5.5", reasoning: "high", source: "demo" },
    explorer: { model: "gpt-5.4-mini", reasoning: "low", source: "demo" },
    "mech-executor": { model: "gpt-5.4-mini", reasoning: "medium", source: "demo" },
    reviewer: { model: "gpt-5.4", reasoning: "high", source: "demo" },
  };
  const selectors = selectorModule.createSelectors({
    viewPresetHiddenPanels: VIEW_PRESET_HIDDEN_PANELS,
    timelineAgentTypes: TIMELINE_AGENT_TYPES,
    liveIndexPanels: LIVE_INDEX_PANELS,
  });
  const liveIndexRenderPanels = selectors.liveIndexRenderPanels;
  const normalizeViewPreset = selectors.normalizeViewPreset;
  const normalizeTimelineView = selectors.normalizeTimelineView;
  const normalizeTimelineAgentFilter = selectors.normalizeTimelineAgentFilter;
  const panelVisibleForPreset = selectors.panelVisibleForPreset;
  const renderHelpers = renderModule.createRenderHelpers({
    escapeHtml,
    formatNumber,
    formatCompactNumber,
    sourceKindLabel,
    runGroupSourceSummary,
    sessionLifecycle,
    runCardEventSummary,
    runUsageLabels,
    runSubtitleFromMeta,
    runPromptSummary,
    lifecycleClass,
    laneSummary,
    eventCountForDisplay,
    agentThemeStyle,
    displayEventName,
    displayStatus,
    humanDetail,
    percent,
    compact,
    displayEvidenceType,
    formatElapsed,
    formatTimestamp,
    formatTimelineWallTime,
    formatTimelineWallDateTime,
    isCodexSessionRun,
    timelineEventName,
    titleCase,
    plural,
    agentTypeDisplayName,
  });
  const comparisonInsightsHtml = renderHelpers.comparisonInsightsHtml;
  const comparisonTableHtml = renderHelpers.comparisonTableHtml;
  const delegationFitGridHtml = renderHelpers.delegationFitGridHtml;
  const performanceColumnHtml = renderHelpers.performanceColumnHtml;
  const timelineLegendHtml = renderHelpers.timelineLegendHtml;
  const distributionGridHtml = renderHelpers.distributionGridHtml;
  const eventTableRowsHtml = renderHelpers.eventTableRowsHtml;
  const diagnosticItemHtml = renderHelpers.diagnosticItemHtml;
  const evidenceItemHtml = renderHelpers.evidenceItemHtml;
  const kvHtml = renderHelpers.kvHtml;
  const metricCardsHtml = renderHelpers.metricCardsHtml;
  const rolloutSummaryHtml = renderHelpers.rolloutSummaryHtml;
  const sessionContextHtml = renderHelpers.sessionContextHtml;
  const threadTurnsLoadPromptHtml = renderHelpers.threadTurnsLoadPromptHtml;
  const threadTurnsEmptyHtml = renderHelpers.threadTurnsEmptyHtml;
  const threadTurnsListHtml = renderHelpers.threadTurnsListHtml;
  const timelineClusterTitle = renderHelpers.timelineClusterTitle;
  const renderTimelineAxisTicksHtml = renderHelpers.renderTimelineAxisTicksHtml;
  const coordinationPhaseRows = renderHelpers.coordinationPhaseRows;
  const timelineGridLinesHtml = renderHelpers.timelineGridLinesHtml;
  const normalizeComparisonSort = modelModule.normalizeComparisonSort;
  const normalizeComparisonFilter = modelModule.normalizeComparisonFilter;
  const comparisonRowMatchesFilter = modelModule.comparisonRowMatchesFilter;
  const nextComparisonSort = modelModule.nextComparisonSort;
  const compareComparisonRows = modelModule.compareComparisonRows;
  const timelineHelpers = timelineModule.createTimelineHelpers({
    axisPositions: AXIS_POSITIONS,
    timelineClusterMinEvents: TIMELINE_CLUSTER_MIN_EVENTS,
    timelineClusterGap: TIMELINE_CLUSTER_GAP,
    desktopTurnActivityCategory,
    clamp,
  });
  const desktopTurnDetailGapMs = timelineHelpers.desktopTurnDetailGapMs;
  const desktopTurnDetailMaxGroupMs = timelineHelpers.desktopTurnDetailMaxGroupMs;
  const spanDensityClass = timelineHelpers.spanDensityClass;
  const timelineEventClusterMaxGapMs = timelineHelpers.timelineEventClusterMaxGapMs;
  const timelineClusterGap = timelineHelpers.timelineClusterGap;
  const timelineBandSizeClass = timelineHelpers.timelineBandSizeClass;
  const spanWidthClass = timelineHelpers.spanWidthClass;
  const axisPositionForRatio = timelineHelpers.axisPositionForRatio;
  const generatedFreshnessLabel = liveModule.generatedFreshnessLabel;
  const statusTitle = liveModule.statusTitle;

  const SAMPLE_EVENTS = withRelativeTimes([
    { type: "thread.started", thread_id: "sample-main" },
    { type: "turn.started" },
    { type: "item.completed", item: { id: "plan_1", type: "plan_update", status: "completed", text: "Main thread delegates exploration and mechanical edits." } },
    { type: "SubagentStart", subagent_type: "explorer", thread_id: "sample-explorer" },
    { type: "item.started", thread_label: "explorer", item: { id: "cmd_1", type: "command_execution", command: "rg Subagent workflows scripts", status: "in_progress" } },
    { type: "item.completed", thread_label: "explorer", item: { id: "cmd_1", type: "command_execution", command: "rg Subagent workflows scripts", status: "completed" } },
    { type: "item.completed", thread_label: "explorer", item: { id: "msg_1", type: "agent_message", text: "Found visualization workflow and traced wrapper with file:line references." } },
    { type: "SubagentStop", subagent_type: "explorer", thread_id: "sample-explorer", usage: { input_tokens: 4200, cached_input_tokens: 600, output_tokens: 1400 } },
    { type: "SubagentStart", subagent_type: "mech-executor", thread_id: "sample-mech" },
    { type: "item.completed", thread_label: "mech-executor", item: { id: "edit_1", type: "file_change", path: "COMMANDS.md", status: "completed" } },
    { type: "item.completed", thread_label: "mech-executor", item: { id: "cmd_2", type: "command_execution", command: "python -m unittest tests.test_visualize_codex_jsonl", status: "completed" } },
    { type: "SubagentStop", subagent_type: "mech-executor", thread_id: "sample-mech", usage: { input_tokens: 3100, cached_input_tokens: 500, output_tokens: 2500 } },
    { type: "SubagentStart", subagent_type: "reviewer", thread_id: "sample-reviewer" },
    { type: "item.completed", thread_label: "reviewer", item: { id: "review_1", type: "agent_message", status: "completed", text: "accept: diff is scoped and verification evidence is sufficient." } },
    { type: "SubagentStop", subagent_type: "reviewer", thread_id: "sample-reviewer", usage: { input_tokens: 1200, cached_input_tokens: 241, output_tokens: 900 } },
    { type: "item.completed", item: { id: "msg_2", type: "agent_message", text: "Main thread reviewed diff plus verification evidence and accepted the change." } },
    { type: "turn.completed", usage: { input_tokens: 9932, cached_input_tokens: 1000, output_tokens: 5076, reasoning_output_tokens: 410 } },
  ]);

  const state = stateModule.createInitialState(DEFAULT_STALE_AFTER_MS);

  const els = {};

  function init() {
    cacheElements();
    bindEvents();
    state.viewerMeta = Object.assign({ viewerVersion: VIEWER_VERSION, parserVersion: PARSER_VERSION }, window.__TRACE_VIEWER_META__ || {});
    state.staleAfterMs = thresholdValue("staleAfterMs", DEFAULT_STALE_AFTER_MS);
    state.deepLinkRunId = requestedRunFromUrl();
    restoreViewState();
    restoreProjectVisibility();
    syncStaleThresholdControl();
    syncViewPresetControl();
    setupLiveRefresh();
    if (apiIndexAvailable()) {
      render();
      loadRunIndexFromApi();
      return;
    }
    const embedded = window.__TRACE_VIEWER_EMBEDDED__;
    if (embedded && Array.isArray(embedded.runs)) {
      const sharedProfiles = embedded.agentProfiles || embedded.agent_profiles || {};
      state.agentProfiles = sharedProfiles;
      loadRuns(
        embedded.runs.map((run, index) => {
          const id = run.name || run.id || `embedded-session-${index + 1}`;
          return {
            events: Array.isArray(run.events) ? run.events : [],
            id,
            label: run.label || friendlyName(id),
            source: run.source || id,
            agentProfiles: run.agentProfiles || run.agent_profiles || sharedProfiles,
          };
        })
      );
    } else if (embedded && Array.isArray(embedded.events)) {
      const id = embedded.name || embedded.id || "embedded-session";
      state.agentProfiles = embedded.agentProfiles || embedded.agent_profiles || {};
      loadRun(embedded.events, id, embedded.label || friendlyName(id), embedded.agentProfiles || embedded.agent_profiles || {}, embedded.source || id);
    } else {
      loadSample();
    }
    restoreViewState();
    render();
  }

  function cacheElements() {
    [
      "fileInput",
      "importButton",
      "sampleButton",
      "liveStatus",
      "staleThresholdControl",
      "viewPresetControl",
      "searchInput",
      "statusFilter",
      "refreshButton",
      "projectFilter",
      "runList",
      "loadedSummary",
      "dropZone",
      "workspace",
      "attentionBar",
      "metricPanel",
      "rolloutSummaryPanel",
      "sessionContextPanel",
      "threadTurnsPanel",
      "comparisonPanel",
      "comparisonSubtitle",
      "comparisonInsights",
      "comparisonTable",
      "comparisonStateFilter",
      "comparisonSortField",
      "comparisonSortDirection",
      "comparisonExportButton",
      "comparisonExportLabel",
      "delegationFitPanel",
      "delegationFitSubtitle",
      "delegationFitGrid",
      "markdownExportButton",
      "markdownExportLabel",
      "trendPanel",
      "trendSubtitle",
      "trendInsights",
      "trendTable",
      "runtimePanel",
      "delegationPanel",
      "delegationSubtitle",
      "delegationMap",
      "performancePanel",
      "performanceSubtitle",
      "performanceGrid",
      "timelinePanel",
      "timelineSubtitle",
      "timelineLegend",
      "timelineGrid",
      "timelineTitle",
      "rawEventsButton",
      "densityControl",
      "resetFiltersButton",
      "distributionGrid",
      "distributionPanel",
      "tableToggle",
      "eventTableWrap",
      "eventTableBody",
      "inspectorBody",
      "clearSelection",
      "collapseButton",
      "toggleSidebar",
      "sidebar",
    ].forEach((id) => {
      els[id] = document.getElementById(id);
    });
    els.fileInput.multiple = true;
  }

  function bindEvents() {
    els.importButton.addEventListener("click", () => els.fileInput.click());
    els.fileInput.addEventListener("change", (event) => {
      const files = Array.from((event.target.files && event.target.files) || []);
      if (files.length) readFiles(files);
      event.target.value = "";
    });
    els.sampleButton.addEventListener("click", loadSample);
    els.refreshButton.addEventListener("click", () => {
      if (state.viewerMeta && state.viewerMeta.live) {
        if (apiIndexAvailable()) {
          renderLiveStatus("updating");
          loadRunIndexFromApi({ forceReading: true });
        } else {
          saveViewState();
          window.location.reload();
        }
      } else {
        render();
      }
    });
    els.searchInput.addEventListener("input", (event) => {
      state.query = event.target.value.trim().toLowerCase();
      render(EVENT_DETAIL_PANELS);
    });
    els.statusFilter.addEventListener("change", (event) => {
      state.status = event.target.value;
      render(EVENT_DETAIL_PANELS);
    });
    els.densityControl.addEventListener("change", (event) => {
      state.density = event.target.value;
      renderTimeline();
    });
    if (els.rawEventsButton) {
      els.rawEventsButton.addEventListener("click", () => {
        state.tableOpen = true;
        saveViewState();
        render(["distribution"]);
        if (els.distributionPanel && typeof els.distributionPanel.scrollIntoView === "function") {
          window.setTimeout(() => els.distributionPanel.scrollIntoView({ block: "start", behavior: "smooth" }), 0);
        }
      });
    }
    els.staleThresholdControl.addEventListener("change", (event) => {
      state.staleAfterMs = normalizeStaleAfterMs(event.target.value);
      syncStaleThresholdControl();
      saveViewState();
      render();
    });
    els.viewPresetControl.addEventListener("change", (event) => {
      state.viewPreset = normalizeViewPreset(event.target.value);
      syncViewPresetControl();
      saveViewState();
      render();
    });
    els.comparisonStateFilter.addEventListener("change", (event) => {
      state.comparisonFilter = normalizeComparisonFilter(event.target.value);
      saveViewState();
      renderSessionComparison();
    });
    els.comparisonSortField.addEventListener("change", (event) => {
      const field = event.target.value;
      state.comparisonSort = { field, direction: defaultComparisonDirection(field) };
      saveViewState();
      renderSessionComparison();
    });
    els.comparisonSortDirection.addEventListener("click", () => {
      const sort = normalizeComparisonSort(state.comparisonSort);
      state.comparisonSort = { field: sort.field, direction: sort.direction === "asc" ? "desc" : "asc" };
      saveViewState();
      renderSessionComparison();
    });
    els.comparisonExportButton.addEventListener("click", exportComparisonJson);
    els.markdownExportButton.addEventListener("click", exportActiveRunMarkdown);
    els.resetFiltersButton.addEventListener("click", () => {
      state.query = "";
      state.status = "all";
      state.timelineAgentFilter = "all";
      els.searchInput.value = "";
      els.statusFilter.value = "all";
      render(EVENT_DETAIL_PANELS);
    });
    els.tableToggle.addEventListener("click", () => {
      state.tableOpen = !state.tableOpen;
      renderDistribution();
    });
    els.clearSelection.addEventListener("click", () => {
      clearSelection();
      render(EVENT_DETAIL_PANELS);
    });
    els.collapseButton.addEventListener("click", () => els.sidebar.classList.toggle("is-collapsed"));
    els.toggleSidebar.addEventListener("click", () => els.sidebar.classList.toggle("is-collapsed"));
    if (els.liveStatus) {
      els.liveStatus.addEventListener("click", applyPendingLiveUpdates);
      els.liveStatus.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          applyPendingLiveUpdates();
        }
      });
    }
    els.workspace.addEventListener("scroll", scheduleViewStateSave);
    els.runList.addEventListener("scroll", scheduleViewStateSave);

    ["dragenter", "dragover"].forEach((name) => {
      document.addEventListener(name, (event) => {
        event.preventDefault();
        els.dropZone.classList.add("visible", "dragover");
      });
    });
    ["dragleave", "drop"].forEach((name) => {
      document.addEventListener(name, (event) => {
        event.preventDefault();
        els.dropZone.classList.remove("dragover");
      });
    });
    document.addEventListener("drop", (event) => {
      const files = Array.from((event.dataTransfer && event.dataTransfer.files) || []);
      if (files.length) readFiles(files);
    });
  }

  async function readFiles(files) {
    const inputs = await Promise.all(files.map(readFileAsInput));
    const trends = inputs.filter((input) => input.kind === "trend").map((input) => input.report);
    const runs = inputs.filter((input) => input.kind === "run").map((input) => input.run);
    if (trends.length) loadTrendReports(trends);
    if (runs.length) {
      loadRuns(runs);
    } else {
      render();
    }
  }

  function withRelativeTimes(events) {
    const baseMs = Date.UTC(2026, 6, 2, 9, 0, 0);
    const offsets = [0, 4000, 9000, 18000, 23000, 31000, 37000, 43000, 57000, 65000, 72000, 79000, 94000, 102000, 109000, 122000, 132000];
    return events.map((event, index) => Object.assign({ _captured_at: new Date(baseMs + (offsets[index] || index * 8000)).toISOString() }, event));
  }

  function readFileAsInput(file) {
    return new Promise((resolve) => {
      const reader = new FileReader();
      reader.onload = () => {
        const text = String(reader.result || "");
        const id = file.name.replace(/\.(jsonl|json|txt)$/i, "");
        const json = parseJsonObject(text);
        const trendReport = trendReportFromPayload(json, id, friendlyName(id), file.name);
        if (trendReport) {
          resolve({ kind: "trend", report: trendReport });
          return;
        }
        resolve({ kind: "run", run: { events: parseJsonl(text), id, label: friendlyName(id), source: file.name, agentProfiles: {} } });
      };
      reader.readAsText(file);
    });
  }

  function parseJsonObject(text) {
    try {
      const value = JSON.parse(text);
      return value && typeof value === "object" && !Array.isArray(value) ? value : null;
    } catch (error) {
      return null;
    }
  }

  function loadSample() {
    loadRun(SAMPLE_EVENTS, "sample-subagent-run", "Demo session", SAMPLE_AGENT_PROFILES);
  }

  function loadRun(rawEvents, id, label, agentProfiles, source) {
    loadRuns([{ events: rawEvents, id, label, source, agentProfiles }]);
  }

  function loadRuns(runInputs) {
    if (!runInputs.length) return;
    const seenIds = new Set(state.runs.map((run) => run.id));
    const newRuns = runInputs.map((input, index) => {
      const id = uniqueRunId(input.id || `session-${Date.now()}-${index}`, seenIds);
      const events = normalizeEvents(input.events || []);
      return summarizeRun(events, id, input.label || friendlyName(id), input.agentProfiles || {}, input.source || input.name || id);
    });
    const newIds = new Set(newRuns.map((run) => run.id));
    state.runs = newRuns.concat(state.runs.filter((entry) => !newIds.has(entry.id))).slice(0, 20);
    state.activeRunId = newRuns[0].id;
    resetSelectionForRun(newRuns[0]);
    applyDefaultTimelineView(newRuns[0]);
    selectDeepLinkedRun();
    render();
  }

  function requestedRunFromUrl() {
    try {
      return new URLSearchParams(window.location.search || "").get("run") || "";
    } catch {
      return "";
    }
  }

  function selectDeepLinkedRun() {
    if (!state.deepLinkRunId) return null;
    let requested = String(state.deepLinkRunId);
    try {
      requested = decodeURIComponent(requested);
    } catch {
      // Keep the raw query value if it is already decoded.
    }
    const run = state.runs.find((entry) => entry.id === requested || entry.source === requested || entry.name === requested);
    if (!run) return null;
    selectRun(run);
    return run;
  }

  function apiIndexAvailable() {
    return liveModule.apiIndexAvailable(state.viewerMeta, window.location);
  }

  function liveEndpointUrl(endpoint) {
    return liveModule.endpointUrl(endpoint, window.location.href);
  }

  function scheduleSoon(callback) {
    if (typeof window.setTimeout === "function") {
      window.setTimeout(callback, 0);
      return;
    }
    callback();
  }

  function scheduleIdle(callback, timeout = 700) {
    if (typeof window.requestIdleCallback === "function") {
      window.requestIdleCallback(callback, { timeout });
      return;
    }
    if (typeof window.setTimeout === "function") {
      window.setTimeout(callback, Math.min(timeout, 120));
      return;
    }
    callback();
  }

  async function loadRunIndexFromApi(options = {}) {
    if (!apiIndexAvailable()) return;
    if (state.apiLoading) {
      state.pendingApiRefresh = true;
      if (options && options.forceReading) state.pendingApiRefreshForceReading = true;
      return;
    }
    const forceReading = Boolean(options && options.forceReading);
    state.apiLoading = true;
    state.pendingApiRefresh = false;
    try {
      const response = await fetch(liveEndpointUrl(state.viewerMeta.runsEndpoint), { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json();
      state.agentProfiles = payload.agentProfiles || payload.agent_profiles || state.agentProfiles || {};
      if (payload.meta && typeof payload.meta === "object") {
        state.viewerMeta = Object.assign({}, state.viewerMeta, payload.meta);
      }
      const rows = Array.isArray(payload.runs) ? payload.runs : [];
      const currentActive = state.activeRunId;
      const existing = new Map(state.runs.map((run) => [run.id, run]));
      const previousActive = currentActive ? existing.get(currentActive) : null;
      state.runs = rows.map((row) => mergeIndexedRun(row, existing.get(row.id || row.name || row.source)));
      prunePendingLiveUpdates(new Set(state.runs.map((run) => run.id)));
      selectDeepLinkedRun();
      if (state.runs.length && (!state.activeRunId || !state.runs.some((run) => run.id === state.activeRunId))) {
        state.activeRunId = currentActive && state.runs.some((run) => run.id === currentActive) ? currentActive : state.runs[0].id;
      }
      if (state.activeRunId !== currentActive || !currentActive) {
        applyDefaultTimelineView(activeRun());
      }
      if (state.selectedTurnKey && activeRun() && isCodexSessionRun(activeRun())) {
        maybeLoadRunLevelOfDetail(activeRun());
      }
      refreshActiveSessionRun(activeRun(), previousActive, { forceReading });
      render(liveIndexRenderPanels(currentActive, state.activeRunId));
      prefetchThreadTurns(activeRun());
      renderLiveStatus("ready");
    } catch (error) {
      renderLiveStatus("error");
    } finally {
      state.apiLoading = false;
      if (state.pendingApiRefresh) {
        const nextOptions = { forceReading: Boolean(forceReading || state.pendingApiRefreshForceReading) };
        state.pendingApiRefresh = false;
        state.pendingApiRefreshForceReading = false;
        scheduleSoon(() => loadRunIndexFromApi(nextOptions));
      }
    }
  }

  function refreshActiveSessionRun(run, previousRun, options = {}) {
    if (!run || !isCodexSessionRun(run) || !state.viewerMeta.threadTurnsEndpoint) return;
    const previousModified = Number(previousRun && previousRun.modifiedMs || 0);
    const nextModified = Number(run.modifiedMs || 0);
    const changed = !previousRun || ((nextModified || previousModified) && nextModified !== previousModified);
    const lifecycleState = String((run.lifecycle && run.lifecycle.state) || "").toLowerCase();
    const looksLive = ["running", "waiting", "stale"].includes(lifecycleState) || lifecycleMetricLabel(run.lifecycle || {}) === "Active";
    const hasVisibleThreadState = Boolean(run._turnsLoaded || serverTurnSummaries(run).length || state.selectedTurnKey);
    if (!changed && !looksLive && !(hasVisibleThreadState && !previousRun)) return;
    if (shouldDeferLiveReadingRefresh(run, previousRun, options)) {
      markPendingLiveUpdate(run.id);
      return;
    }
    clearPendingLiveUpdate(run.id);
    loadThreadTurns(run.id, { force: true, quiet: true, liveRefresh: true, forceDetailRefresh: Boolean(options && options.forceReading) });
  }

  function shouldDeferLiveReadingRefresh(run, previousRun, options = {}) {
    if (options && options.forceReading) return false;
    if (!state.viewerMeta || !state.viewerMeta.live || !previousRun || !run) return false;
    if (state.activeRunId !== run.id) return false;
    return !shouldFollowLiveReading(run);
  }

  function shouldFollowLiveReading(run) {
    if (!state.userSelectedRun && !state.selectedTurnKey) return true;
    if (!state.selectedTurnKey) return state.viewPreset === "live";
    const selected = selectedTurnForRun(run);
    const latest = latestTurnForRun(run);
    return Boolean(selected && latest && turnKey(selected) === turnKey(latest));
  }

  function latestTurnForRun(run) {
    const turns = turnSummariesForDisplay(run);
    return turns.length ? turns[turns.length - 1] : null;
  }

  function markPendingLiveUpdate(runId) {
    if (runId) state.pendingLiveRunIds.add(runId);
    renderLiveStatus("ready");
  }

  function clearPendingLiveUpdate(runId) {
    if (runId) state.pendingLiveRunIds.delete(runId);
  }

  function prunePendingLiveUpdates(validRunIds) {
    const valid = validRunIds instanceof Set ? validRunIds : new Set(Array.from(validRunIds || []));
    Array.from(state.pendingLiveRunIds || []).forEach((runId) => {
      if (!valid.has(runId)) state.pendingLiveRunIds.delete(runId);
    });
  }

  function pendingLiveUpdateCountForCurrentView() {
    return liveModule.pendingLiveUpdateCountForCurrentView(state.activeRunId, state.pendingLiveRunIds);
  }

  function applyPendingLiveUpdates() {
    if (!pendingLiveUpdateCountForCurrentView() || !apiIndexAvailable()) return;
    renderLiveStatus("updating");
    loadRunIndexFromApi({ forceReading: true });
  }

  function mergeIndexedRun(row, existing) {
    const id = row.id || row.name || row.source || `session-${Date.now()}`;
    const rowModifiedMs = Number(row.modifiedMs || row.modified_ms || 0);
    const canPreserveLoadedState =
      existing &&
      (existing._detailsLoaded || existing._turnsLoaded) &&
      existing.source === (row.source || existing.source) &&
      (!rowModifiedMs || !existing.modifiedMs || rowModifiedMs === existing.modifiedMs);
    if (canPreserveLoadedState) {
      existing.eventCount = Number(row.eventCount || row.event_count || existing.eventCount || existing.events.length || 0);
      existing.sizeBytes = Number(row.sizeBytes || row.size_bytes || existing.sizeBytes || 0);
      existing.modifiedMs = rowModifiedMs || Number(existing.modifiedMs || 0);
      existing.traceMeta = row.traceMeta || row.trace_meta || existing.traceMeta || {};
      existing.project = row.project || existing.project || projectFromTraceMeta(existing.traceMeta);
      existing.label = row.label || existing.label;
      existing.subtitle = row.subtitle || existing.subtitle || runSubtitleFromMeta(existing);
      return existing;
    }
    const traceMeta = row.traceMeta || row.trace_meta || {};
    const project = row.project || projectFromTraceMeta(traceMeta);
    const indexedUsage = normalizeUsageObject(row.usage || row.tokenUsage || row.token_usage || {});
    const indexedLifecycle = normalizeLifecycle(row.lifecycle || row.lifecycle_state, indexedUsage);
    const lastEventMs = Number(row.lastEventMs || row.last_event_ms || 0);
    const startMs = Number(row.timelineStartMs || row.timeline_start_ms || 0);
    const durationMs = Number(row.timelineDurationMs || row.timeline_duration_ms || Math.max(0, lastEventMs - startMs) || 0);
    const turnSummaries = normalizeTurnSummaries(row.turnSummaries || row.turn_summaries || []);
    return {
      id,
      label: row.label || friendlyName(id),
      subtitle: row.subtitle || runSubtitleFromRow(row, traceMeta),
      source: row.source || id,
      project,
      created: row.modifiedMs ? new Date(Number(row.modifiedMs)).toISOString() : new Date().toISOString(),
      events: [],
      eventCount: Number(row.eventCount || row.event_count || 0),
      usage: indexedUsage,
      usageTelemetry: usageTelemetry([], indexedUsage, indexedLifecycle),
      status: "ok",
      lifecycle: indexedLifecycle,
      lastEventMs: lastEventMs || NaN,
      threadIds: [],
      turns: Number(row.turns || row.turn_count || turnSummaries.length || 0),
      turnSummaries,
      actors: [],
      runtimes: [],
      timelineMode: startMs && lastEventMs && lastEventMs > startMs ? "time" : "order",
      timelineStartMs: startMs || 0,
      timelineDurationMs: durationMs,
      traceMeta,
      sizeBytes: Number(row.sizeBytes || row.size_bytes || 0),
      modifiedMs: Number(row.modifiedMs || row.modified_ms || 0),
      _detailsLoaded: false,
      _detailsLoading: false,
      _turnsLoaded: turnSummaries.length > 0,
      _turnsLoading: false,
    };
  }

  function normalizeTurnSummaries(rows) {
    return (Array.isArray(rows) ? rows : [])
      .map((row, index) => {
        const startMs = Number(row.startMs || row.start_ms || 0);
        const endMs = Number(row.endMs || row.end_ms || startMs || 0);
        const durationMs = Number(row.durationMs || row.duration_ms || Math.max(0, endMs - startMs) || 0);
        const eventCount = Number(row.eventCount || row.event_count || 0);
        const usage = normalizeUsageObject(row.usage || row.tokenUsage || row.token_usage || {});
        const tokenTotal = totalTokens(usage);
        const subagentRoles = normalizeCoordinationRoles(row.subagentRoles || row.subagent_roles || row.roles || []);
        return {
          number: Number(row.number || row.turnNumber || row.turn_number || index + 1),
          turnId: firstString(row.turnId, row.turn_id),
          title: firstString(row.title, row.summary) || `Turn ${index + 1}`,
          startMs,
          endMs,
          durationMs,
          targetIndex: Number.isFinite(Number(row.targetIndex ?? row.target_index)) ? Number(row.targetIndex ?? row.target_index) : NaN,
          durationLabel: firstString(row.durationLabel, row.duration_label) || formatElapsed(durationMs),
          wallTimeLabel: firstString(row.wallTimeLabel, row.wall_time_label) || (startMs && endMs ? `${formatTimelineWallTime(startMs)}-${formatTimelineWallTime(endMs)}` : "-"),
          eventCount,
          eventLabel: firstString(row.eventLabel, row.event_label) || `${formatCompactNumber(eventCount)} events`,
          toolCount: Number(row.toolCount || row.tool_count || 0),
          fileCount: Number(row.fileCount || row.file_count || 0),
          subagentCount: Number(row.subagentCount || row.subagent_count || 0),
          subagentRoles,
          coordinationMode: normalizeCoordinationMode(row.coordinationMode || row.coordination_mode || inferCoordinationModeFromSignals({
            toolCount: Number(row.toolCount || row.tool_count || 0),
            fileCount: Number(row.fileCount || row.file_count || 0),
            subagentCount: Number(row.subagentCount || row.subagent_count || 0),
            roles: subagentRoles,
          }).mode),
          usage,
          tokenLabel: tokenTotal ? `${formatCompactNumber(tokenTotal)} tok` : "",
          open: Boolean(row.open),
        };
      })
      .filter((turn) => Number.isFinite(turn.startMs) && Number.isFinite(turn.endMs));
  }

  function serverTurnSummaries(run) {
    return Array.isArray(run && run.turnSummaries) ? run.turnSummaries : [];
  }

  function turnSummariesForDisplay(run) {
    const serverTurns = serverTurnSummaries(run);
    if (serverTurns.length) return serverTurns;
    if (run && run._detailsLoaded) return desktopTurnSummaries(run);
    return [];
  }

  async function loadRunDetails(runId) {
    const run = state.runs.find((entry) => entry.id === runId);
    if (!run || run._detailsLoaded || run._detailsLoading || !state.viewerMeta.runEndpoint) return;
    run._detailsLoading = true;
    state.loadingRunIds.add(runId);
    renderRuns();
    try {
      const endpoint = liveEndpointUrl(state.viewerMeta.runEndpoint + encodeURIComponent(run.source));
      const response = await fetch(endpoint, { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json();
      const detail = payload.run || payload;
      const profiles = detail.agentProfiles || detail.agent_profiles || payload.agentProfiles || payload.agent_profiles || state.agentProfiles || {};
      const events = normalizeEvents(Array.isArray(detail.events) ? detail.events : []);
      const previousTurnEventCache = run._turnEventCache || {};
      const summarized = summarizeRun(events, detail.name || run.id, detail.label || run.label, profiles, detail.source || run.source);
      summarized.traceMeta = { ...(run.traceMeta || {}), ...(detail.traceMeta || detail.trace_meta || {}) };
      summarized.project = detail.project || run.project || projectFromTraceMeta(summarized.traceMeta);
      summarized.subtitle = detail.subtitle || run.subtitle || runSubtitleFromMeta(summarized);
      summarized.eventCount = Number(detail.eventCount || detail.event_count || run.eventCount || events.length || 0);
      summarized.turnSummaries = run.turnSummaries || [];
      summarized._turnsLoaded = true;
      summarized._turnsLoading = false;
      summarized._detailsLoaded = true;
      summarized._detailsLoading = false;
      summarized._turnEventCache = previousTurnEventCache;
      summarized._turnDetailsLoadingKey = "";
      const index = state.runs.findIndex((entry) => entry.id === runId);
      if (index >= 0) state.runs[index] = summarized;
      if (state.activeRunId === runId) {
        if (!state.selectedTurnKey) state.selectedIndex = defaultSelectedIndexForRun(summarized);
        applyDefaultTimelineView(summarized);
      }
      render();
    } catch (error) {
      run._detailsLoading = false;
      run.lifecycle = { state: "failed", label: "Load failed", detail: String(error && error.message ? error.message : error) };
      render();
    } finally {
      state.loadingRunIds.delete(runId);
    }
  }

  async function loadThreadTurns(runId, options = {}) {
    const run = state.runs.find((entry) => entry.id === runId);
    const force = Boolean(options && options.force);
    const quiet = Boolean(options && options.quiet);
    const liveRefresh = Boolean(options && options.liveRefresh);
    const forceDetailRefresh = Boolean(options && options.forceDetailRefresh);
    if (!run || (!force && run._turnsLoaded)) return;
    if (run._turnsLoading) {
      if (force) run._pendingTurnsRefresh = true;
      return;
    }
    if (!state.viewerMeta.threadTurnsEndpoint) {
      loadRunDetails(runId);
      return;
    }
    run._turnsLoading = true;
    if (!quiet) {
      state.loadingRunIds.add(runId);
      renderThreadTurns();
    }
    try {
      const endpoint = liveEndpointUrl(state.viewerMeta.threadTurnsEndpoint + encodeURIComponent(run.source));
      const response = await fetch(endpoint, { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json();
      const detail = payload.run || payload;
      const turns = normalizeTurnSummaries(detail.turnSummaries || detail.turn_summaries || []);
      const previousSelectedTurnKey = state.activeRunId === runId ? state.selectedTurnKey : "";
      const usage = normalizeUsageObject(detail.usage || detail.tokenUsage || detail.token_usage || run.usage || {});
      const lifecycle = normalizeLifecycle(detail.lifecycle || detail.lifecycle_state || run.lifecycle, usage);
      Object.assign(run, {
        label: detail.label || run.label,
        subtitle: detail.subtitle || run.subtitle,
        project: detail.project || run.project,
        eventCount: Number(detail.eventCount || detail.event_count || run.eventCount || 0),
        usage,
        usageTelemetry: usageTelemetry([], usage, lifecycle),
        lifecycle,
        lastEventMs: Number(detail.lastEventMs || detail.last_event_ms || run.lastEventMs || NaN),
        timelineStartMs: Number(detail.timelineStartMs || detail.timeline_start_ms || run.timelineStartMs || 0),
        timelineDurationMs: Number(detail.timelineDurationMs || detail.timeline_duration_ms || run.timelineDurationMs || 0),
        timelineMode: Number(detail.timelineDurationMs || detail.timeline_duration_ms || run.timelineDurationMs || 0) > 0 ? "time" : run.timelineMode,
        traceMeta: { ...(run.traceMeta || {}), ...(detail.traceMeta || detail.trace_meta || {}) },
        turns: Number(detail.turns || detail.turn_count || turns.length || 0),
        turnSummaries: turns,
        _turnEventCache: force && (!liveRefresh || forceDetailRefresh) ? {} : run._turnEventCache,
        _turnsLoaded: true,
        _turnsLoading: false,
      });
      if (state.activeRunId === runId) {
        reconcileSelectedTurnSelection(run, previousSelectedTurnKey);
        applyDefaultTimelineView(run);
        const streamable = liveRefresh && !forceDetailRefresh && selectedTurnForRun(run) && canStreamTurn(run, selectedTurnForRun(run));
        maybeLoadSelectedTurnDetails(run, { force: force && !streamable });
        if (streamable) syncActiveTurnStream();
      }
      scheduleTurnPrefetch(run);
      render(liveRefresh && state.activeRunId === runId ? TURN_DETAIL_PANELS : undefined);
    } catch (error) {
      run._turnsLoading = false;
      run.lifecycle = { state: "failed", label: "Load failed", detail: String(error && error.message ? error.message : error) };
      render(liveRefresh ? ["attention", "runs", "threadTurns"] : undefined);
    } finally {
      if (!quiet) state.loadingRunIds.delete(runId);
      if (run && run._pendingTurnsRefresh) {
        run._pendingTurnsRefresh = false;
        scheduleSoon(() => loadThreadTurns(runId, { force: true, quiet: true }));
      }
    }
  }

  function shouldAutoLoadRunDetails(run) {
    if (!run || run._detailsLoaded || run._detailsLoading || !run.source || !state.viewerMeta.runEndpoint) return false;
    if (isCodexSessionRun(run)) {
      const indexedEvents = eventCountForDisplay(run);
      return indexedEvents > 0 && indexedEvents <= DETAIL_AUTO_LOAD_EVENT_LIMIT;
    }
    return true;
  }

  function maybeLoadRunDetails(run) {
    if (shouldAutoLoadRunDetails(run)) loadRunDetails(run.id);
  }

  function prefetchThreadTurns(run) {
    if (!run || !isCodexSessionRun(run) || !state.viewerMeta.threadTurnsEndpoint || run._turnsLoaded || run._turnsLoading) return;
    scheduleIdle(() => {
      if (!run._turnsLoaded && !run._turnsLoading) loadThreadTurns(run.id, { quiet: true });
    });
  }

  function turnEventCacheForRun(run) {
    if (!run) return {};
    if (!run._turnEventCache || typeof run._turnEventCache !== "object") run._turnEventCache = {};
    return run._turnEventCache;
  }

  function cachedTurnEvents(run, turn) {
    if (!run || !turn) return null;
    const cache = turnEventCacheForRun(run);
    const events = cache[turnKey(turn)];
    return Array.isArray(events) ? events : null;
  }

  function turnStreamLastLine(events) {
    return (Array.isArray(events) ? events : []).reduce((max, event) => {
      const line = Number((event && (event._line_number || event.line_number)) || 0);
      return Number.isFinite(line) ? Math.max(max, line) : max;
    }, 0);
  }

  function canStreamTurn(run, turn) {
    if (!run || !turn || !isCodexSessionRun(run)) return false;
    if (!state.viewerMeta || !state.viewerMeta.live || !state.viewerMeta.turnStreamEndpoint) return false;
    if (typeof EventSource === "undefined" || window.location.protocol === "file:") return false;
    if (!turn.open) return false;
    const latest = latestTurnForRun(run);
    if (!latest || turnKey(latest) !== turnKey(turn)) return false;
    return shouldFollowLiveReading(run);
  }

  function activeTurnStreamCandidate() {
    const run = activeRun();
    const turn = selectedTurnForRun(run);
    if (!canStreamTurn(run, turn)) return null;
    const key = turnKey(turn);
    const cached = cachedTurnEvents(run, turn);
    if (!cached) return null;
    return { run, turn, key, cached };
  }

  function syncActiveTurnStream() {
    const candidate = activeTurnStreamCandidate();
    if (!candidate) {
      closeActiveTurnStream();
      return;
    }
    if (
      state.turnStreamSource &&
      state.turnStreamRunId === candidate.run.id &&
      state.turnStreamKey === candidate.key
    ) {
      return;
    }
    closeActiveTurnStream();
    const lastLine = turnStreamLastLine(candidate.cached);
    const endpoint = `${state.viewerMeta.turnStreamEndpoint}${encodeURIComponent(candidate.run.source)}?turn=${encodeURIComponent(candidate.key)}&since_line=${encodeURIComponent(String(lastLine))}`;
    try {
      const source = new EventSource(liveEndpointUrl(endpoint));
      state.turnStreamSource = source;
      state.turnStreamRunId = candidate.run.id;
      state.turnStreamKey = candidate.key;
      state.turnStreamCacheKey = candidate.key;
      state.turnStreamLastLine = lastLine;
      source.onopen = () => renderLiveStatus("ready");
      source.onerror = () => renderLiveStatus("error");
      source.addEventListener("turn-events", (event) => handleTurnStreamEvents(candidate.run.id, candidate.key, event.data));
      source.addEventListener("turn-summary", (event) => handleTurnStreamSummary(candidate.run.id, candidate.key, event.data));
      source.addEventListener("turn-closed", (event) => {
        handleTurnStreamSummary(candidate.run.id, candidate.key, event.data);
        closeActiveTurnStream();
      });
      source.addEventListener("turn-missing", () => closeActiveTurnStream());
    } catch {
      closeActiveTurnStream();
    }
  }

  function closeActiveTurnStream() {
    if (state.turnStreamSource && typeof state.turnStreamSource.close === "function") {
      state.turnStreamSource.close();
    }
    state.turnStreamSource = null;
    state.turnStreamRunId = "";
    state.turnStreamKey = "";
    state.turnStreamCacheKey = "";
    state.turnStreamLastLine = 0;
  }

  function handleTurnStreamEvents(runId, key, rawData) {
    const payload = parseJsonPayload(rawData);
    if (!payload) return;
    const run = state.runs.find((entry) => entry.id === runId);
    if (!run || state.activeRunId !== runId) return;
    const cacheKey = state.turnStreamKey === key && state.turnStreamCacheKey ? state.turnStreamCacheKey : key;
    if (state.selectedTurnKey !== cacheKey) return;
    const incoming = normalizeEvents(Array.isArray(payload.events) ? payload.events : []);
    if (!incoming.length) return;
    const cache = turnEventCacheForRun(run);
    const merged = mergeTurnStreamEvents(cache[cacheKey] || cache[key] || [], incoming);
    cache[cacheKey] = merged;
    state.turnStreamLastLine = Math.max(state.turnStreamLastLine || 0, Number(payload.lastLine || 0), turnStreamLastLine(merged));
    scheduleTurnStreamRender(runId, cacheKey);
  }

  function handleTurnStreamSummary(runId, key, rawData) {
    const payload = parseJsonPayload(rawData);
    if (!payload) return;
    const run = state.runs.find((entry) => entry.id === runId);
    if (!run) return;
    if (payload.agentProfiles && typeof payload.agentProfiles === "object") {
      state.agentProfiles = payload.agentProfiles;
    }
    const incomingTurns = normalizeTurnSummaries(payload.turn ? [payload.turn] : []);
    if (incomingTurns.length && Array.isArray(run.turnSummaries)) {
      const incoming = incomingTurns[0];
      const incomingKey = turnKey(incoming);
      run.turnSummaries = run.turnSummaries.map((turn) => {
        if (turnKey(turn) !== key && turnKey(turn) !== incomingKey) return turn;
        return Object.assign({}, turn, incoming);
      });
      if (state.selectedTurnKey === key && incomingKey && incomingKey !== key) {
        const cache = turnEventCacheForRun(run);
        if (Array.isArray(cache[key])) {
          cache[incomingKey] = mergeTurnStreamEvents(cache[incomingKey] || [], cache[key]);
        }
        state.selectedTurnKey = incomingKey;
        if (state.turnStreamKey === key) state.turnStreamCacheKey = incomingKey;
      }
    }
    if (Number.isFinite(Number(payload.eventCount))) {
      const selected = selectedTurnForRun(run);
      if (selected) selected.eventCount = Number(payload.eventCount);
    }
    if (Number.isFinite(Number(payload.lastLine))) {
      state.turnStreamLastLine = Math.max(state.turnStreamLastLine || 0, Number(payload.lastLine));
    }
    if (state.activeRunId === runId && state.selectedTurnKey) {
      scheduleTurnStreamRender(runId, state.selectedTurnKey);
    }
  }

  function parseJsonPayload(rawData) {
    try {
      const parsed = JSON.parse(rawData || "{}");
      return parsed && typeof parsed === "object" ? parsed : null;
    } catch {
      return null;
    }
  }

  function mergeTurnStreamEvents(existing, incoming) {
    const seen = new Map();
    const rows = [];
    const add = (event) => {
      const keys = turnStreamEventIdentityAliases(event);
      let existingIndex = -1;
      for (const key of keys) {
        if (seen.has(key)) {
          existingIndex = seen.get(key);
          break;
        }
      }
      if (existingIndex >= 0) {
        rows[existingIndex] = mergeTurnStreamEventRows(rows[existingIndex], event);
        turnStreamEventIdentityAliases(rows[existingIndex]).forEach((key) => seen.set(key, existingIndex));
        return;
      }
      const rowIndex = rows.length;
      rows.push(event);
      keys.forEach((key) => seen.set(key, rowIndex));
    };
    (Array.isArray(existing) ? existing : []).forEach(add);
    (Array.isArray(incoming) ? incoming : []).forEach(add);
    return rows.sort((left, right) => {
      const leftTime = Number(left && left._time_ms);
      const rightTime = Number(right && right._time_ms);
      if (Number.isFinite(leftTime) && Number.isFinite(rightTime) && leftTime !== rightTime) return leftTime - rightTime;
      const leftLine = Number((left && (left._line_number || left.line_number)) || 0);
      const rightLine = Number((right && (right._line_number || right.line_number)) || 0);
      return leftLine - rightLine;
    });
  }

  function turnStreamEventIdentity(event) {
    return turnStreamEventIdentityAliases(event)[0] || "event";
  }

  function turnStreamEventIdentityAliases(event) {
    const aliases = [];
    const line = Number((event && (event._line_number || event.line_number)) || 0);
    if (Number.isFinite(line) && line > 0) aliases.push(`line:${line}`);
    const semantic = turnStreamSemanticEventIdentity(event);
    if (semantic) aliases.push(semantic);
    const item = getItem(event || {});
    aliases.push([
      "event",
      event && event.type,
      event && event.timestamp,
      event && event._captured_at,
      event && event.thread_id,
      event && event.subagent_type,
      item && item.id,
      item && item.type,
      item && item.name,
    ].filter(Boolean).join("|"));
    return Array.from(new Set(aliases.filter(Boolean)));
  }

  function turnStreamSemanticEventIdentity(event) {
    const type = event && event.type;
    if (type === "SubagentStart" || type === "SubagentStop") {
      const item = getItem(event || {});
      const threadId = subagentActivityKey(event, "");
      const agentType = subagentEventType(event || {});
      const nickname = firstString(event && event.agent_nickname, event && event.agentNickname, item && item.agent_nickname);
      const parentThreadId = firstString(event && event.parent_thread_id, item && item.parent_thread_id);
      if (threadId || nickname || agentType !== "subagent") {
        return ["subagent", type, parentThreadId, threadId, agentType, nickname].filter(Boolean).join("|");
      }
    }
    const item = getItem(event || {});
    const itemId = firstString(item && item.id, event && event.item_id, event && event.itemId);
    if (itemId) return ["item", type, itemId].filter(Boolean).join("|");
    return "";
  }

  function mergeTurnStreamEventRows(left, right) {
    if (!left) return right;
    if (!right) return left;
    return Object.assign({}, left, right);
  }

  function scheduleTurnStreamRender(runId, key) {
    if (state.turnStreamRenderQueued) return;
    state.turnStreamRenderQueued = true;
    scheduleSoon(() => {
      state.turnStreamRenderQueued = false;
      if (state.activeRunId === runId && state.selectedTurnKey === key) {
        render(TURN_DETAIL_PANELS);
      }
    });
  }

  function turnForDetailKey(run, key) {
    if (!run) return null;
    return key ? findTurnBySelectionKey(run, key) : selectedTurnForRun(run);
  }

  async function loadSelectedTurnDetails(runId, requestedTurnKey, options = {}) {
    const run = state.runs.find((entry) => entry.id === runId);
    if (!run || !isCodexSessionRun(run) || !state.viewerMeta.turnEndpoint) {
      if (run) loadRunDetails(runId);
      return;
    }
    const selectedTurn = selectedTurnForRun(run);
    const key = requestedTurnKey || turnKey(selectedTurn);
    const turn = turnForDetailKey(run, key);
    const force = Boolean(options && options.force);
    const prefetch = Boolean(options && options.prefetch);
    const cache = turnEventCacheForRun(run);
    if (!turn || !key || (!force && cachedTurnEvents(run, turn))) return;
    if (prefetch && run._turnDetailsLoadingKey) return;
    if (run._turnDetailsLoadingKey === key) {
      if (force) run._pendingTurnDetailRefreshKey = key;
      return;
    }
    if (!prefetch && run._turnDetailAbortController && typeof run._turnDetailAbortController.abort === "function") {
      run._turnDetailAbortController.abort();
    }
    if (force) delete cache[key];
    run._turnDetailsLoadingKey = key;
    run._turnDetailError = "";
    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    run._turnDetailAbortController = controller;
    if (!prefetch && els.timelinePanel && els.timelineGrid) renderTimeline();
    try {
      const endpoint = liveEndpointUrl(`${state.viewerMeta.turnEndpoint}${encodeURIComponent(run.source)}?turn=${encodeURIComponent(key)}`);
      const response = await fetch(endpoint, controller ? { cache: "no-store", signal: controller.signal } : { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json();
      const detail = payload.run || payload;
      const events = normalizeEvents(Array.isArray(detail.events) ? detail.events : []);
      cache[key] = events;
      if (payload.agentProfiles || payload.agent_profiles) {
        state.agentProfiles = payload.agentProfiles || payload.agent_profiles || state.agentProfiles || {};
      }
      if (run._turnDetailsLoadingKey === key) run._turnDetailsLoadingKey = "";
      if (run._turnDetailAbortController === controller) run._turnDetailAbortController = null;
      if (state.activeRunId === runId && state.selectedTurnKey === key) render(TURN_DETAIL_PANELS);
      if (state.activeRunId === runId && state.selectedTurnKey === key) scheduleAdjacentTurnPrefetch(run, key);
    } catch (error) {
      if (error && error.name === "AbortError") return;
      if (run._turnDetailsLoadingKey === key) run._turnDetailsLoadingKey = "";
      if (run._turnDetailAbortController === controller) run._turnDetailAbortController = null;
      run._turnDetailError = String(error && error.message ? error.message : error);
      if (state.activeRunId === runId && state.selectedTurnKey === key) renderTimeline();
    } finally {
      if (run._pendingTurnDetailRefreshKey === key) {
        run._pendingTurnDetailRefreshKey = "";
        if (state.activeRunId === runId && state.selectedTurnKey === key) {
          scheduleSoon(() => loadSelectedTurnDetails(runId, key, { force: true }));
        }
      }
    }
  }

  function prefetchTurnDetails(run, key) {
    if (!run || !key || !isCodexSessionRun(run) || !state.viewerMeta.turnEndpoint) return;
    const turn = turnForDetailKey(run, key);
    if (!turn || cachedTurnEvents(run, turn) || run._turnDetailsLoadingKey) return;
    loadSelectedTurnDetails(run.id, key, { prefetch: true });
  }

  function scheduleTurnPrefetch(run) {
    if (!run || !isCodexSessionRun(run) || !state.viewerMeta.turnEndpoint) return;
    scheduleIdle(() => {
      const selected = selectedTurnForRun(run);
      if (selected) {
        scheduleAdjacentTurnPrefetch(run, turnKey(selected));
        return;
      }
      turnSummariesForDisplay(run)
        .slice()
        .reverse()
        .slice(0, 2)
        .forEach((turn) => prefetchTurnDetails(run, turnKey(turn)));
    });
  }

  function scheduleAdjacentTurnPrefetch(run, key) {
    if (!run || !key || !isCodexSessionRun(run) || !state.viewerMeta.turnEndpoint) return;
    scheduleIdle(() => {
      const turns = turnSummariesForDisplay(run);
      const index = turns.findIndex((turn) => turnKey(turn) === key);
      if (index < 0) return;
      [turns[index - 1], turns[index + 1]]
        .filter(Boolean)
        .forEach((turn) => prefetchTurnDetails(run, turnKey(turn)));
    });
  }

  function maybeLoadRunLevelOfDetail(run) {
    if (!run || !run.source) return;
    if (isCodexSessionRun(run)) {
      if (!run._turnsLoaded && !run._turnsLoading) loadThreadTurns(run.id);
      if (run._turnsLoaded) maybeLoadSelectedTurnDetails(run);
      return;
    }
    maybeLoadRunDetails(run);
  }

  function maybeLoadSelectedTurnDetails(run, options = {}) {
    if (!run || !isCodexSessionRun(run) || !selectedTurnForRun(run)) return;
    const force = Boolean(options && options.force);
    const turn = selectedTurnForRun(run);
    const key = turnKey(turn);
    if ((!force && cachedTurnEvents(run, turn)) || run._detailsLoaded || run._detailsLoading || run._turnDetailsLoadingKey === key) return;
    if (state.viewerMeta.turnEndpoint) {
      loadSelectedTurnDetails(run.id, key, { force });
      return;
    }
    loadRunDetails(run.id);
  }

  function loadTrendReports(reports) {
    const seenIds = new Set(state.trendReports.map((report) => report.id));
    const normalized = reports.map((report, index) => Object.assign({}, report, { id: uniqueRunId(report.id || `trend-${Date.now()}-${index}`, seenIds) }));
    const newIds = new Set(normalized.map((report) => report.id));
    state.trendReports = normalized.concat(state.trendReports.filter((entry) => !newIds.has(entry.id))).slice(0, 12);
  }

  function setupLiveRefresh() {
    renderLiveStatus("ready");
    if (!state.viewerMeta || !state.viewerMeta.live) return;
    const intervalMs = Math.max(1000, Number(state.viewerMeta.refreshIntervalMs || 4000));
    window.addEventListener("beforeunload", saveViewState);
    if (!state.liveStatusClockTimer) {
      const setTimer = typeof window.setInterval === "function" ? window.setInterval.bind(window) : setInterval;
      state.liveStatusClockTimer = setTimer(() => renderLiveStatus(), 1000);
    }
    if (state.viewerMeta.liveEndpoint && typeof EventSource !== "undefined" && window.location.protocol !== "file:") {
      setupLiveEventSource(state.viewerMeta.liveEndpoint, intervalMs);
      return;
    }
    window.setInterval(checkForLiveUpdate, intervalMs);
  }

  function setupLiveEventSource(endpoint, fallbackIntervalMs) {
    try {
      state.liveSource = new EventSource(liveEndpointUrl(endpoint));
      state.liveSource.onopen = () => renderLiveStatus("ready");
      state.liveSource.onerror = () => {
        renderLiveStatus("error");
        if (!state.liveFallbackTimer) {
          state.liveFallbackTimer = window.setInterval(checkForLiveUpdate, fallbackIntervalMs);
        }
      };
      state.liveSource.addEventListener("trace-update", (event) => {
        let nextMeta = null;
        try {
          nextMeta = JSON.parse(event.data || "{}");
        } catch {
          nextMeta = null;
        }
        if (nextMeta && nextMeta.generatedAt && nextMeta.generatedAt !== state.viewerMeta.generatedAt) {
          renderLiveStatus("updating");
          saveViewState();
          if (apiIndexAvailable()) {
            state.viewerMeta = Object.assign({}, state.viewerMeta, nextMeta);
            loadRunIndexFromApi();
          } else {
            window.location.reload();
          }
        }
      });
    } catch {
      renderLiveStatus("error");
      state.liveFallbackTimer = window.setInterval(checkForLiveUpdate, fallbackIntervalMs);
    }
  }

  async function checkForLiveUpdate() {
    if (state.liveChecking) return;
    state.liveChecking = true;
    try {
      if (window.location.protocol === "file:") {
        renderLiveStatus("updating");
        saveViewState();
        window.location.reload();
        return;
      }
      const baseUrl = window.location.href.split("#")[0].split("?")[0];
      const url = `${baseUrl}?trace_viewer_live=${Date.now()}`;
      const response = await fetch(url, { cache: "no-store" });
      if (!response.ok && response.status !== 0) {
        throw new Error(`HTTP ${response.status}`);
      }
      const text = await response.text();
      const nextMeta = extractViewerMeta(text);
      if (nextMeta && nextMeta.generatedAt && nextMeta.generatedAt !== state.viewerMeta.generatedAt) {
        renderLiveStatus("updating");
        saveViewState();
        if (apiIndexAvailable()) {
          state.viewerMeta = Object.assign({}, state.viewerMeta, nextMeta);
          loadRunIndexFromApi();
        } else {
          window.location.reload();
        }
        return;
      }
      renderLiveStatus("ready");
    } catch (error) {
      renderLiveStatus("error");
    } finally {
      state.liveChecking = false;
    }
  }

  function extractViewerMeta(html) {
    const match = String(html || "").match(/window\.__TRACE_VIEWER_META__\s*=\s*(\{[\s\S]*?\});/);
    if (!match) return null;
    try {
      return JSON.parse(match[1]);
    } catch {
      return null;
    }
  }

  function saveViewState() {
    if (!state.viewerMeta || !state.viewerMeta.live) return;
    try {
      window.sessionStorage.setItem(
        VIEW_STATE_KEY,
        JSON.stringify({
          activeRunId: state.activeRunId,
          selectedIndex: state.selectedIndex,
          selectedTurnKey: state.selectedTurnKey,
          timelineAgentFilter: normalizeTimelineAgentFilter(state.timelineAgentFilter),
          query: state.query,
          status: state.status,
          density: state.density,
          timelineView: normalizeTimelineView(state.timelineView),
          tableOpen: state.tableOpen,
          comparisonSort: state.comparisonSort,
          comparisonFilter: state.comparisonFilter,
          staleAfterMs: currentStaleAfterMs(),
          viewPreset: normalizeViewPreset(state.viewPreset),
          userSelectedRun: state.userSelectedRun,
          workspaceScrollTop: els.workspace ? els.workspace.scrollTop : 0,
          runListScrollTop: els.runList ? els.runList.scrollTop : 0,
        })
      );
    } catch {
      // State persistence is a convenience only.
    }
  }

  function restoreViewState() {
    if (!state.viewerMeta || !state.viewerMeta.live) return;
    try {
      const saved = JSON.parse(window.sessionStorage.getItem(VIEW_STATE_KEY) || "{}");
      if (saved.query) state.query = String(saved.query);
      if (saved.status) state.status = String(saved.status);
      if (saved.density) state.density = String(saved.density);
      if (saved.timelineView) state.timelineView = normalizeTimelineView(saved.timelineView);
      if (typeof saved.tableOpen === "boolean") state.tableOpen = saved.tableOpen;
      if (saved.comparisonSort) state.comparisonSort = normalizeComparisonSort(saved.comparisonSort);
      if (saved.comparisonFilter) state.comparisonFilter = normalizeComparisonFilter(saved.comparisonFilter);
      if (saved.staleAfterMs) state.staleAfterMs = normalizeStaleAfterMs(saved.staleAfterMs);
      if (saved.viewPreset) state.viewPreset = normalizeViewPreset(saved.viewPreset);
      if (saved.timelineAgentFilter) state.timelineAgentFilter = normalizeTimelineAgentFilter(saved.timelineAgentFilter);
      if (Number.isFinite(Number(saved.workspaceScrollTop))) state.workspaceScrollTop = Math.max(0, Number(saved.workspaceScrollTop));
      if (Number.isFinite(Number(saved.runListScrollTop))) state.runListScrollTop = Math.max(0, Number(saved.runListScrollTop));
      if (saved.userSelectedRun && saved.activeRunId) {
        state.activeRunId = saved.activeRunId;
        state.userSelectedRun = true;
      }
      if (saved.userSelectedRun && saved.selectedTurnKey) state.selectedTurnKey = String(saved.selectedTurnKey);
      const run = activeRun();
      if (saved.userSelectedRun && run && Number.isFinite(Number(saved.selectedIndex))) {
        const events = Array.isArray(run.events) ? run.events : [];
        const maxIndex = events.length ? events.length - 1 : -1;
        state.selectedIndex = Math.max(-1, Math.min(Number(saved.selectedIndex), maxIndex));
      }
      els.searchInput.value = state.query;
      els.statusFilter.value = state.status;
      els.densityControl.value = state.density;
      syncTimelineModeControls();
      syncStaleThresholdControl();
      syncViewPresetControl();
    } catch {
      // Ignore stale browser state.
    }
  }

  function saveProjectVisibility() {
    try {
      if (!window.localStorage) return;
      window.localStorage.setItem(PROJECT_VISIBILITY_KEY, JSON.stringify(Array.from(state.hiddenProjects || [])));
    } catch {
      // Project visibility is a convenience preference.
    }
  }

  function restoreProjectVisibility() {
    try {
      if (!window.localStorage) return;
      const saved = JSON.parse(window.localStorage.getItem(PROJECT_VISIBILITY_KEY) || "[]");
      state.hiddenProjects = new Set(Array.isArray(saved) ? saved.filter((value) => firstString(value)) : []);
    } catch {
      state.hiddenProjects = new Set();
    }
  }

  function scheduleViewStateSave() {
    if (state.scrollSaveTimer) window.clearTimeout(state.scrollSaveTimer);
    state.scrollSaveTimer = window.setTimeout(saveViewState, 150);
  }

  function restoreScrollPositions() {
    if (state.scrollRestored || !state.viewerMeta || !state.viewerMeta.live) return;
    state.scrollRestored = true;
    window.requestAnimationFrame(() => {
      if (els.workspace) els.workspace.scrollTop = state.workspaceScrollTop || 0;
      if (els.runList) els.runList.scrollTop = state.runListScrollTop || 0;
    });
  }

  function renderLiveStatus(mode) {
    if (!els.liveStatus) return;
    if (mode) state.liveStatusMode = mode;
    mode = mode || state.liveStatusMode || "ready";
    const live = state.viewerMeta && state.viewerMeta.live;
    const freshness = generatedFreshnessLabel(state.viewerMeta && state.viewerMeta.generatedAt);
    const version = String((state.viewerMeta && state.viewerMeta.viewerVersion) || VIEWER_VERSION);
    const parser = String((state.viewerMeta && state.viewerMeta.parserVersion) || PARSER_VERSION);
    const assetHash = String((state.viewerMeta && state.viewerMeta.assetHash) || "");
    const pendingCount = pendingLiveUpdateCountForCurrentView();
    els.liveStatus.hidden = false;
    els.liveStatus.classList.toggle("is-live", live && mode !== "error");
    els.liveStatus.classList.toggle("is-error", live && mode === "error");
    els.liveStatus.classList.toggle("is-paused", live && pendingCount > 0);
    if (live && pendingCount > 0) {
      els.liveStatus.setAttribute("role", "button");
      els.liveStatus.setAttribute("tabindex", "0");
    } else {
      els.liveStatus.removeAttribute("role");
      els.liveStatus.removeAttribute("tabindex");
    }
    els.liveStatus.title = statusTitle(version, parser, state.viewerMeta && state.viewerMeta.generatedAt, assetHash);
    if (!live) {
      els.liveStatus.textContent = freshness ? `Snapshot · ${freshness}` : `Snapshot · v${version}`;
      return;
    }
    if (pendingCount > 0) {
      els.liveStatus.textContent = `Reading · ${pendingCount} ${plural(pendingCount, "update")}`;
      els.liveStatus.title = `${els.liveStatus.title} Click to update the current view.`;
      return;
    }
    const viaServer = Boolean(state.viewerMeta.liveEndpoint);
    if (mode === "updating") {
      els.liveStatus.textContent = freshness ? `Updating · ${freshness}` : "Live updating";
    } else if (mode === "error") {
      els.liveStatus.textContent = freshness ? `Manual · ${freshness}` : "Live manual";
    } else {
      const label = viaServer ? "Live server" : "Live";
      els.liveStatus.textContent = freshness ? `${label} · ${freshness}` : label;
    }
  }

  function uniqueRunId(id, seenIds) {
    const base = String(id || "session").trim() || "session";
    let candidate = base;
    let suffix = 2;
    while (seenIds.has(candidate)) {
      candidate = `${base}-${suffix}`;
      suffix += 1;
    }
    seenIds.add(candidate);
    return candidate;
  }

  function parseJsonl(text) {
    const events = [];
    text.split(/\r?\n/).forEach((line, index) => {
      const raw = line.trim();
      if (!raw) return;
      try {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
          parsed._line_number = index + 1;
          events.push(parsed);
        } else {
          events.push({ type: "non_object_json", line_number: index + 1, value_type: typeof parsed });
        }
      } catch (error) {
        events.push({ type: "parse_error", line_number: index + 1, error: error.message });
      }
    });
    return events;
  }

  function normalizeEvents(events) {
    const collabRoles = buildCollabThreadRoles(events);
    const normalized = events.map((event, index) => {
      const copy = Object.assign({}, event);
      copy._index = index;
      copy._event_type = eventType(copy);
      copy._item_type = itemType(copy);
      copy._status = eventStatus(copy);
      const collabInfo = collabActorInfoForEvent(copy, collabRoles);
      copy._collab_actor = collabInfo.role;
      copy._collab_actor_inferred = collabInfo.inferred;
      copy._actor = actorForEvent(copy);
      copy._detail = labelForEvent(copy);
      copy._time_ms = extractTimeMs(copy);
      copy._search = [copy._event_type, copy._item_type, copy._actor, copy._status, copy._detail, JSON.stringify(copy.item || {})]
        .join(" ")
        .toLowerCase();
      return copy;
    });
    const timed = normalized.filter((event) => Number.isFinite(event._time_ms));
    const startMs = timed.length ? Math.min.apply(null, timed.map((event) => event._time_ms)) : 0;
    const endMs = timed.length ? Math.max.apply(null, timed.map((event) => event._time_ms)) : 0;
    const hasTimeAxis = timed.length >= 2 && endMs > startMs;
    const orderDenominator = Math.max(normalized.length - 1, 1);
    normalized.forEach((event, index) => {
      if (hasTimeAxis && Number.isFinite(event._time_ms)) {
        event._timeline_position = clamp((event._time_ms - startMs) / (endMs - startMs), 0, 1);
        event._timeline_label = formatElapsed(event._time_ms - startMs);
      } else {
        event._timeline_position = index / orderDenominator;
        event._timeline_label = `#${index + 1}`;
      }
    });
    return normalized;
  }

  function buildCollabThreadRoles(events) {
    const roles = {};
    events.forEach((event) => {
      const item = getItem(event);
      if (item.type !== "collab_tool_call") return;
      const roleInfo = collabRoleInfoFromItem(item);
      if (!roleInfo.role) return;
      collabReceiverIds(item).forEach((threadId) => {
        roles[threadId] = roleInfo;
      });
    });
    return roles;
  }

  function collabActorForEvent(event, roles) {
    return collabActorInfoForEvent(event, roles).role;
  }

  function collabActorInfoForEvent(event, roles) {
    const item = getItem(event);
    if (item.type !== "collab_tool_call") return { role: "", inferred: false };
    const ids = collabReceiverIds(item);
    for (let index = 0; index < ids.length; index += 1) {
      if (roles[ids[index]]) return roles[ids[index]];
    }
    const roleInfo = collabRoleInfoFromItem(item);
    if (roleInfo.role) return roleInfo;
    return { role: ids.length ? "subagent" : "", inferred: false };
  }

  function collabReceiverIds(item) {
    const ids = Array.isArray(item.receiver_thread_ids) ? item.receiver_thread_ids.slice() : [];
    Object.keys(item.agents_states || {}).forEach((threadId) => {
      if (!ids.includes(threadId)) ids.push(threadId);
    });
    return ids;
  }

  function collabRoleInfoFromItem(item) {
    const structured = firstString(item.agent, item.agent_name, item.subagent, item.subagent_type, item.thread_label, item.role);
    if (structured) return { role: structured, inferred: false };
    const inferred = inferCollabRole(item.prompt || "");
    return inferred ? { role: inferred, inferred: inferred !== roleInferenceConfig().fallbackRole } : { role: "", inferred: false };
  }

  function inferCollabRole(text) {
    const value = String(text || "").toLowerCase();
    if (!value) return "";
    const config = roleInferenceConfig();
    const rules = Array.isArray(config.rules) ? config.rules : [];
    for (let index = 0; index < rules.length; index += 1) {
      const rule = rules[index] || {};
      const role = firstString(rule.role);
      const keywords = Array.isArray(rule.keywords) ? rule.keywords : [];
      if (role && keywords.some((keyword) => value.includes(String(keyword || "").toLowerCase()))) return role;
    }
    return firstString(config.fallbackRole) || "subagent";
  }

  function roleInferenceConfig() {
    const value = state.viewerMeta && state.viewerMeta.roleInference;
    return value && typeof value === "object" && !Array.isArray(value) ? value : DEFAULT_ROLE_INFERENCE;
  }

  function collabToolLabel(tool) {
    const value = String(tool || "").toLowerCase();
    if (value === "spawn_agent") return "Agent spawn";
    if (value === "wait") return "Agent wait";
    if (value === "close_agent") return "Agent close";
    return value ? titleCase(value) : "Agent coordination";
  }

  function extractTimeMs(event) {
    const item = getItem(event);
    const candidates = [
      event._captured_at,
      event.timestamp,
      event.time,
      event.created_at,
      event.started_at,
      event.completed_at,
      event.start_time,
      event.end_time,
      item.timestamp,
      item.time,
      item.created_at,
      item.started_at,
      item.completed_at,
    ];
    for (let index = 0; index < candidates.length; index += 1) {
      const value = candidates[index];
      if (Number.isFinite(value)) {
        const number = Number(value);
        return number < 10000000000 ? number * 1000 : number;
      }
      if (typeof value === "string" && value.trim()) {
        const parsed = Date.parse(value);
        if (Number.isFinite(parsed)) return parsed;
      }
    }
    return NaN;
  }

  function summarizeRun(events, id, label, agentProfiles, source) {
    const usage = tokenUsage(events);
    const failed = events.some((event) => event._status === "failed" || event._event_type === "error");
    const warning = events.some((event) => event._event_type === "parse_error");
    const threadIds = Array.from(new Set(events.map((event) => event.thread_id).filter(Boolean)));
    const timedEvents = events.filter((event) => Number.isFinite(event._time_ms));
    const timelineStartMs = timedEvents.length ? Math.min.apply(null, timedEvents.map((event) => event._time_ms)) : 0;
    const timelineEndMs = timedEvents.length ? Math.max.apply(null, timedEvents.map((event) => event._time_ms)) : 0;
    const lastEventMs = timedEvents.length ? timelineEndMs : NaN;
    const timelineMode = timedEvents.length >= 2 && timelineEndMs > timelineStartMs ? "time" : "order";
    const lifecycle = sessionLifecycle(events, lastEventMs);
    const usageStatus = usageTelemetry(events, usage, lifecycle);
    return {
      id: id || "run-" + Date.now(),
      label: label || id || "Trace run",
      subtitle: "",
      source: source || id || "Trace run",
      project: "Imported",
      created: new Date().toISOString(),
      events,
      eventCount: events.length,
      usage,
      usageTelemetry: usageStatus,
      status: failed ? "failed" : warning ? "warning" : "ok",
      lifecycle,
      lastEventMs,
      threadIds,
      turns: countWhere(events, (event) => event._event_type === "turn.completed"),
      actors: Array.from(new Set(events.map((event) => event._actor))),
      runtimes: runtimeForActors(events, agentProfiles || {}),
      timelineMode,
      timelineStartMs,
      timelineDurationMs: Math.max(0, timelineEndMs - timelineStartMs),
      _detailsLoaded: true,
      _detailsLoading: false,
    };
  }

  function render(panels) {
    const dirty = dirtyPanelSet(panels);
    const fullRender = !dirty;
    const shouldRender = (name) => fullRender || dirty.has(name);
    refreshRunLifecycles();
    if (fullRender) {
      restorePresetHiddenPanels();
      ensureActiveRunVisible(visibleRuns());
    }
    if (shouldRender("attention")) renderAttention();
    if (shouldRender("runs")) renderRuns();
    if (shouldRender("metrics")) renderMetrics();
    if (shouldRender("rolloutSummary")) renderRolloutSummary();
    if (shouldRender("sessionContext")) renderSessionContext();
    if (shouldRender("threadTurns")) renderThreadTurns();
    if (shouldRender("sessionComparison")) renderSessionComparison();
    if (shouldRender("delegationFit")) renderDelegationFit();
    if (shouldRender("trend")) renderTrendPanel();
    if (shouldRender("runtime")) renderRuntime();
    if (shouldRender("delegation")) renderDelegationMap();
    if (shouldRender("performance")) renderPerformance();
    if (shouldRender("timeline")) renderTimeline();
    if (shouldRender("distribution")) renderDistribution();
    if (shouldRender("inspector")) renderInspector();
    if (fullRender) {
      syncSummaryModeControls();
      applyViewPreset();
      applyRunLayout();
      restoreScrollPositions();
    }
    syncActiveTurnStream();
  }

  function dirtyPanelSet(panels) {
    if (!panels) return null;
    const rows = Array.isArray(panels) ? panels : [panels];
    const set = new Set(rows.filter(Boolean).map((item) => String(item)));
    return set.size && !set.has("all") ? set : null;
  }

  function refreshRunLifecycles() {
    const nowMs = Date.now();
    state.runs.forEach((run) => {
      refreshRunLifecycle(run, nowMs);
    });
  }

  function refreshRunLifecycle(run, nowMs) {
    if (!run) return null;
    if (isCodexSessionRun(run)) {
      const lifecycle = codexSessionLifecycle(run, nowMs, currentStaleAfterMs());
      run.lifecycle = lifecycle;
      run.usageTelemetry = usageTelemetry(run.events || [], run.usage || {}, lifecycle);
      return lifecycle;
    }
    if (!run._detailsLoaded && !(run.events || []).length && run.lifecycle && run.lifecycle.state) {
      run.usageTelemetry = usageTelemetry([], run.usage || {}, run.lifecycle);
      return run.lifecycle;
    }
    const lifecycle = sessionLifecycle(run.events || [], run.lastEventMs, nowMs, currentStaleAfterMs());
    run.lifecycle = lifecycle;
    run.usageTelemetry = usageTelemetry(run.events || [], run.usage || {}, lifecycle);
    return lifecycle;
  }

  function applyViewPreset() {
    syncViewPresetControl();
    const preset = normalizeViewPreset(state.viewPreset);
    VIEW_PRESET_PANELS.forEach((panelId) => {
      const panel = els[panelId];
      if (!panel || panelVisibleForPreset(panelId, preset)) return;
      panel.dataset.presetHidden = "true";
      panel.hidden = true;
    });
  }

  function restorePresetHiddenPanels() {
    VIEW_PRESET_PANELS.forEach((panelId) => {
      const panel = els[panelId];
      if (!panel || panel.dataset.presetHidden !== "true") return;
      panel.hidden = false;
      delete panel.dataset.presetHidden;
    });
  }

  function defaultSelectedIndexForRun(run) {
    if (!run || isCodexSessionRun(run)) return -1;
    const events = Array.isArray(run.events) ? run.events : [];
    return events.length ? events.length - 1 : -1;
  }

  function clearSelection() {
    state.selectedIndex = -1;
    state.selectedTurnKey = "";
  }

  function resetSelectionForRun(run) {
    state.selectedTurnKey = "";
    state.selectedIndex = defaultSelectedIndexForRun(run);
  }

  function selectRun(run) {
    if (!run) return;
    state.activeRunId = run.id;
    state.userSelectedRun = true;
    resetSelectionForRun(run);
    applyDefaultTimelineView(run);
    saveViewState();
  }

  function syncTimelineModeControls() {
    state.timelineView = normalizeTimelineView(state.timelineView);
  }

  function applyRunLayout() {
    const layout = runLayoutMode(activeRun());
    if (els.workspace) els.workspace.dataset.runLayout = layout;
    const orderMap = RUN_LAYOUT_ORDERS[layout] || RUN_LAYOUT_ORDERS.review;
    RUN_LAYOUT_PANELS.forEach((panelId) => {
      const panel = els[panelId];
      if (!panel) return;
      panel.style.order = String(orderMap[panelId] || 80);
    });
  }

  function runLayoutMode(run) {
    if (!run) return "review";
    if (isCodexSessionRun(run)) return "desktop";
    const stateName = (run.lifecycle && run.lifecycle.state) || "";
    if (["running", "stale", "waiting"].includes(stateName)) return "live";
    return "review";
  }

  function applyDefaultTimelineView(run) {
    if (!run) return;
    state.timelineView = "execution";
  }

  function hasSpanTimeline(run) {
    if (!run || isRolloutSummaryMode(run)) return false;
    if (prefersSpanTimeline(run)) return true;
    const summary = timelineSpanBars(run);
    return Boolean(summary && summary.hasTimeAxis && summary.bars && summary.bars.length);
  }

  function syncViewPresetControl() {
    if (!els.viewPresetControl) return;
    els.viewPresetControl.value = normalizeViewPreset(state.viewPreset);
  }

  function syncSummaryModeControls() {
    const summaryMode = isRolloutSummaryMode(activeRun());
    const reason = summaryMode ? "Disabled for Desktop summary-only sessions; detailed trace panels are intentionally hidden." : "";
    [els.staleThresholdControl, els.viewPresetControl].forEach((control) => {
      if (!control) return;
      control.disabled = summaryMode;
      control.title = reason;
    });
  }

  function projectNameForRun(run) {
    return (run && (run.project || projectFromTraceMeta(run.traceMeta))) || "Unknown project";
  }

  function hiddenProjectStore(hiddenProjects) {
    if (hiddenProjects && typeof hiddenProjects.has === "function") return hiddenProjects;
    return new Set(Array.isArray(hiddenProjects) ? hiddenProjects : []);
  }

  function projectVisibilityRows(runs, hiddenProjects) {
    const hidden = hiddenProjectStore(hiddenProjects);
    return groupedRuns(runs).map((group) => ({
      project: group.project,
      count: group.runs.length,
      visible: !hidden.has(group.project),
    }));
  }

  function projectFilteredRuns(runs, hiddenProjects) {
    const hidden = hiddenProjectStore(hiddenProjects);
    return (Array.isArray(runs) ? runs : []).filter((run) => !hidden.has(projectNameForRun(run)));
  }

  function visibleRuns() {
    return projectFilteredRuns(state.runs, state.hiddenProjects);
  }

  function ensureActiveRunVisible(runs) {
    const visible = Array.isArray(runs) ? runs : visibleRuns();
    if (!visible.length) {
      state.activeRunId = "";
      clearSelection();
      return null;
    }
    const current = visible.find((run) => run.id === state.activeRunId);
    if (current) return current;
    const next = visible[0];
    state.activeRunId = next.id;
    resetSelectionForRun(next);
    state.userSelectedRun = false;
    applyDefaultTimelineView(next);
    return next;
  }

  function renderAttention() {
    const runs = visibleRuns();
    const counts = lifecycleCounts(runs);
    const pieces = [];
    if (counts.running) pieces.push(`${counts.running} running`);
    if (counts.idle) pieces.push(`${counts.idle} idle`);
    if (counts.stale) pieces.push(`${counts.stale} stale`);
    if (counts.failed) pieces.push(`${counts.failed} failed`);
    if (counts.waiting) pieces.push(`${counts.waiting} waiting`);
    const active = activeRun();
    const activeText = active ? `${active.label} · ${lifecycleMetricLabel(active.lifecycle || {})}` : "No active run";
    if (els.markdownExportButton) {
      els.markdownExportButton.disabled = !active;
      els.markdownExportButton.title = active && !active._detailsLoaded ? "Load this run, then export Markdown" : "Export the active run summary as Markdown";
    }
    document.title = state.viewerMeta && state.viewerMeta.live ? attentionTitle(counts) : "Codex Trace Viewer";
    if (!els.attentionBar) return;
    if (!runs.length || !pieces.length) {
      els.attentionBar.hidden = true;
      els.attentionBar.innerHTML = "";
      return;
    }
    els.attentionBar.hidden = false;
    els.attentionBar.innerHTML = `
      <div>
        <strong>${escapeHtml(pieces.join(" · "))}</strong>
        <span>${escapeHtml(activeText)}</span>
      </div>
      <button class="control-button subtle" type="button" data-action="latest-running">Latest active</button>
    `;
    const button = els.attentionBar.querySelector("[data-action='latest-running']");
    if (button) {
      button.addEventListener("click", () => {
        const run = visibleRuns().find((entry) => ["running", "stale", "failed", "waiting"].includes((entry.lifecycle || {}).state));
        if (!run) return;
        selectRun(run);
        render(RUN_SELECTION_PANELS);
        maybeLoadRunLevelOfDetail(run);
      });
    }
  }

  function lifecycleCounts(runs) {
    return (Array.isArray(runs) ? runs : []).reduce(
      (counts, run) => {
        const key = (run.lifecycle && run.lifecycle.state) || "unknown";
        if (key === "stale" && lifecycleMetricLabel(run.lifecycle || {}) === "Idle") {
          counts.idle += 1;
        } else {
          counts[key] = (counts[key] || 0) + 1;
        }
        return counts;
      },
      { running: 0, idle: 0, stale: 0, failed: 0, waiting: 0, completed: 0 }
    );
  }

  function attentionTitle(counts) {
    if (counts.failed) return `[${counts.failed} failed] Codex Trace Viewer`;
    if (counts.idle) return `[${counts.idle} idle] Codex Trace Viewer`;
    if (counts.stale) return `[${counts.stale} stale] Codex Trace Viewer`;
    if (counts.running) return `[${counts.running} running] Codex Trace Viewer`;
    return "Codex Trace Viewer";
  }

  function normalizeUsageObject(value) {
    const source = value && typeof value === "object" && !Array.isArray(value) ? value : {};
    const usage = {};
    ["input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens"].forEach((key) => {
      const number = Number(source[key]);
      if (Number.isFinite(number) && number > 0) usage[key] = number;
    });
    return usage;
  }

  function normalizeLifecycle(value, usage) {
    if (value && typeof value === "object" && !Array.isArray(value)) {
      const state = firstString(value.state) || (totalTokens(usage || {}) ? "completed" : "waiting");
      return {
        state,
        label: firstString(value.label) || lifecycleMetricLabel({ state }),
        detail: firstString(value.detail) || "Indexed run metadata",
      };
    }
    const state = firstString(value) || (totalTokens(usage || {}) ? "completed" : "waiting");
    return {
      state,
      label: lifecycleMetricLabel({ state }),
      detail: state === "completed" ? "Indexed token telemetry is available" : "Run details are lazy-loaded",
    };
  }

  function renderRuns() {
    renderProjectFilter(state.runs);
    const runs = visibleRuns();
    ensureActiveRunVisible(runs);
    els.runList.innerHTML = "";
    const truncated = Math.max(0, Number(state.viewerMeta.truncatedRunCount || 0));
    if (!state.runs.length) {
      const empty = document.createElement("div");
      empty.className = "run-empty";
      empty.innerHTML = `
        <strong>No threads yet</strong>
        <span>Start with <code>ctlens run --prompt "Inspect this repo."</code>, import a JSONL, or load the demo trace.</span>
        <button class="control-button subtle" type="button">Load Demo</button>
      `;
      const button = empty.querySelector("button");
      if (button) button.addEventListener("click", loadSample);
      els.runList.appendChild(empty);
      els.loadedSummary.textContent = "No thread loaded";
      return;
    }
    if (!runs.length) {
      const empty = document.createElement("div");
      empty.className = "run-empty";
      empty.innerHTML = `
        <strong>No visible threads</strong>
        <span>All loaded projects are hidden by the sidebar project selector.</span>
        <button class="control-button subtle" type="button">Show all projects</button>
      `;
      const button = empty.querySelector("button");
      if (button) {
        button.addEventListener("click", () => {
          state.hiddenProjects.clear();
          saveProjectVisibility();
          render();
        });
      }
      els.runList.appendChild(empty);
      els.loadedSummary.textContent = `0 of ${state.runs.length} threads visible`;
      return;
    }
    if (truncated) {
      const notice = document.createElement("div");
      notice.className = "run-truncation";
      const total = Number(state.viewerMeta.totalRunCount || state.runs.length + truncated);
      notice.textContent = `Showing newest ${state.runs.length} of ${formatNumber(total)} threads · ${formatNumber(truncated)} older ${plural(truncated, "thread")} omitted`;
      els.runList.appendChild(notice);
    }
    groupedRuns(runs).forEach((group) => {
      const showSourceBadges = shouldShowRunSourceBadges(group.runs);
      const heading = document.createElement("div");
      heading.className = "run-group-heading";
      heading.innerHTML = runGroupHeadingHtml(group);
      els.runList.appendChild(heading);
      group.runs.forEach((run) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "run-card" + (run.id === state.activeRunId ? " active" : "");
        button.innerHTML = runCardInnerHtml(run, showSourceBadges);
        button.addEventListener("mouseenter", () => prefetchThreadTurns(run));
        button.addEventListener("focus", () => prefetchThreadTurns(run));
        button.addEventListener("click", () => {
          selectRun(run);
          render(RUN_SELECTION_PANELS);
          maybeLoadRunLevelOfDetail(run);
        });
        els.runList.appendChild(button);
      });
    });
    const runText = runs.length === state.runs.length ? `Loaded ${state.runs.length} thread${state.runs.length === 1 ? "" : "s"}` : `Showing ${runs.length} of ${state.runs.length} threads`;
    const trendText = state.trendReports.length ? ` · ${state.trendReports.length} trend${state.trendReports.length === 1 ? "" : "s"}` : "";
    const truncationText = truncated ? ` · ${formatNumber(truncated)} older omitted` : "";
    els.loadedSummary.textContent = runText + trendText + truncationText;
  }

  function runGroupSourceSummary(runs) {
    const kinds = new Set((Array.isArray(runs) ? runs : []).map(sourceKindLabel));
    if (!kinds.size) return "";
    return kinds.size === 1 ? Array.from(kinds)[0] : "Mixed sources";
  }

  function shouldShowRunSourceBadges(runs) {
    const kinds = new Set((Array.isArray(runs) ? runs : []).map(sourceKindLabel));
    return kinds.size > 1;
  }

  function runGroupHeadingHtml(group) {
    return renderHelpers.runGroupHeadingHtml(group);
  }

  function runCardInnerHtml(run, showSourceBadges) {
    return renderHelpers.runCardInnerHtml(run, showSourceBadges);
  }

  function runCardEventSummary(run, eventCount) {
    const traceMeta = (run && run.traceMeta) || {};
    const source = firstString(run && run.source);
    const isThreadIndex = traceMeta.objectKind === "codex-thread" || source.startsWith("thread:");
    const hasLoadedEvidence = Boolean((run && run._detailsLoaded) || (run && run._turnsLoaded) || ((run && run.events) || []).length);
    if (isThreadIndex && !hasLoadedEvidence && Number(eventCount || 0) === 0) {
      return "Not loaded";
    }
    return `${formatNumber(eventCount)} events`;
  }

  function renderProjectFilter(runs) {
    if (!els.projectFilter) return;
    const rows = projectVisibilityRows(runs, state.hiddenProjects);
    const hardFilter = Array.isArray(state.viewerMeta.projectFilter) ? state.viewerMeta.projectFilter.filter((value) => firstString(value)) : [];
    if (!rows.length && !hardFilter.length) {
      els.projectFilter.hidden = true;
      els.projectFilter.innerHTML = "";
      return;
    }
    els.projectFilter.hidden = false;
    const showAllDisabled = rows.every((row) => row.visible);
    const projectList = rows.length
      ? `
        <div class="project-filter-list">
          ${rows
            .map(
              (row) => `
                <label class="project-toggle" title="${escapeHtml(row.project)}">
                  <input type="checkbox" data-project="${escapeHtml(row.project)}" ${row.visible ? "checked" : ""} />
                  <span>${escapeHtml(row.project)}</span>
                  <strong>${formatNumber(row.count)}</strong>
                </label>
              `
            )
            .join("")}
        </div>
      `
      : "";
    const hardFilterNote = hardFilter.length
      ? `<div class="server-filter-note">Server hard filter: ${escapeHtml(hardFilter.join(", "))}. Restart without <code>--include-project</code> to browse every imported project here.</div>`
      : "";
    els.projectFilter.innerHTML = `
      <div class="project-filter-heading">
        <span>Projects</span>
        <button type="button" data-action="show-all-projects" ${showAllDisabled ? "disabled" : ""}>Show all</button>
      </div>
      ${projectList}
      ${hardFilterNote}
    `;
    els.projectFilter.querySelectorAll("input[data-project]").forEach((input) => {
      input.addEventListener("change", () => {
        const project = input.getAttribute("data-project") || "";
        if (!project) return;
        if (input.checked) state.hiddenProjects.delete(project);
        else state.hiddenProjects.add(project);
        saveProjectVisibility();
        render();
      });
    });
    const showAll = els.projectFilter.querySelector("[data-action='show-all-projects']");
    if (showAll) {
      showAll.addEventListener("click", () => {
        state.hiddenProjects.clear();
        saveProjectVisibility();
        render();
      });
    }
  }

  function runUsageLabels(run) {
    const usage = (run && run.usage) || {};
    const tokens = totalTokens(usage);
    const hasUsage = tokens > 0;
    const detailsAvailable = Boolean((run && run._detailsLoaded) || hasUsage || (run && !run.source));
    if (detailsAvailable) {
      return {
        showTokenRow: true,
        tokenLabel: formatCompactNumber(tokens),
        tokenTitle: `${formatNumber(tokens)} tokens`,
        inputLabel: formatCompactNumber(usage.input_tokens || 0),
        outputLabel: formatCompactNumber(usage.output_tokens || 0),
      };
    }
    if (run && run._detailsLoading) {
      return {
        showTokenRow: true,
        tokenLabel: "Loading",
        tokenTitle: "Run details are loading",
        inputLabel: "Loading",
        outputLabel: "Loading",
      };
    }
    return {
      showTokenRow: false,
      tokenLabel: "",
      tokenTitle: "Run details are loaded on demand",
      inputLabel: "",
      outputLabel: "",
    };
  }

  function groupedRuns(runs) {
    const groups = [];
    const byProject = {};
    (Array.isArray(runs) ? runs : []).forEach((run) => {
      const project = projectNameForRun(run);
      if (!byProject[project]) {
        byProject[project] = { project, runs: [] };
        groups.push(byProject[project]);
      }
      byProject[project].runs.push(run);
    });
    return groups;
  }

  function projectFromTraceMeta(traceMeta) {
    const meta = traceMeta && typeof traceMeta === "object" ? traceMeta : {};
    const explicit = firstString(meta.project, meta.projectLabel);
    if (explicit) return explicit;
    const cwd = firstString(meta.cwd);
    if (!cwd) return "";
    const parts = cwd.split(/[\\/]/).filter(Boolean);
    return parts[parts.length - 1] || cwd;
  }

  function runSubtitleFromRow(row, traceMeta) {
    return firstString(row.subtitle, runSubtitleFromMeta({ traceMeta, project: row.project }));
  }

  function runSubtitleFromMeta(run) {
    const meta = (run && run.traceMeta) || {};
    const direct = firstString(meta.subtitle);
    if (direct) return compact(direct, 110);
    const project = firstString((run && run.project) || "", projectFromTraceMeta(meta));
    const role = roleSubtitleLabel(firstString(meta.agentRole, meta.agent_role, meta.threadSource, meta.thread_source), firstString(meta.parentThreadId, meta.parent_thread_id));
    const nickname = firstString(meta.agentNickname, meta.agent_nickname);
    const thread = shortThreadId(firstString(meta.threadId, meta.thread_id));
    return compact([project, role, nickname, thread].filter(Boolean).join(" · "), 110);
  }

  function roleSubtitleLabel(role, parentThreadId) {
    if (!parentThreadId) return "main";
    return role || "subagent";
  }

  function shortThreadId(value) {
    const text = firstString(value).replace(/^#+/, "");
    if (!text) return "";
    const friendly = text.match(/^thread-agent-(\d+)$/);
    if (friendly) return `#${friendly[1]}`;
    const parts = text.split("-");
    const suffix = parts.length ? parts[parts.length - 1] : text;
    return `#${suffix.slice(-6)}`;
  }

  function sourceKindLabel(run) {
    const sourceKind = firstString((run.traceMeta || {}).sourceKind, (run.traceMeta || {}).source_kind);
    if (sourceKind === "codex-session") return "Desktop";
    if (sourceKind === "captured-trace") return "Captured";
    if (run._detailsLoaded) return "Trace";
    return "Indexed";
  }

  function runPromptSummary(run) {
    const meta = run.traceMeta || {};
    const taskTitle = firstString(meta.taskTitle, meta.task_title);
    if (taskTitle && taskTitle !== run.label) return compact(taskTitle, 96);
    const metaSummary = firstString(meta.promptSummary, meta.prompt_summary);
    if (metaSummary) return compact(metaSummary, 96);
    if (!run._detailsLoaded) {
      const origin = firstString(meta.originator, meta.threadSource, meta.thread_source);
      const role = firstString(meta.agentRole, meta.agent_role);
      return compact([origin, role].filter(Boolean).join(" · "), 96);
    }
    const spawn = (run.events || []).find((event) => itemType(event) === "collab_tool_call" && getItem(event).prompt);
    if (spawn) return compact(getItem(spawn).prompt, 96);
    const note = (run.events || []).find((event) => itemType(event) === "agent_message" && getItem(event).text);
    if (note) return compact(getItem(note).text, 96);
    return "";
  }

  function renderMetrics() {
    const run = activeRun();
    if (!run) {
      els.metricPanel.innerHTML = "";
      return;
    }
    const usage = run.usage;
    const usageStatus = run.usageTelemetry || usageTelemetry(run.events || [], usage, run.lifecycle || {});
    const hasUsage = usageStatus.hasUsage;
    const eventCount = eventCountForDisplay(run);
    const metrics = [
      {
        label: isCodexSessionRun(run) ? "Cumulative Tokens" : "Token Use",
        value: hasUsage ? usageStatus.totalTokens : usageStatus.valueLabel,
        title: usageStatus.title,
        detail: hasUsage ? `${formatCompactNumber(usage.input_tokens || 0)} in · ${formatCompactNumber(usage.output_tokens || 0)} out · ${usageStatus.label}` : usageStatus.detail,
      },
      {
        label: "Cache",
        value: hasUsage ? usage.cached_input_tokens || 0 : "N/A",
        title: hasUsage ? `${formatNumber(usage.cached_input_tokens || 0)} cached input tokens` : usageStatus.title,
        detail: hasUsage ? `${percent(usage.cached_input_tokens || 0, Math.max(usage.input_tokens || 0, 1))} of input` : "Needs a usage object",
      },
      {
        label: isCodexSessionRun(run) ? "Session Span" : "Duration",
        value: run.timelineDurationMs || 0,
        display: run.timelineMode === "time" ? formatElapsed(run.timelineDurationMs || 0) : "By event",
        title: run.timelineMode === "time" ? `${formatNumber(run.timelineDurationMs || 0)} ms` : "No captured timestamps found",
        detail: run.timelineMode === "time" ? (isCodexSessionRun(run) ? "First to last rollout timestamp" : "First to last captured event") : "Trace has no time axis",
      },
      {
        label: "Events",
        value: eventCount,
        detail: eventMetricDetail(run, eventCount),
      },
      {
        label: "Run State",
        value: (run.lifecycle || {}).label || "Unknown",
        display: lifecycleMetricLabel(run.lifecycle || {}),
        title: (run.lifecycle || {}).detail || "Lifecycle unavailable",
        detail: `${(run.lifecycle || {}).detail || "Lifecycle unavailable"} · ${traceQualityLabel(run.status)}`,
      },
    ];
    els.metricPanel.innerHTML = metricCardsHtml(metrics);
  }

  function renderRolloutSummary() {
    const run = activeRun();
    if (!els.rolloutSummaryPanel) return;
    if (!run || !isCodexSessionRun(run) || run._detailsLoaded) {
      els.rolloutSummaryPanel.hidden = true;
      els.rolloutSummaryPanel.innerHTML = "";
      return;
    }
    const indexedEvents = eventCountForDisplay(run);
    const renderedEvents = (run.events || []).length;
    const canLoadDetail = !run._detailsLoaded && run.source;
    const summaryHint = canLoadDetail
      ? (serverTurnSummaries(run).length ? "Turn summaries are loaded; raw event replay stays on demand." : "Indexed from Codex Desktop sessions; load detail only when you need the full event replay.")
      : summaryOnlyReason(renderedEvents);
    els.rolloutSummaryPanel.hidden = false;
    els.rolloutSummaryPanel.innerHTML = rolloutSummaryHtml({
      summaryHint,
      summaryOnlyReason: summaryOnlyReason(renderedEvents),
      indexedEvents,
      canLoadDetail,
    });
  }

  function summaryOnlyReason(renderedEvents) {
    const rendered = Number(renderedEvents || 0);
    return `Full Desktop rollout replay is not rendered here; this view keeps ${formatCompactNumber(rendered)} synthetic summary ${plural(rendered, "event")} out of timeline panels to avoid false precision.`;
  }

  function renderSessionContext() {
    const run = activeRun();
    if (!els.sessionContextPanel) return;
    if (!run || !isCodexSessionRun(run)) {
      els.sessionContextPanel.hidden = true;
      els.sessionContextPanel.innerHTML = "";
      return;
    }
    els.sessionContextPanel.hidden = false;
    els.sessionContextPanel.innerHTML = sessionContextHtml(sessionContextRows(run));
  }

  function sessionContextRows(run) {
    const meta = (run && run.traceMeta) || {};
    const runtime = ((run && run.runtimes) || [])[0] || {};
    const cwd = firstString(meta.cwd);
    const originator = firstString(meta.originator);
    const cliVersion = firstString(meta.cliVersion, meta.cli_version);
    const threadId = firstString(meta.threadId, meta.thread_id);
    const parentThreadId = firstString(meta.parentThreadId, meta.parent_thread_id);
    const role = roleSubtitleLabel(firstString(meta.agentRole, meta.agent_role, meta.threadSource, meta.thread_source), parentThreadId);
    const nickname = firstString(meta.agentNickname, meta.agent_nickname);
    const started = shortIsoTimeLabel(firstString(meta.firstTimestamp, meta.first_timestamp)) || (Number.isFinite(run && run.timelineStartMs) && run.timelineStartMs ? formatTimeOnly(run.timelineStartMs) : "-");
    const modelSpec = [runtime.model, runtime.reasoning].filter(Boolean).join(" · ");
    const agentLabel = [role || "main", nickname].filter(Boolean).join(" · ");
    const captures = linkedCaptures(run);
    const rows = [
      { label: "Working dir", value: cwd ? middleEllipsis(cwd, 48) : "Unknown", title: cwd || "", className: "path-value" },
      { label: "Originator", value: [originator || "Unknown", cliVersion ? `cli ${cliVersion}` : ""].filter(Boolean).join(" · ") },
      { label: "Thread", value: `${shortThreadId(threadId) || "-"} · started ${started} · parent: ${parentThreadId ? shortThreadId(parentThreadId) : "none"}`, title: threadId || "", className: "machine-value" },
      { label: "Agent", value: modelSpec ? `${agentLabel} (${modelSpec})` : agentLabel, className: "machine-value" },
    ];
    if (captures.length) {
      rows.push({ label: "Captures", value: `${captures.length} linked ${plural(captures.length, "capture")}` });
    }
    return rows;
  }

  function turnKey(turn) {
    if (!turn) return "";
    const stableTurnId = firstString(turn.turnId, turn.turn_id);
    if (stableTurnId) return `id:${stableTurnId}`;
    return [
      Number.isFinite(Number(turn.number)) ? Number(turn.number) : "",
      Number.isFinite(Number(turn.startMs)) ? Number(turn.startMs) : "",
      Number.isFinite(Number(turn.endMs)) ? Number(turn.endMs) : "",
      Number.isFinite(Number(turn.targetIndex)) ? Number(turn.targetIndex) : "",
    ].join(":");
  }

  function turnKeyParts(key) {
    const parts = String(key || "").split(":");
    const field = (index) => {
      const value = Number(parts[index]);
      return Number.isFinite(value) ? value : NaN;
    };
    return {
      number: field(0),
      startMs: field(1),
      endMs: field(2),
      targetIndex: field(3),
    };
  }

  function finiteEqual(left, right) {
    return Number.isFinite(Number(left)) && Number.isFinite(Number(right)) && Number(left) === Number(right);
  }

  function findTurnBySelectionKey(run, key) {
    const turns = turnSummariesForDisplay(run);
    if (!key || !turns.length) return null;
    const exact = turns.find((turn) => turnKey(turn) === key);
    if (exact) return exact;
    if (String(key).startsWith("id:")) {
      const savedId = String(key).slice(3);
      const byId = turns.find((turn) => firstString(turn.turnId, turn.turn_id) === savedId);
      if (byId) return byId;
    }
    const saved = turnKeyParts(key);
    if (Number.isFinite(saved.number)) {
      const numbered = turns.filter((turn) => finiteEqual(turn.number, saved.number));
      if (numbered.length === 1) return numbered[0];
      if (numbered.length > 1 && Number.isFinite(saved.startMs)) {
        return numbered
          .slice()
          .sort((left, right) => Math.abs(Number(left.startMs || 0) - saved.startMs) - Math.abs(Number(right.startMs || 0) - saved.startMs))[0];
      }
    }
    if (Number.isFinite(saved.startMs)) {
      const byStart = turns
        .filter((turn) => Number.isFinite(Number(turn.startMs)))
        .slice()
        .sort((left, right) => Math.abs(Number(left.startMs) - saved.startMs) - Math.abs(Number(right.startMs) - saved.startMs));
      if (byStart.length && Math.abs(Number(byStart[0].startMs) - saved.startMs) <= 1000) return byStart[0];
    }
    if (Number.isFinite(saved.targetIndex)) {
      return turns.find((turn) => finiteEqual(turn.targetIndex, saved.targetIndex)) || null;
    }
    return null;
  }

  function reconcileSelectedTurnSelection(run, previousKey = state.selectedTurnKey) {
    if (!run || !previousKey) return null;
    const turn = findTurnBySelectionKey(run, previousKey);
    if (!turn) return null;
    state.selectedTurnKey = turnKey(turn);
    return turn;
  }

  function selectedTurnForRun(run) {
    if (!run || !state.selectedTurnKey) return null;
    return findTurnBySelectionKey(run, state.selectedTurnKey);
  }

  const COORDINATION_MODES = {
    "main-only": { label: "Main-only", detail: "Main thread handled the turn without delegated agents." },
    "scout-only": { label: "Scout only", detail: "Delegated reading or exploration without an execution/review loop." },
    "execute-only": { label: "Execute only", detail: "A scoped execution happened without a captured independent review." },
    "execute-review": { label: "Execute + review", detail: "Execution and independent review were both observed." },
    "multi-round": { label: "Multi-round", detail: "Exploration, execution, and review signals were all observed." },
    "critic-only": { label: "Critic only", detail: "Review or critique happened without captured execution." },
    "human-gated": { label: "Human-gated", detail: "The turn prepared an action that should remain user-confirmed." },
    "external-probe": { label: "External probe", detail: "External provider activity was observed." },
  };

  function normalizeCoordinationMode(value) {
    const mode = String(value || "").toLowerCase().replace(/[\s_]+/g, "-");
    return Object.prototype.hasOwnProperty.call(COORDINATION_MODES, mode) ? mode : "main-only";
  }

  function coordinationModeLabel(mode) {
    return (COORDINATION_MODES[normalizeCoordinationMode(mode)] || COORDINATION_MODES["main-only"]).label;
  }

  function coordinationModeDetail(mode) {
    return (COORDINATION_MODES[normalizeCoordinationMode(mode)] || COORDINATION_MODES["main-only"]).detail;
  }

  function normalizeCoordinationRoles(values) {
    const rows = Array.isArray(values) ? values : String(values || "").split(/[,\s]+/);
    const roles = new Set();
    rows.forEach((value) => {
      const type = normalizedAgentType(value);
      if (type && !["main", "tool", "files"].includes(type)) roles.add(type);
    });
    return Array.from(roles).sort((a, b) => timelineAgentSortRank(a) - timelineAgentSortRank(b) || a.localeCompare(b));
  }

  function inferCoordinationModeFromSignals(signals = {}) {
    const roles = new Set(normalizeCoordinationRoles(signals.roles || []));
    const toolCount = Number(signals.toolCount || 0);
    const fileCount = Number(signals.fileCount || 0);
    const subagentCount = Number(signals.subagentCount || 0);
    const hasExplorer = roles.has("explorer");
    const hasReviewer = roles.has("reviewer");
    const hasExecutor = roles.has("mech-executor") || fileCount > 0;
    let mode = "main-only";
    if (signals.externalProvider) mode = "external-probe";
    else if (signals.humanGated) mode = "human-gated";
    else if (hasExplorer && hasExecutor && hasReviewer) mode = "multi-round";
    else if (hasExecutor && hasReviewer) mode = "execute-review";
    else if (hasReviewer && !hasExecutor) mode = "critic-only";
    else if (hasExplorer && !hasExecutor && !hasReviewer) mode = "scout-only";
    else if (hasExecutor) mode = "execute-only";
    else if (roles.size || subagentCount > 0) mode = "scout-only";
    return {
      mode,
      roles: Array.from(roles),
      toolCount,
      fileCount,
      subagentCount,
    };
  }

  function renderThreadTurns() {
    const run = activeRun();
    if (!els.threadTurnsPanel) return;
    if (!run || !isCodexSessionRun(run)) {
      els.threadTurnsPanel.hidden = true;
      els.threadTurnsPanel.innerHTML = "";
      return;
    }
    els.threadTurnsPanel.hidden = false;
    const turns = turnSummariesForDisplay(run);
    if (!run._turnsLoaded && !run._detailsLoaded) {
      const loading = run._turnsLoading;
      els.threadTurnsPanel.innerHTML = threadTurnsLoadPromptHtml(loading);
      const button = els.threadTurnsPanel.querySelector("[data-action='load-thread-turns']");
      if (button) button.addEventListener("click", () => loadThreadTurns(run.id));
      return;
    }
    if (!turns.length) {
      els.threadTurnsPanel.innerHTML = threadTurnsEmptyHtml();
      return;
    }
    const selectedTurn = selectedTurnForRun(run);
    const selectedKey = selectedTurn ? turnKey(selectedTurn) : "";
    const latestFirst = turns.slice().reverse().map((turn) => {
      const key = turnKey(turn);
      return Object.assign({}, turn, {
        key,
        selected: selectedKey === key,
        coordinationModeLabel: coordinationModeLabel(turn.coordinationMode),
        coordinationModeDetail: coordinationModeDetail(turn.coordinationMode),
      });
    });
    els.threadTurnsPanel.innerHTML = threadTurnsListHtml(latestFirst, selectedKey);
    els.threadTurnsPanel.querySelectorAll("[data-turn-key]").forEach((button) => {
      const prefetch = () => prefetchTurnDetails(run, button.getAttribute("data-turn-key") || "");
      button.addEventListener("mouseenter", prefetch);
      button.addEventListener("focus", prefetch);
      button.addEventListener("click", () => {
        const key = button.getAttribute("data-turn-key") || "";
        state.userSelectedRun = true;
        if (state.selectedTurnKey === key) {
          clearSelection();
        } else {
          state.selectedTurnKey = key;
          state.selectedIndex = -1;
          state.timelineView = "execution";
          maybeLoadSelectedTurnDetails(run);
        }
        saveViewState();
        render(TURN_DETAIL_PANELS);
        if (state.selectedTurnKey && els.timelinePanel && typeof els.timelinePanel.scrollIntoView === "function") {
          els.timelinePanel.scrollIntoView({ block: "start", behavior: "smooth" });
        }
      });
    });
  }

  function eventCountForDisplay(run) {
    return Number((run && run.eventCount) || ((run && run.events) || []).length || 0);
  }

  function eventMetricDetail(run, eventCount) {
    const rendered = ((run && run.events) || []).length;
    if (isRolloutSummaryMode(run)) {
      return `${formatCompactNumber(eventCount)} raw · ${formatCompactNumber(rendered)} synthetic · ${laneSummary(run)}`;
    }
    if (isCodexSessionRun(run) && serverTurnSummaries(run).length && !rendered) {
      return `${formatCompactNumber(eventCount)} raw · ${formatCompactNumber(serverTurnSummaries(run).length)} turns · raw replay on demand`;
    }
    const parts = [];
    if (rendered && eventCount && rendered !== eventCount) {
      parts.push(`${formatCompactNumber(rendered)} rendered`);
    }
    const turnCount = turnCountForDisplay(run);
    parts.push(`${delegationDetail(run)} · ${formatCompactNumber(turnCount)} ${plural(turnCount, "turn")}`);
    return parts.join(" · ");
  }

  function turnCountForDisplay(run) {
    const serverTurns = serverTurnSummaries(run);
    if (serverTurns.length) return serverTurns.length;
    if (isCodexSessionRun(run) && run._detailsLoaded) {
      const desktopTurns = desktopTurnSummaries(run);
      if (desktopTurns.length) return desktopTurns.length;
    }
    return (run && run.turns) || 0;
  }

  function isCodexSessionRun(run) {
    const meta = (run && run.traceMeta) || {};
    return firstString(meta.sourceKind, meta.source_kind) === "codex-session";
  }

  function isRolloutSummaryMode(run) {
    if (!run || !isCodexSessionRun(run)) return false;
    if (serverTurnSummaries(run).length) return false;
    const indexedEvents = eventCountForDisplay(run);
    const renderedEvents = (run.events || []).length;
    return indexedEvents > 0 && indexedEvents > Math.max(renderedEvents * 3, renderedEvents + 10);
  }

  function prefersSpanTimeline(run) {
    return Boolean(run && isCodexSessionRun(run) && (serverTurnSummaries(run).length || (run._detailsLoaded && desktopTurnSummaries(run).length)));
  }

  function renderSessionComparison() {
    const runs = comparisonReadyRuns();
    if (!runs || runs.length < 2) {
      els.comparisonPanel.hidden = true;
      els.comparisonInsights.innerHTML = "";
      els.comparisonTable.innerHTML = "";
      return;
    }
    const summary = summarizeSessionComparison(runs, state.activeRunId, state.comparisonSort, state.comparisonFilter);
    syncComparisonControls(summary.sort, summary.filter);
    els.comparisonPanel.hidden = false;
    els.comparisonExportButton.disabled = false;
    const sessionText = summary.filter === "all" ? `${summary.sessionCount} threads` : `${summary.sessionCount} of ${summary.allSessionCount} threads · ${titleCase(summary.filter)}`;
    const flaggedText = summary.flaggedSessionCount ? ` · ${summary.flaggedSessionCount} flagged` : "";
    els.comparisonSubtitle.textContent = `${sessionText} · ${formatCompactNumber(summary.totalTokens)} tokens · ${formatElapsed(summary.totalDurationMs)} captured${flaggedText}`;
    els.comparisonInsights.innerHTML = comparisonInsightsHtml(summary.insights);
    els.comparisonTable.innerHTML = comparisonTableHtml(summary);
    els.comparisonTable.querySelectorAll(".comparison-sort").forEach((button) => {
      button.addEventListener("click", () => {
        const field = button.getAttribute("data-sort-field") || "duration";
        state.comparisonSort = nextComparisonSort(state.comparisonSort, field);
        saveViewState();
        renderSessionComparison();
      });
    });
    els.comparisonTable.querySelectorAll(".comparison-row").forEach((row) => {
      row.addEventListener("click", () => {
        const run = state.runs.find((entry) => entry.id === row.getAttribute("data-run-id"));
        if (!run) return;
        selectRun(run);
        render(RUN_SELECTION_PANELS);
        maybeLoadRunLevelOfDetail(run);
      });
    });
  }

  function renderDelegationFit() {
    const runs = comparisonReadyRuns();
    if (!runs || !runs.length) {
      els.delegationFitPanel.hidden = true;
      els.delegationFitGrid.innerHTML = "";
      return;
    }
    const summary = summarizeDelegationFit(runs, state.activeRunId);
    els.delegationFitPanel.hidden = false;
    els.delegationFitSubtitle.textContent = `${summary.runCount} ${plural(summary.runCount, "thread")} · ${summary.candidateCount} ${plural(summary.candidateCount, "fit signal")}`;
    els.delegationFitGrid.innerHTML = delegationFitGridHtml([
      { label: "Reasonable", value: summary.reasonableDelegationCount, detail: "delegated runs without fit flags" },
      { label: "Over", value: summary.overdelegationCandidateCount, detail: "small delegated runs" },
      { label: "Under", value: summary.underdelegationCandidateCount, detail: "missing review or scout candidates" },
      { label: "Lifecycle", value: summary.lifecycleIssueCount, detail: "open, orphaned, premature, or late close" },
    ]);
  }

  function syncComparisonControls(sort, filter) {
    els.comparisonStateFilter.value = filter;
    els.comparisonSortField.value = sort.field;
    els.comparisonSortDirection.textContent = sort.direction === "asc" ? "Asc" : "Desc";
    els.comparisonSortDirection.setAttribute("aria-label", `Sort ${sort.direction === "asc" ? "ascending" : "descending"}`);
  }

  function exportComparisonJson() {
    const payload = comparisonExportPayload(comparisonReadyRuns(), state.activeRunId, state.comparisonSort, state.comparisonFilter);
    const filename = `codex-trace-comparison-${timestampForFilename(new Date())}.json`;
    downloadJson(filename, payload);
    if (els.comparisonExportLabel) {
      els.comparisonExportLabel.textContent = "Exported";
      window.setTimeout(() => {
        if (els.comparisonExportLabel) els.comparisonExportLabel.textContent = "Export JSON";
      }, 1600);
    }
  }

  function exportActiveRunMarkdown() {
    const run = activeRun();
    if (!run) return;
    if (!run._detailsLoaded && run.source) {
      loadRunDetails(run.id);
      return;
    }
    const filename = `codex-trace-${safeFilename(run.label || run.id)}-${timestampForFilename(new Date())}.md`;
    downloadText(filename, markdownForRun(run), "text/markdown");
    if (els.markdownExportLabel) {
      els.markdownExportLabel.textContent = "Exported";
      window.setTimeout(() => {
        if (els.markdownExportLabel) els.markdownExportLabel.textContent = "Export MD";
      }, 1600);
    }
  }

  function markdownForRun(run) {
    const usage = run.usage || {};
    const performance = summarizePerformance(run);
    const delegation = summarizeDelegation(run);
    const flags = performanceFlags(run);
    const lines = [
      `# ${run.label || run.id || "Codex Trace"}`,
      "",
      `- Context: ${run.subtitle || runSubtitleFromMeta(run) || "Unknown context"}`,
      `- Source: ${run.source || run.id || ""}`,
      `- Project: ${run.project || projectFromTraceMeta(run.traceMeta) || "Unknown project"}`,
      `- State: ${(run.lifecycle || {}).label || "Unknown"} (${(run.lifecycle || {}).detail || "no detail"})`,
      `- Events: ${formatNumber(run.eventCount || (run.events || []).length || 0)}`,
      `- Duration: ${run.timelineMode === "time" ? formatElapsed(run.timelineDurationMs || 0) : "no time axis"}`,
      `- Tokens: ${formatCompactNumber(totalTokens(usage))} (${formatCompactNumber(usage.input_tokens || 0)} input, ${formatCompactNumber(usage.output_tokens || 0)} output, ${formatCompactNumber(usage.cached_input_tokens || 0)} cached)`,
      "",
      "## Runtime",
    ];
    (run.runtimes || []).forEach((runtime) => {
      lines.push(`- ${runtime.actor}: ${runtime.model || "model unknown"} ${runtime.reasoning || ""} · ${runtimeTokenSummary(runtime, run)}`.trim());
    });
    if (!(run.runtimes || []).length) lines.push("- No runtime records.");
    lines.push("", "## Delegation");
    if (delegation.links.length) {
      delegation.links.forEach((link) => {
        const parts = [link.stateLabel, link.durationLabel, link.model || "", link.reasoning || "", link.waitScopeLabel || ""].filter(Boolean);
        lines.push(`- ${link.label}: ${parts.join(" · ")} · ${link.threadLabel}`);
      });
    } else {
      lines.push("- No delegated agents captured.");
    }
    lines.push("", "## Diagnostics");
    if (flags.length) {
      flags.forEach((flag) => lines.push(`- ${flag.severity || "info"}: ${flag.label} - ${flag.evidence || flag.code}`));
    } else {
      lines.push("- No performance flags.");
    }
    lines.push("");
    return lines.join("\n");
  }

  function comparisonReadyRuns() {
    return visibleRuns().filter((run) => run && (run._detailsLoaded || (Array.isArray(run.events) && run.events.length > 0)));
  }

  function downloadJson(filename, payload) {
    downloadText(filename, JSON.stringify(payload, null, 2) + "\n", "application/json");
  }

  function downloadText(filename, text, type) {
    const blob = new Blob([text], { type: type || "text/plain" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  }

  function timestampForFilename(date) {
    return date.toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z");
  }

  function safeFilename(value) {
    return String(value || "run")
      .toLowerCase()
      .replace(/[^a-z0-9._-]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 72) || "run";
  }

  function summarizeSessionComparison(runs, activeRunId, sort, filter) {
    const normalizedSort = normalizeComparisonSort(sort);
    const normalizedFilter = normalizeComparisonFilter(filter);
    const allRows = runs.map((run) => comparisonRowForRun(run, activeRunId));
    const rows = allRows.filter((row) => comparisonRowMatchesFilter(row, normalizedFilter));
    rows.sort((a, b) => compareComparisonRows(a, b, normalizedSort));
    const slowest = rows.find((row) => row.durationMs > 0) || rows[0];
    const priciest = rows.find((row) => row.tokens > 0) || rows[0];
    const mostDelegated = rows.slice().sort((a, b) => b.subagentCount - a.subagentCount || b.commandCount - a.commandCount)[0];
    const flagCounts = comparisonFlagCounts(rows);
    const topFlag = topFlagEntry(flagCounts);
    return {
      rows,
      sort: normalizedSort,
      filter: normalizedFilter,
      sessionCount: rows.length,
      allSessionCount: allRows.length,
      totalTokens: rows.reduce((sum, row) => sum + row.tokens, 0),
      totalDurationMs: rows.reduce((sum, row) => sum + row.durationMs, 0),
      flaggedSessionCount: countWhere(rows, (row) => (row.flags || []).length > 0),
      flagCounts,
      insights: [
        slowest ? comparisonInsight("Slowest", slowest.label, slowest.durationLabel, slowest.durationTitle) : null,
        priciest ? comparisonInsight("Most tokens", priciest.label, priciest.tokenLabel, priciest.tokenTitle) : null,
        mostDelegated ? comparisonInsight("Most delegation", mostDelegated.label, `${mostDelegated.subagentCount} agents`, `${mostDelegated.commandCount} completed commands`) : null,
        topFlag ? comparisonInsight("Top flag", topFlag.label, `${formatCompactNumber(topFlag.count)} ${plural(topFlag.count, "hit")}`, `${topFlag.count} ${plural(topFlag.count, "flag occurrence")}`) : null,
      ].filter(Boolean),
    };
  }

  function summarizeDelegationFit(runs, activeRunId) {
    const rows = (Array.isArray(runs) ? runs : []).map((run) => comparisonRowForRun(run, activeRunId));
    const overRows = rows.filter((row) => rowHasFlag(row, "small-task-delegated"));
    const reviewRows = rows.filter((row) => rowHasFlag(row, "review-gate-missing-candidate"));
    const scoutRows = rows.filter((row) => rowHasFlag(row, "scout-missing-candidate"));
    const lifecycleRows = rows.filter((row) =>
      ["completed-open", "orphaned-agent", "closed-unwaited", "close-lagged"].some((code) => rowHasFlag(row, code))
    );
    const delegatedRows = rows.filter((row) => row.subagentCount > 0);
    const reasonableRows = delegatedRows.filter((row) => !rowHasFlag(row, "small-task-delegated") && !lifecycleRows.includes(row));
    return {
      rows,
      runCount: rows.length,
      candidateCount: overRows.length + reviewRows.length + scoutRows.length + lifecycleRows.length,
      reasonableDelegationCount: reasonableRows.length,
      overdelegationCandidateCount: overRows.length,
      underdelegationCandidateCount: reviewRows.length + scoutRows.length,
      reviewGateMissingCandidateCount: reviewRows.length,
      scoutMissingCandidateCount: scoutRows.length,
      lifecycleIssueCount: lifecycleRows.length,
    };
  }

  function rowHasFlag(row, code) {
    return Array.isArray(row && row.flags) && row.flags.some((flag) => flag && flag.code === code);
  }

  function comparisonExportPayload(runs, activeRunId, sort, filter) {
    const summary = summarizeSessionComparison(runs, activeRunId, sort, filter);
    const rows = summary.rows.map((row) => comparisonExportRow(row));
    return {
      schema_version: COMPARISON_SCHEMA_VERSION,
      generated_at: new Date().toISOString(),
      source: "codex-trace-viewer",
      filter: summary.filter,
      sort: summary.sort,
      run_count: rows.length,
      all_run_count: summary.allSessionCount,
      rows,
      totals: comparisonExportTotals(rows),
      leaders: comparisonExportLeaders(rows),
    };
  }

  function comparisonExportRow(row) {
    const usage = row.usage || {};
    return {
      id: row.id,
      label: row.label,
      source: row.source || row.id,
      duration_ms: row.durationMs,
      event_count: row.eventCount,
      turn_count: row.turnCount,
      actor_count: row.actorCount,
      subagent_count: row.subagentCount,
      command_count: row.commandCount,
      completed_command_count: row.completedCommandCount || 0,
      idle_gap_count: row.idleGapCount,
      file_touch_count: Number.isFinite(row.fileTouchCount) ? row.fileTouchCount : null,
      read_breadth_count: Number.isFinite(row.readBreadthCount) ? row.readBreadthCount : null,
      max_concurrent_agents: row.maxConcurrentAgents || 0,
      parallel_efficiency: Number.isFinite(row.parallelEfficiency) ? row.parallelEfficiency : null,
      main_wait_blocked_ms: row.mainWaitBlockedMs || 0,
      tokens_per_command: Number.isFinite(row.tokensPerCommand) ? row.tokensPerCommand : null,
      total_tokens: row.tokens,
      input_tokens: usage.input_tokens || 0,
      output_tokens: usage.output_tokens || 0,
      cached_input_tokens: usage.cached_input_tokens || 0,
      cache_ratio: usage.input_tokens ? (usage.cached_input_tokens || 0) / usage.input_tokens : null,
      usage_state: row.usageState,
      lifecycle_state: row.lifecycleState,
      coordination_mode: row.coordinationMode || "main-only",
      slow_path: comparisonExportSlowPath(row.slowPath),
      flags: (row.flags || []).map((flag) => ({
        code: flag.code,
        label: flag.label,
        severity: flag.severity,
        evidence: flag.evidence,
        target_index: Number.isFinite(flag.targetIndex) ? flag.targetIndex : null,
      })),
    };
  }

  function comparisonExportTotals(rows) {
    const completedCommandCount = rows.reduce((sum, row) => sum + (row.completed_command_count || 0), 0);
    const totalTokens = rows.reduce((sum, row) => sum + row.total_tokens, 0);
    return {
      duration_ms: rows.reduce((sum, row) => sum + (row.duration_ms || 0), 0),
      event_count: rows.reduce((sum, row) => sum + row.event_count, 0),
      turn_count: rows.reduce((sum, row) => sum + row.turn_count, 0),
      subagent_count: rows.reduce((sum, row) => sum + row.subagent_count, 0),
      command_count: rows.reduce((sum, row) => sum + row.command_count, 0),
      completed_command_count: completedCommandCount,
      idle_gap_count: rows.reduce((sum, row) => sum + row.idle_gap_count, 0),
      total_tokens: totalTokens,
      input_tokens: rows.reduce((sum, row) => sum + row.input_tokens, 0),
      output_tokens: rows.reduce((sum, row) => sum + row.output_tokens, 0),
      cached_input_tokens: rows.reduce((sum, row) => sum + row.cached_input_tokens, 0),
      tokens_per_command: completedCommandCount ? totalTokens / completedCommandCount : null,
      reported_usage_runs: countWhere(rows, (row) => row.usage_state === "reported" || row.usage_state === "partial"),
      pending_usage_runs: countWhere(rows, (row) => row.usage_state === "pending"),
      missing_usage_runs: countWhere(rows, (row) => row.usage_state === "missing"),
      flagged_runs: countWhere(rows, (row) => Array.isArray(row.flags) && row.flags.length > 0),
      flag_counts: comparisonFlagCounts(rows),
    };
  }

  function comparisonFlagCounts(rows) {
    const counts = {};
    (Array.isArray(rows) ? rows : []).forEach((row) => {
      (Array.isArray(row.flags) ? row.flags : []).forEach((flag) => {
        const code = flag && typeof flag === "object" ? String(flag.code || "") : "";
        if (!code) return;
        counts[code] = (counts[code] || 0) + 1;
      });
    });
    return sortedCountObject(counts);
  }

  function sortedCountObject(counts) {
    return Object.entries(counts || {})
      .filter((entry) => Number.isFinite(Number(entry[1])) && Number(entry[1]) > 0)
      .sort((a, b) => Number(b[1]) - Number(a[1]) || a[0].localeCompare(b[0]))
      .reduce((result, entry) => {
        result[entry[0]] = Number(entry[1]);
        return result;
      }, {});
  }

  function topFlagEntry(counts) {
    const selected = Object.entries(counts || {})[0];
    if (!selected) return null;
    return { code: selected[0], label: flagCodeLabel(selected[0]), count: Number(selected[1] || 0) };
  }

  function flagCodeLabel(code) {
    return titleCase(String(code || "flag").replace(/-/g, " "));
  }

  function comparisonRowForRun(run, activeRunId) {
    const key = comparisonRowCacheKey(run);
    if (!run._comparisonRowCache || run._comparisonRowCache.key !== key) {
      run._comparisonRowCache = { key, row: buildComparisonRowForRun(run) };
    }
    return Object.assign({}, run._comparisonRowCache.row, { active: run.id === activeRunId });
  }

  function comparisonRowCacheKey(run) {
    return [
      (run.events || []).length,
      run.lastEventMs,
      (run.lifecycle || {}).state,
      (run.lifecycle || {}).detail,
      thresholdValue("comparisonSlowRunMs", DEFAULT_THRESHOLDS.comparisonSlowRunMs),
      thresholdValue("comparisonTokenHeavyTokens", DEFAULT_THRESHOLDS.comparisonTokenHeavyTokens),
      thresholdValue("idleGapMs", DEFAULT_THRESHOLDS.idleGapMs),
    ].join("|");
  }

  function comparisonFileTouchCount(run) {
    const paths = (Array.isArray(run && run.events) ? run.events : []).map(comparisonFileEventPath).filter(Boolean);
    return new Set(paths).size;
  }

  function comparisonFileEventPath(event) {
    if (!event || (event._actor !== "files" && itemType(event) !== "file_change")) return "";
    const item = getItem(event);
    return firstString(item.path, item.file, item.filename, event.path, event.file, event.filename);
  }

  function buildComparisonRowForRun(run) {
    const performance = summarizePerformance(run);
    const subagentCount = subagentActors(run).length;
    const commandCount = countWhere(run.events || [], (event) => itemType(event) === "command_execution" && eventType(event).endsWith(".completed"));
    const fileTouchCount = comparisonFileTouchCount(run);
    const usage = run.usage || {};
    const tokens = totalTokens(run.usage || {});
    const hasTimeAxis = run.timelineMode === "time";
    const row = {
      id: run.id,
      label: run.label || run.id || "Trace run",
      subtitle: run.subtitle || runSubtitleFromMeta(run),
      source: run.source || run.id || "",
      sourceKind: sourceKindLabel(run),
      isCodexSession: isCodexSessionRun(run),
      status: run.status || "ok",
      lifecycleState: (run.lifecycle || {}).state || "unknown",
      lifecycleLabel: (run.lifecycle || {}).label || "Unknown",
      lifecycleDetail: (run.lifecycle || {}).detail || "Lifecycle unavailable",
      lifecycleClass: lifecycleClass(run.lifecycle || {}),
      eventCount: (run.events || []).length,
      turnCount: run.turns || 0,
      actorCount: Array.isArray(run.actors) ? run.actors.length : 0,
      subagentCount,
      commandCount,
      completedCommandCount: commandCount,
      idleGapCount: performance.idleGaps.length,
      fileTouchCount,
      readBreadthCount: null,
      maxConcurrentAgents: performance.maxConcurrentAgents || 0,
      parallelEfficiency: Number.isFinite(performance.parallelEfficiency) ? performance.parallelEfficiency : null,
      mainWaitBlockedMs: performance.mainWaitBlockedMs || 0,
      usage,
      usageState: (run.usageTelemetry || {}).state || (tokens ? "reported" : "unknown"),
      tokens,
      tokensPerCommand: commandCount ? tokens / commandCount : null,
      tokenLabel: tokens ? formatCompactNumber(tokens) : "Pending",
      tokenTitle: tokens ? `${formatNumber(tokens)} tokens` : "Usage not reported",
      durationMs: hasTimeAxis ? run.timelineDurationMs || 0 : 0,
      durationLabel: hasTimeAxis ? formatElapsed(run.timelineDurationMs || 0) : "By event",
      durationTitle: hasTimeAxis ? `${formatNumber(run.timelineDurationMs || 0)} ms` : "No captured timestamps found",
      coordinationMode: inferCoordinationModeFromSignals({ roles: subagentActors(run), subagentCount, toolCount: commandCount, fileCount: 0 }).mode,
      slowPath: slowPathFromPerformance(performance),
    };
    row.flags = isRolloutSummaryMode(run) ? [] : comparisonFlags(row);
    return row;
  }

  function comparisonExportSlowPath(slowPath) {
    if (!slowPath) return null;
    return {
      kind: slowPath.kind,
      label: slowPath.label,
      value: slowPath.value,
      detail: slowPath.detail,
      duration_ms: Number.isFinite(slowPath.sortMs) ? slowPath.sortMs : null,
      target_index: Number.isFinite(slowPath.targetIndex) ? slowPath.targetIndex : null,
    };
  }

  function comparisonFlags(row) {
    const flags = [];
    const slowRunMs = thresholdValue("comparisonSlowRunMs", DEFAULT_THRESHOLDS.comparisonSlowRunMs);
    const tokenHeavyTokens = thresholdValue("comparisonTokenHeavyTokens", DEFAULT_THRESHOLDS.comparisonTokenHeavyTokens);
    const desktopSession = Boolean(row.isCodexSession);
    if (row.lifecycleState === "stale") {
      flags.push({ code: "stale", label: "Stale", severity: "warning", evidence: row.lifecycleDetail });
    }
    if (row.usageState === "missing") {
      flags.push({ code: "usage-missing", label: "No usage", severity: "warning", evidence: "No final usage object was found in the trace." });
    } else if (row.usageState === "pending") {
      flags.push({ code: "usage-pending", label: "Usage pending", severity: "info", evidence: "Usage usually appears after turn.completed; this run still looks active." });
    }
    const credibleSlowPath = row.slowPath && Number.isFinite(row.slowPath.sortMs) && row.durationMs > 0 && row.slowPath.sortMs >= row.durationMs * SLOW_SEGMENT_MIN_FRACTION;
    if (!desktopSession && (row.durationMs || 0) >= slowRunMs && credibleSlowPath) {
      const slowPath = row.slowPath ? ` Largest segment: ${row.slowPath.evidence}.` : "";
      const targetIndex = row.slowPath && Number.isFinite(row.slowPath.targetIndex) ? row.slowPath.targetIndex : NaN;
      flags.push({ code: "slow", label: "Slow", severity: "warning", evidence: `${row.durationLabel} captured, threshold ${formatElapsed(slowRunMs)}.${slowPath}`, targetIndex });
    }
    if (!desktopSession && (row.tokens || 0) >= tokenHeavyTokens) {
      flags.push({ code: "token-heavy", label: "Token heavy", severity: "warning", evidence: `${row.tokenLabel} tokens, threshold ${formatCompactNumber(tokenHeavyTokens)}.` });
    }
    if (smallTaskDelegated(row)) {
      flags.push({ code: "small-task-delegated", label: "Small delegation", severity: "info", evidence: "Delegated run with <=1 completed command and <=1 turn." });
    }
    if (reviewGateMissingCandidate(row)) {
      const reasons = [];
      if ((row.durationMs || 0) >= slowRunMs) reasons.push(`${row.durationLabel} captured`);
      if ((row.tokens || 0) >= tokenHeavyTokens) reasons.push(`${row.tokenLabel} tokens`);
      flags.push({ code: "review-gate-missing-candidate", label: "Review missing", severity: "info", evidence: `Main-only run with no reviewer outcome; ${reasons.join(", ") || "heavy work"}.` });
    }
    if (scoutMissingCandidate(row)) {
      flags.push({ code: "scout-missing-candidate", label: "Scout missing", severity: "info", evidence: `Main-only run touched ${formatCompactNumber(row.fileTouchCount || row.readBreadthCount || 0)} files with no scout sidecar.` });
    }
    return flags;
  }

  function smallTaskDelegated(row) {
    return Boolean(row && row.subagentCount > 0 && (row.completedCommandCount || 0) <= 1 && (row.turnCount || 0) <= 1);
  }

  function reviewGateMissingCandidate(row) {
    if (!row || row.coordinationMode !== "main-only" || row.subagentCount > 0) return false;
    const slowRunMs = thresholdValue("comparisonSlowRunMs", DEFAULT_THRESHOLDS.comparisonSlowRunMs);
    const tokenHeavyTokens = thresholdValue("comparisonTokenHeavyTokens", DEFAULT_THRESHOLDS.comparisonTokenHeavyTokens);
    return (row.durationMs || 0) >= slowRunMs || (row.tokens || 0) >= tokenHeavyTokens;
  }

  function scoutMissingCandidate(row) {
    if (!row || row.coordinationMode !== "main-only" || row.subagentCount > 0) return false;
    return Math.max(Number(row.readBreadthCount || 0), Number(row.fileTouchCount || 0)) >= 4;
  }

  function performanceFlags(run) {
    if (!run || isRolloutSummaryMode(run)) return [];
    return comparisonRowForRun(run, state.activeRunId).flags || [];
  }

  function slowPathFromPerformance(summary) {
    const candidates = []
      .concat(slowPathCandidates(summary.subagents, "subagent"))
      .concat(slowPathCandidates(summary.commands, "command"))
      .concat(slowPathCandidates(summary.idleGaps, "idle_gap"));
    const selected = candidates.filter((item) => item.sortMs > 0).sort((a, b) => b.sortMs - a.sortMs || a.priority - b.priority || a.label.localeCompare(b.label))[0];
    if (!selected) return null;
    return Object.assign({}, selected, { evidence: slowPathEvidence(selected) });
  }

  function slowPathCandidates(rows, kind) {
    return (Array.isArray(rows) ? rows : []).map((row) => ({
      kind,
      label: row.label || kind,
      value: row.value || "",
      detail: row.detail || "",
      sortMs: Number.isFinite(row.sortMs) ? row.sortMs : -1,
      targetIndex: Number.isFinite(row.targetIndex) ? row.targetIndex : NaN,
      priority: { subagent: 0, command: 1, idle_gap: 2 }[kind] || 9,
    }));
  }

  function slowPathEvidence(item) {
    if (item.kind === "idle_gap") return `${item.label} idle gap (${item.detail})`;
    if (item.kind === "command") return `${item.value} command ${item.label}${item.detail ? ` (${item.detail})` : ""}`;
    return `${item.value} subagent ${item.label}${item.detail ? ` (${item.detail})` : ""}`;
  }

  function comparisonExportLeaders(rows) {
    return {
      longest_duration: comparisonLeader(rows, "duration_ms"),
      most_tokens: comparisonLeader(rows, "total_tokens"),
      most_subagents: comparisonLeader(rows, "subagent_count"),
      most_commands: comparisonLeader(rows, "command_count"),
    };
  }

  function comparisonLeader(rows, field) {
    if (!rows.length) return null;
    const selected = rows.slice().sort((a, b) => (b[field] || 0) - (a[field] || 0) || String(a.id).localeCompare(String(b.id)))[0];
    return { id: selected.id, label: selected.label, source: selected.source, value: selected[field] };
  }

  function comparisonInsight(label, runLabel, value, title) {
    return {
      label,
      value: `${compact(runLabel, 28)} · ${value}`,
      title: `${runLabel}: ${title}`,
    };
  }

  function trendReportFromPayload(payload, id, label, source) {
    if (!payload || typeof payload !== "object") return null;
    if (payload.schema_version === TREND_SCHEMA_VERSION) {
      return normalizeTrendReport(payload, id, label, source);
    }
    if (payload.schema_version === COMPARISON_SCHEMA_VERSION) {
      return normalizeTrendReport(trendPayloadFromComparison(payload, id, label, source), id, label, source);
    }
    return null;
  }

  function trendPayloadFromComparison(payload, id, label, source) {
    const totals = payload.totals && typeof payload.totals === "object" ? payload.totals : {};
    const leaders = payload.leaders && typeof payload.leaders === "object" ? payload.leaders : {};
    const spawnOverhead = estimateSpawnOverhead(payload.rows || []);
    const snapshot = {
      id: id || "comparison",
      source: source || id || "comparison",
      comparison_generated_at: payload.generated_at || "",
      generated_at: payload.generated_at || "",
      run_count: payload.run_count || 0,
      duration_ms: totals.duration_ms || 0,
      total_tokens: totals.total_tokens || 0,
      input_tokens: totals.input_tokens || 0,
      output_tokens: totals.output_tokens || 0,
      cached_input_tokens: totals.cached_input_tokens || 0,
      subagent_count: totals.subagent_count || 0,
      command_count: totals.command_count || 0,
      completed_command_count: totals.completed_command_count || 0,
      tokens_per_command: Number.isFinite(Number(totals.tokens_per_command)) ? Number(totals.tokens_per_command) : null,
      estimated_spawn_overhead_tokens: spawnOverhead.tokens,
      spawn_overhead_sample_count: spawnOverhead.sampleCount,
      reported_usage_runs: totals.reported_usage_runs || 0,
      pending_usage_runs: totals.pending_usage_runs || 0,
      missing_usage_runs: totals.missing_usage_runs || 0,
      flagged_runs: totals.flagged_runs || 0,
      flag_counts: sortedCountObject(totals.flag_counts || {}),
      longest_duration_id: trendLeaderId(leaders.longest_duration),
      most_tokens_id: trendLeaderId(leaders.most_tokens),
      most_subagents_id: trendLeaderId(leaders.most_subagents),
      most_commands_id: trendLeaderId(leaders.most_commands),
      delta: { run_count: 0, duration_ms: 0, total_tokens: 0, subagent_count: 0, command_count: 0, completed_command_count: 0, flagged_runs: 0, flag_counts: {} },
    };
    return {
      schema_version: TREND_SCHEMA_VERSION,
      generated_at: payload.generated_at || "",
      snapshot_count: 1,
      snapshots: [snapshot],
      summary: {
        first_snapshot: snapshot.id,
        latest_snapshot: snapshot.id,
        run_count_delta: 0,
        duration_ms_delta: 0,
        total_tokens_delta: 0,
        subagent_count_delta: 0,
        command_count_delta: 0,
        completed_command_count_delta: 0,
        flagged_runs_delta: 0,
        flag_counts_delta: {},
        estimated_spawn_overhead_tokens: spawnOverhead.tokens,
        spawn_overhead_sample_count: spawnOverhead.sampleCount,
      },
      label,
    };
  }

  function normalizeTrendReport(payload, id, label, source) {
    const snapshots = Array.isArray(payload.snapshots) ? payload.snapshots.map(normalizeTrendSnapshot) : [];
    return {
      id: id || "trend-report",
      label: label || friendlyName(id || "trend-report"),
      source: source || id || "trend-report",
      generatedAt: payload.generated_at || "",
      snapshotCount: payload.snapshot_count || snapshots.length,
      snapshots,
      summary: normalizeTrendSummary(payload.summary || {}, snapshots),
    };
  }

  function normalizeTrendSnapshot(snapshot) {
    const value = snapshot && typeof snapshot === "object" ? snapshot : {};
    return {
      id: String(value.id || "snapshot"),
      source: String(value.source || value.id || "snapshot"),
      comparisonGeneratedAt: value.comparison_generated_at || value.generated_at || "",
      generatedAt: value.generated_at || "",
      runCount: numberValue(value.run_count),
      durationMs: numberValue(value.duration_ms),
      totalTokens: numberValue(value.total_tokens),
      inputTokens: numberValue(value.input_tokens),
      outputTokens: numberValue(value.output_tokens),
      cachedInputTokens: numberValue(value.cached_input_tokens),
      subagentCount: numberValue(value.subagent_count),
      commandCount: numberValue(value.command_count),
      completedCommandCount: numberValue(value.completed_command_count),
      tokensPerCommand: nullableNumber(value.tokens_per_command),
      estimatedSpawnOverheadTokens: nullableNumber(value.estimated_spawn_overhead_tokens),
      spawnOverheadSampleCount: numberValue(value.spawn_overhead_sample_count),
      reportedUsageRuns: numberValue(value.reported_usage_runs),
      pendingUsageRuns: numberValue(value.pending_usage_runs),
      missingUsageRuns: numberValue(value.missing_usage_runs),
      flaggedRuns: numberValue(value.flagged_runs),
      flagCounts: sortedCountObject(value.flag_counts || {}),
      longestDurationId: String(value.longest_duration_id || ""),
      mostTokensId: String(value.most_tokens_id || ""),
      mostSubagentsId: String(value.most_subagents_id || ""),
      mostCommandsId: String(value.most_commands_id || ""),
      delta: normalizeTrendDelta(value.delta || {}),
    };
  }

  function normalizeTrendDelta(delta) {
    return {
      runCount: numberValue(delta.run_count),
      durationMs: numberValue(delta.duration_ms),
      totalTokens: numberValue(delta.total_tokens),
      subagentCount: numberValue(delta.subagent_count),
      commandCount: numberValue(delta.command_count),
      completedCommandCount: numberValue(delta.completed_command_count),
      flaggedRuns: numberValue(delta.flagged_runs),
      flagCounts: countDeltaObject(delta.flag_counts || {}),
    };
  }

  function normalizeTrendSummary(summary, snapshots) {
    const latest = snapshots[snapshots.length - 1] || null;
    const first = snapshots[0] || null;
    return {
      firstSnapshot: summary.first_snapshot || (first ? first.id : ""),
      latestSnapshot: summary.latest_snapshot || (latest ? latest.id : ""),
      runCountDelta: numberValue(summary.run_count_delta),
      durationMsDelta: numberValue(summary.duration_ms_delta),
      totalTokensDelta: numberValue(summary.total_tokens_delta),
      subagentCountDelta: numberValue(summary.subagent_count_delta),
      commandCountDelta: numberValue(summary.command_count_delta),
      completedCommandCountDelta: numberValue(summary.completed_command_count_delta),
      flaggedRunsDelta: numberValue(summary.flagged_runs_delta),
      flagCountsDelta: countDeltaObject(summary.flag_counts_delta || {}),
      estimatedSpawnOverheadTokens: nullableNumber(summary.estimated_spawn_overhead_tokens),
      spawnOverheadSampleCount: numberValue(summary.spawn_overhead_sample_count),
    };
  }

  function estimateSpawnOverhead(rows) {
    const points = (Array.isArray(rows) ? rows : [])
      .map((row) => [Number(row && row.subagent_count), Number(row && row.total_tokens)])
      .filter(([subagents, tokens]) => Number.isFinite(subagents) && Number.isFinite(tokens));
    const distinct = new Set(points.map(([subagents]) => subagents));
    if (points.length < 2 || distinct.size < 2) return { tokens: null, sampleCount: points.length };
    const meanX = points.reduce((sum, [subagents]) => sum + subagents, 0) / points.length;
    const meanY = points.reduce((sum, [, tokens]) => sum + tokens, 0) / points.length;
    const varianceX = points.reduce((sum, [subagents]) => sum + (subagents - meanX) ** 2, 0);
    if (varianceX <= 0) return { tokens: null, sampleCount: points.length };
    const slope = points.reduce((sum, [subagents, tokens]) => sum + (subagents - meanX) * (tokens - meanY), 0) / varianceX;
    return slope > 0 ? { tokens: Math.round(slope), sampleCount: points.length } : { tokens: null, sampleCount: points.length };
  }

  function countDeltaObject(counts) {
    return Object.entries(counts || {})
      .filter((entry) => Number.isFinite(Number(entry[1])) && Number(entry[1]) !== 0)
      .sort((a, b) => Math.abs(Number(b[1])) - Math.abs(Number(a[1])) || a[0].localeCompare(b[0]))
      .reduce((result, entry) => {
        result[entry[0]] = Number(entry[1]);
        return result;
      }, {});
  }

  function trendLeaderId(value) {
    return value && typeof value === "object" ? String(value.id || "") : "";
  }

  function numberValue(value) {
    const number = Number(value || 0);
    return Number.isFinite(number) ? number : 0;
  }

  function nullableNumber(value) {
    if (value === null || value === undefined || value === "") return null;
    const number = Number(value);
    return Number.isFinite(number) ? number : null;
  }

  function renderTrendPanel() {
    if (!state.trendReports.length) {
      els.trendPanel.hidden = true;
      els.trendInsights.innerHTML = "";
      els.trendTable.innerHTML = "";
      return;
    }
    const report = state.trendReports[0];
    const snapshots = report.snapshots || [];
    const latest = snapshots[snapshots.length - 1] || null;
    const summary = report.summary || {};
    els.trendPanel.hidden = false;
    els.trendSubtitle.textContent = `${report.label} · ${snapshots.length} ${plural(snapshots.length, "snapshot")}${latest ? ` · latest ${compact(latest.id, 28)}` : ""}`;
    const insights = [
      trendInsight("Latest tokens", latest ? formatCompactNumber(latest.totalTokens) : "0", latest ? `${formatNumber(latest.totalTokens)} total tokens` : "No snapshot"),
      trendInsight("Token delta", signedCompact(summary.totalTokensDelta || 0), `${formatNumber(summary.totalTokensDelta || 0)} tokens since first snapshot`),
      trendInsight("Duration delta", signedElapsed(summary.durationMsDelta || 0), `${formatNumber(summary.durationMsDelta || 0)} ms since first snapshot`),
      trendInsight("Subagent delta", signedCompact(summary.subagentCountDelta || 0), `${formatNumber(summary.subagentCountDelta || 0)} subagents since first snapshot`),
      trendInsight(
        "Spawn cost",
        summary.estimatedSpawnOverheadTokens ? formatCompactNumber(summary.estimatedSpawnOverheadTokens) : "n/a",
        summary.estimatedSpawnOverheadTokens
          ? `${formatNumber(summary.estimatedSpawnOverheadTokens)} estimated marginal tokens per spawned subagent from ${summary.spawnOverheadSampleCount} rows`
          : "Need at least two runs with different subagent counts"
      ),
      trendInsight("Flagged delta", signedCompact(summary.flaggedRunsDelta || 0), `${formatNumber(summary.flaggedRunsDelta || 0)} flagged runs since first snapshot`),
      trendInsight("Top flag", latest ? flagCountSummary(latest.flagCounts) : "None", latest ? flagCountTitle(latest.flagCounts) : "No snapshot"),
    ];
    els.trendInsights.innerHTML = insights
      .map(
        (insight) => `
          <div class="trend-insight">
            <span>${escapeHtml(insight.label)}</span>
            <strong title="${escapeHtml(insight.title)}">${escapeHtml(insight.value)}</strong>
          </div>
        `
      )
      .join("");
    els.trendTable.innerHTML = `
      <div class="trend-header" role="row">
        <span>Snapshot</span>
        <span>Runs</span>
        <span>Tokens</span>
        <span>Δ Tokens</span>
        <span>Duration</span>
        <span>Δ Duration</span>
        <span>Flagged</span>
        <span>Subagents</span>
      </div>
      ${
        snapshots.length
          ? snapshots
              .slice(-8)
              .map(
                (snapshot) => `
                  <div class="trend-row" role="row" title="${escapeHtml(snapshot.source)}">
                    <span class="trend-session">${escapeHtml(compact(snapshot.id, 34))}</span>
                    <span>${escapeHtml(formatCompactNumber(snapshot.runCount))}</span>
                    <span>${escapeHtml(formatCompactNumber(snapshot.totalTokens))}</span>
                    <span class="${trendDeltaClass(snapshot.delta.totalTokens)}">${escapeHtml(signedCompact(snapshot.delta.totalTokens))}</span>
                    <span>${escapeHtml(formatElapsed(snapshot.durationMs))}</span>
                    <span class="${trendDeltaClass(snapshot.delta.durationMs)}">${escapeHtml(signedElapsed(snapshot.delta.durationMs))}</span>
                    <span class="${snapshot.flaggedRuns ? "trend-flagged" : ""}">${escapeHtml(formatCompactNumber(snapshot.flaggedRuns))}</span>
                    <span>${escapeHtml(formatCompactNumber(snapshot.subagentCount))}</span>
                  </div>
                `
              )
              .join("")
          : `<div class="trend-empty">No snapshots.</div>`
      }
    `;
  }

  function trendInsight(label, value, title) {
    return { label, value, title };
  }

  function flagCountSummary(counts) {
    const top = topFlagEntry(counts || {});
    return top ? `${top.label} · ${formatCompactNumber(top.count)}` : "None";
  }

  function flagCountTitle(counts) {
    const entries = Object.entries(counts || {});
    if (!entries.length) return "No performance flags in this snapshot";
    return entries.map((entry) => `${flagCodeLabel(entry[0])}: ${formatNumber(Number(entry[1] || 0))}`).join(", ");
  }

  function signedCompact(value) {
    const number = numberValue(value);
    if (!number) return "0";
    return `${number > 0 ? "+" : "-"}${formatCompactNumber(Math.abs(number))}`;
  }

  function signedElapsed(value) {
    const number = numberValue(value);
    if (!number) return "0";
    return `${number > 0 ? "+" : "-"}${formatElapsed(Math.abs(number))}`;
  }

  function trendDeltaClass(value) {
    const number = numberValue(value);
    return number > 0 ? "trend-delta up" : number < 0 ? "trend-delta down" : "trend-delta";
  }

  function renderRuntime() {
    const run = activeRun();
    if (!run || !run.runtimes || !run.runtimes.length) {
      els.runtimePanel.innerHTML = "";
      els.runtimePanel.hidden = true;
      return;
    }
    els.runtimePanel.hidden = false;
    const runtimeContext = runtimeDisplayContext(run);
    const cards = runtimeContext.runtimes
      .map((runtime) => {
        return `
          <article class="runtime-card">
            <div class="runtime-agent">
              <strong>${escapeHtml(titleCase(runtime.actor))}</strong>
              <span>${escapeHtml(runtime.role)}</span>
            </div>
            <div class="runtime-spec">
              <span title="model">${escapeHtml(runtime.model || "Unknown")}</span>
              <span title="reasoning effort">${escapeHtml(runtime.reasoning || "Unknown")}</span>
            </div>
            <div class="runtime-token-block" title="${escapeHtml(runtimeTokenTitle(runtime, run))}">
              <div class="runtime-token">${escapeHtml(runtimeTokenSummary(runtime, run))}</div>
              <div class="runtime-token-detail">${escapeHtml(runtimeTokenDetail(runtime, run))}</div>
            </div>
          </article>
        `;
      })
      .join("");
    els.runtimePanel.innerHTML = `
      <div class="runtime-heading">
        <h2>${runtimeContext.scope === "turn" ? "Turn Runtime" : "Agent Runtime"}</h2>
        <span>${escapeHtml(runtimeContext.detail)}</span>
      </div>
      <div class="runtime-grid">${cards}</div>
    `;
  }

  function runtimeDisplayContext(run) {
    const selectedTurn = isCodexSessionRun(run) ? selectedTurnForRun(run) : null;
    if (!selectedTurn) {
      return {
        scope: "thread",
        runtimes: Array.isArray(run && run.runtimes) ? run.runtimes : [],
        detail: delegationDetail(run),
      };
    }
    const scopedRun = timelineRunForDisplay(run);
    const activeTypes = selectedTurnRuntimeAgentTypes(scopedRun);
    const runtimeRows = (Array.isArray(run && run.runtimes) ? run.runtimes : [])
      .filter((runtime) => activeTypes.includes(normalizedAgentType(runtime && runtime.actor)));
    const fallbackMain = (Array.isArray(run && run.runtimes) ? run.runtimes : []).find((runtime) => normalizedAgentType(runtime && runtime.actor) === "main");
    const rows = runtimeRows.length ? runtimeRows : fallbackMain ? [fallbackMain] : [];
    const roleText = rows.map((runtime) => agentTypeDisplayName(runtime.actor)).join(", ") || "none";
    return {
      scope: "turn",
      runtimes: rows,
      detail: `${rows.length || 0} active ${plural(rows.length || 0, "role")}: ${roleText}`,
    };
  }

  function selectedTurnRuntimeAgentTypes(run) {
    const types = new Set();
    (Array.isArray(run && run.events) ? run.events : []).forEach((event) => {
      const type = selectedTurnEventAgentType(event);
      if (type && type !== "tool" && type !== "files" && type !== "subagent") types.add(type);
    });
    summarizeDelegation(run, { scope: "turn" }).links.forEach((link) => {
      const type = normalizedAgentType(link.actor);
      if (type && type !== "tool" && type !== "files" && type !== "subagent") types.add(type);
    });
    if (!types.size) types.add("main");
    return Array.from(types).sort((a, b) => timelineAgentSortRank(a) - timelineAgentSortRank(b) || a.localeCompare(b));
  }

  function renderDelegationMap() {
    const run = activeRun();
    if (!run || isRolloutSummaryMode(run)) {
      els.delegationPanel.hidden = true;
      els.delegationPanel.classList.remove("compact-empty-panel");
      els.delegationMap.innerHTML = "";
      return;
    }
    const turnScoped = Boolean(isCodexSessionRun(run) && selectedTurnForRun(run));
    const summary = summarizeDelegation(turnScoped ? timelineRunForDisplay(run) : run, { scope: turnScoped ? "turn" : "thread" });
    els.delegationPanel.hidden = false;
    els.delegationSubtitle.textContent = summary.subtitle;
    if (!summary.links.length) {
      els.delegationPanel.classList.add("compact-empty-panel");
      els.delegationSubtitle.textContent = summary.subtitle;
      els.delegationMap.innerHTML = "";
      return;
    }
    els.delegationPanel.classList.remove("compact-empty-panel");
    const cards = summary.links
      .map((link) => {
        const modelText = [link.model || "Unknown model", link.reasoning || "Unknown effort", link.roleInferred ? "inferred role" : ""].filter(Boolean).join(" · ");
        return `
          <article class="delegation-card">
            <div class="delegation-card-header">
              <strong title="${escapeHtml(link.label)}">${escapeHtml(link.label)}</strong>
              ${link.waitScopeLabel ? `<span class="delegation-chip" title="This route was included in a multi-agent wait call.">${escapeHtml(link.waitScopeLabel)}</span>` : ""}
              <span class="delegation-status ${escapeHtml(link.state)}">${escapeHtml(link.stateLabel)}</span>
            </div>
            <div class="delegation-meta" title="${escapeHtml(modelText)}">${escapeHtml(modelText)}</div>
            <div class="delegation-stats">
              <div class="delegation-stat">
                <strong>${escapeHtml(link.durationLabel)}</strong>
                <span>span</span>
              </div>
              <div class="delegation-stat">
                <strong>${escapeHtml(link.eventLabel)}</strong>
                <span>events</span>
              </div>
              <div class="delegation-stat">
                <strong>${escapeHtml(link.threadLabel)}</strong>
                <span>thread</span>
              </div>
            </div>
          </article>
        `;
      })
      .join("");
    els.delegationMap.innerHTML = `
      <div class="delegation-origin">
        <strong>Main</strong>
        <span>${escapeHtml(summary.originDetail)}</span>
      </div>
      <div class="delegation-grid">${cards}</div>
    `;
  }

  function renderPerformance() {
    const run = activeRun();
    if (!run || isRolloutSummaryMode(run) || isCodexSessionRun(run)) {
      els.performancePanel.hidden = true;
      els.performancePanel.classList.remove("compact-empty-panel");
      els.performanceGrid.innerHTML = "";
      return;
    }
    const summary = summarizePerformance(run);
    els.performancePanel.hidden = false;
    els.performanceSubtitle.textContent = summary.hasTimeAxis
      ? `${formatElapsed(summary.durationMs)} captured · ${summary.timedEvents} timed events`
      : "No captured timestamps; duration analysis is unavailable";
    const parallelism = parallelismRows(summary);
    const hasRows = parallelism.length || summary.subagents.length || summary.commands.length || summary.idleGaps.length;
    if (!hasRows) {
      els.performancePanel.classList.add("compact-empty-panel");
      els.performanceSubtitle.textContent = "No delegation, command duration, or gap signals detected";
      els.performanceGrid.innerHTML = "";
      return;
    }
    els.performancePanel.classList.remove("compact-empty-panel");
    els.performanceGrid.innerHTML = [
      performanceColumnHtml("Parallelism", parallelism, "No delegation parallelism detected."),
      performanceColumnHtml("Subagent Spans", summary.subagents, "No subagent spans detected."),
      performanceColumnHtml("Command Durations", summary.commands, "No completed commands detected."),
      performanceColumnHtml("Idle Gaps", summary.idleGaps, "No gaps above 1s detected."),
    ].join("");
  }

  function summarizePerformance(run) {
    const events = Array.isArray(run.events) ? run.events : [];
    const timedEvents = events.filter((event) => Number.isFinite(event._time_ms));
    const subagents = subagentSpans(events);
    const delegationMetrics = delegationConcurrencyMetrics(subagents, events);
    return {
      hasTimeAxis: run.timelineMode === "time",
      durationMs: run.timelineDurationMs || 0,
      timedEvents: timedEvents.length,
      subagents: subagents.slice(0, 4),
      commands: commandDurations(events).slice(0, 4),
      idleGaps: idleGaps(events).slice(0, 4),
      maxConcurrentAgents: delegationMetrics.maxConcurrentAgents,
      parallelEfficiency: delegationMetrics.parallelEfficiency,
      mainWaitBlockedMs: delegationMetrics.mainWaitBlockedMs,
    };
  }

  function parallelismRows(summary) {
    const rows = [];
    if (summary.maxConcurrentAgents) {
      rows.push({
        label: "Peak agents",
        value: String(summary.maxConcurrentAgents),
        detail: "Maximum overlapping delegated agents",
      });
    }
    if (Number.isFinite(summary.parallelEfficiency)) {
      rows.push({
        label: "Efficiency",
        value: `${summary.parallelEfficiency.toFixed(2)}x`,
        detail: "Agent run time divided by agent wall time",
      });
    }
    if (summary.mainWaitBlockedMs) {
      rows.push({
        label: "Main wait",
        value: formatElapsed(summary.mainWaitBlockedMs),
        detail: "Observed wait tool duration",
      });
    }
    return rows;
  }

  function summarizeDelegation(run, options = {}) {
    const events = Array.isArray(run && run.events) ? run.events : [];
    const runtimes = runtimeMap(run && run.runtimes);
    const scope = options && options.scope === "turn" ? "turn" : "thread";
    const linksByKey = {};
    events.forEach((event) => {
      const item = getItem(event);
      const type = eventType(event);
      const itype = itemType(event);
      if (itype === "collab_tool_call") {
        const actor = event._collab_actor || actorForEvent(event) || "subagent";
        const ids = collabReceiverIds(item);
        const keys = ids.length ? ids.map((threadId) => ({ key: threadId, threadId, provisional: false })) : [{ key: `provisional:${actor}`, threadId: "", provisional: true }];
        keys.forEach(({ key, threadId, provisional }) => {
          const link = delegationLink(linksByKey, key, actor, threadId);
          link.source = "collab";
          link.provisional = Boolean(provisional);
          link.roleInferred = Boolean(link.roleInferred || event._collab_actor_inferred);
          if (item.tool === "wait" && ids.length > 1) link.waitScope = "batch";
          link.events += 1;
          link.tools[item.tool || "coordination"] = (link.tools[item.tool || "coordination"] || 0) + 1;
          trackDelegationTime(link, event);
          if (item.prompt && !link.prompt) link.prompt = String(item.prompt);
        });
        return;
      }
      if (type === "SubagentStart" || type === "SubagentStop") {
        const actor = actorForEvent(event) || "subagent";
        const threadId = firstString(event.thread_id, event.threadId, item.thread_id, item.threadId) || actor;
        const link = delegationLink(linksByKey, threadId, actor, threadId);
        link.source = "legacy";
        link.events += 1;
        link.tools[type === "SubagentStart" ? "spawn_agent" : "close_agent"] += 1;
        trackDelegationTime(link, event);
      }
    });
    const links = mergeProvisionalDelegationLinks(Object.values(linksByKey))
      .map((link) => finalizeDelegationLink(link, runtimes))
      .sort((a, b) => a.sortMs - b.sortMs || a.label.localeCompare(b.label));
    return {
      links,
      subtitle: links.length
        ? `${links.length} delegated ${plural(links.length, "agent")} captured ${scope === "turn" ? "in selected turn" : "from collaboration events"}`
        : `No captured subagent delegation in this ${scope}`,
      originDetail: links.length ? `${links.length} ${plural(links.length, "route")} from main${scope === "turn" ? " in selected turn" : ""}` : "No routes captured",
    };
  }

  function runtimeMap(runtimes) {
    const map = {};
    (Array.isArray(runtimes) ? runtimes : []).forEach((runtime) => {
      if (!runtime || !runtime.actor) return;
      map[String(runtime.actor).toLowerCase()] = runtime;
    });
    return map;
  }

  function delegationLink(linksByKey, key, actor, threadId) {
    const id = String(key || actor || "subagent");
    const link = linksByKey[id] || {
      key: id,
      actor: actor || "subagent",
      threadIds: [],
      source: "",
      events: 0,
      tools: { spawn_agent: 0, wait: 0, close_agent: 0 },
      firstMs: NaN,
      lastMs: NaN,
      prompt: "",
      provisional: false,
      roleInferred: false,
      waitScope: "",
    };
    link.actor = actor || link.actor;
    if (threadId && !link.threadIds.includes(threadId)) link.threadIds.push(threadId);
    linksByKey[id] = link;
    return link;
  }

  function mergeProvisionalDelegationLinks(links) {
    const concrete = [];
    const provisional = [];
    links.forEach((link) => {
      if (link.provisional) {
        provisional.push(link);
      } else {
        concrete.push(link);
      }
    });
    provisional.forEach((link) => {
      const target = concrete
        .filter((candidate) => candidate.actor === link.actor)
        .sort((a, b) => safeSortMs(a.firstMs) - safeSortMs(b.firstMs))[0];
      if (target) {
        mergeDelegationLink(target, link);
      } else {
        concrete.push(link);
      }
    });
    return concrete;
  }

  function mergeDelegationLink(target, source) {
    target.events += source.events || 0;
    Object.keys(source.tools || {}).forEach((tool) => {
      target.tools[tool] = (target.tools[tool] || 0) + (source.tools[tool] || 0);
    });
    if (Number.isFinite(source.firstMs)) {
      target.firstMs = Number.isFinite(target.firstMs) ? Math.min(target.firstMs, source.firstMs) : source.firstMs;
    }
    if (Number.isFinite(source.lastMs)) {
      target.lastMs = Number.isFinite(target.lastMs) ? Math.max(target.lastMs, source.lastMs) : source.lastMs;
    }
    if (!target.prompt && source.prompt) target.prompt = source.prompt;
    target.roleInferred = Boolean(target.roleInferred || source.roleInferred);
    target.waitScope = target.waitScope || source.waitScope || "";
  }

  function safeSortMs(value) {
    return Number.isFinite(value) ? value : Number.MAX_SAFE_INTEGER;
  }

  function trackDelegationTime(link, event) {
    if (!Number.isFinite(event._time_ms)) return;
    link.firstMs = Number.isFinite(link.firstMs) ? Math.min(link.firstMs, event._time_ms) : event._time_ms;
    link.lastMs = Number.isFinite(link.lastMs) ? Math.max(link.lastMs, event._time_ms) : event._time_ms;
  }

  function finalizeDelegationLink(link, runtimes) {
    const runtime = runtimes[String(link.actor || "").toLowerCase()] || {};
    const hasClose = (link.tools.close_agent || 0) > 0;
    const hasWait = (link.tools.wait || 0) > 0;
    const hasSpawn = (link.tools.spawn_agent || 0) > 0;
    const state = hasClose || hasWait ? "completed" : hasSpawn ? "pending" : "partial";
    const durationMs = Number.isFinite(link.firstMs) && Number.isFinite(link.lastMs) ? Math.max(0, link.lastMs - link.firstMs) : NaN;
    const threadLabel = link.threadIds.length ? compact(link.threadIds.join(", "), 18) : "inferred";
    return {
      actor: link.actor,
      label: titleCase(link.actor || "subagent"),
      state,
      stateLabel: state === "completed" ? "Complete" : state === "pending" ? "Pending" : "Partial",
      model: runtime.model || "",
      reasoning: runtime.reasoning || "",
      eventLabel: String(link.events),
      threadLabel,
      roleInferred: Boolean(link.roleInferred),
      waitScope: link.waitScope || "",
      waitScopeLabel: link.waitScope === "batch" ? "Batch wait" : "",
      durationLabel: Number.isFinite(durationMs) && durationMs > 0 ? formatElapsed(durationMs) : "Pending",
      sortMs: Number.isFinite(link.firstMs) ? link.firstMs : Number.MAX_SAFE_INTEGER,
    };
  }

  function subagentSpans(events) {
    const spans = {};
    events.forEach((event) => {
      const item = getItem(event);
      if (itemType(event) !== "collab_tool_call") return;
      const ids = collabReceiverIds(item);
      const actor = event._collab_actor || actorForEvent(event);
      const status = eventStatus(event);
      const states = item.agents_states && typeof item.agents_states === "object" ? item.agents_states : {};
      const waitCompletedIds =
        item.tool === "wait" && status === "completed" ? (Object.keys(states).length ? Object.keys(states) : ids) : [];
      ids.forEach((threadId) => {
        const key = threadId || actor;
        if (!key) return;
        const span = spans[key] || {
          actor,
          threadId,
          events: 0,
          spawnMs: NaN,
          waitMs: NaN,
          closeMs: NaN,
          waitIndex: NaN,
          closeIndex: NaN,
          waitScope: "",
        };
        span.actor = actor || span.actor;
        span.events += 1;
        if (item.tool === "wait" && ids.length > 1) span.waitScope = "batch";
        if (Number.isFinite(event._time_ms)) {
          if (item.tool === "spawn_agent") span.spawnMs = Number.isFinite(span.spawnMs) ? Math.min(span.spawnMs, event._time_ms) : event._time_ms;
          if (item.tool === "wait" && waitCompletedIds.includes(threadId)) {
            span.waitMs = event._time_ms;
            span.waitIndex = event._index;
          }
          if (item.tool === "close_agent") {
            span.closeMs = event._time_ms;
            span.closeIndex = event._index;
          }
        }
        spans[key] = span;
      });
    });
    return Object.values(spans)
      .map((span) => {
        const endMs = Number.isFinite(span.closeMs) ? span.closeMs : span.waitMs;
        const targetIndex = Number.isFinite(span.closeIndex) ? span.closeIndex : span.waitIndex;
        const durationMs = Number.isFinite(span.spawnMs) && Number.isFinite(endMs) ? Math.max(0, endMs - span.spawnMs) : NaN;
        const runEndMs = Number.isFinite(span.waitMs) ? span.waitMs : span.closeMs;
        const runMs = Number.isFinite(span.spawnMs) && Number.isFinite(runEndMs) ? Math.max(0, runEndMs - span.spawnMs) : NaN;
        const closeLagMs = Number.isFinite(span.waitMs) && Number.isFinite(span.closeMs) ? Math.max(0, span.closeMs - span.waitMs) : NaN;
        const agentType = normalizedAgentType(span.actor || "subagent");
        return {
          label: `${agentTypeDisplayName(agentType)} ${shortThreadId(span.threadId)}`.trim(),
          agentType,
          agentName: agentTypeDisplayName(agentType),
          value: Number.isFinite(durationMs) ? formatElapsed(durationMs) : "Pending",
          detail: subagentSpanDetail(span.events, runMs, closeLagMs),
          sortMs: Number.isFinite(durationMs) ? durationMs : -1,
          threadId: span.threadId,
          spawnMs: span.spawnMs,
          endMs,
          runMs,
          closeLagMs,
          waitScope: span.waitScope || "",
          targetIndex,
        };
      })
      .sort((a, b) => b.sortMs - a.sortMs || a.label.localeCompare(b.label));
  }

  function subagentSpanDetail(events, runMs, closeLagMs) {
    const parts = [`${events} ${plural(events, "event")}`];
    if (Number.isFinite(runMs)) parts.push(`run ${formatElapsed(runMs)}`);
    if (Number.isFinite(closeLagMs) && closeLagMs > 0) parts.push(`close lag ${formatElapsed(closeLagMs)}`);
    return parts.join(" · ");
  }

  function timelineSpanBars(run) {
    const traceRun = run || {};
    const events = Array.isArray(traceRun.events) ? traceRun.events : [];
    const serverTurns = serverTurnSummaries(traceRun);
    const turnScoped = Boolean(traceRun._turnScoped && traceRun._selectedTurn);
    const overviewTurns =
      isCodexSessionRun(traceRun) && !turnScoped
        ? serverTurns.length
          ? serverTurns
          : desktopTurnSummaries(traceRun)
        : [];
    const useTurnOverviewBars = overviewTurns.length > 0;
    let timelineStartMs = Number(traceRun.timelineStartMs);
    let durationMs = Number(traceRun.timelineDurationMs);
    const hasTimeAxis = traceRun.timelineMode === "time" && Number.isFinite(timelineStartMs) && Number.isFinite(durationMs) && durationMs > 0;
    let latestMs = hasTimeAxis ? timelineStartMs + durationMs : latestEventMs(events);
    let activeTimeAxis = false;
    let hiddenIdleMs = 0;
    const bars = [];

    function addBar(laneKey, laneLabel, laneDetail, bar) {
      if (!hasTimeAxis || !Number.isFinite(bar.startMs)) return;
      const decoratedBar = decorateTimelineBar(bar, traceRun);
      const rawEndMs = Number.isFinite(bar.endMs) ? bar.endMs : latestMs;
      const endMs = Math.max(bar.startMs, Number.isFinite(rawEndMs) ? rawEndMs : bar.startMs);
      const left = axisPositionForRatio((bar.startMs - timelineStartMs) / durationMs);
      const right = axisPositionForRatio((endMs - timelineStartMs) / durationMs);
      const minimumWidth = bar.noCluster ? 0.35 : 1.4;
      const geometry = Object.assign({}, decoratedBar, {
        startMs: bar.startMs,
        endMs,
        durationMs: Math.max(0, endMs - bar.startMs),
        left,
        width: Math.max(minimumWidth, right - left),
        startLabel: formatElapsed(Math.max(0, bar.startMs - timelineStartMs)),
        elapsedRangeLabel: `${formatElapsed(Math.max(0, bar.startMs - timelineStartMs))}-${formatElapsed(Math.max(0, endMs - timelineStartMs))}`,
        wallTimeLabel: bar.wallTimeLabel || (useTurnOverviewBars ? `${formatTimelineWallTime(bar.startMs)}-${formatTimelineWallTime(endMs)}` : ""),
        durationLabel: formatElapsed(Math.max(0, endMs - bar.startMs)),
        _lane_key: laneKey,
        _lane_label: laneLabel,
        _lane_detail: laneDetail,
        _lane_sort_ms: bar.startMs,
      });
      bars.push(geometry);
    }

    if (turnScoped) {
      desktopTurnActivitySpanBars(events, traceRun._selectedTurn, "model").forEach((bar) => {
        const agentType = normalizedAgentType(bar.agentType || "main");
        addBar(`agent:${agentType}`, selectedTurnAgentLaneLabel(agentType), selectedTurnAgentLaneDetail(agentType, traceRun), bar);
      });
      desktopTurnActivitySpanBars(events, traceRun._selectedTurn, "tool").forEach((bar) => {
        const agentType = normalizedAgentType(bar.agentType || "tool");
        addBar(`agent:${agentType}`, selectedTurnAgentLaneLabel(agentType), selectedTurnAgentLaneDetail(agentType, traceRun), bar);
      });
      desktopTurnActivitySpanBars(events, traceRun._selectedTurn, "subagent").forEach((bar) =>
        addBar(`agent:${bar.agentType || "subagent"}`, selectedTurnAgentLaneLabel(bar.agentType || "subagent"), selectedTurnAgentLaneDetail(bar.agentType || "subagent", traceRun), bar)
      );
      desktopTurnActivitySpanBars(events, traceRun._selectedTurn, "file").forEach((bar) => {
        const agentType = normalizedAgentType(bar.agentType || "files");
        addBar(`agent:${agentType}`, selectedTurnAgentLaneLabel(agentType), selectedTurnAgentLaneDetail(agentType, traceRun), bar);
      });
    } else if (useTurnOverviewBars) {
      const significant = significantDesktopTurns(overviewTurns);
      const packed = packDesktopTurnBarsActiveTime(serverTurnSpanBars(significant.turns));
      timelineStartMs = 0;
      durationMs = packed.durationMs;
      latestMs = durationMs;
      activeTimeAxis = true;
      hiddenIdleMs = packed.hiddenIdleMs;
      packed.bars.forEach((bar) => addBar("main", "Turns", "significant turns", bar));
      bars.forEach((bar) => {
        bar.totalTurnCount = significant.total;
        bar.hiddenLowSignalTurns = significant.hidden;
      });
    } else {
      mainTurnSpanBars(events, latestMs).forEach((bar) => addBar("main", "Main", "codex", bar));
      mainWaitSpanBars(events, latestMs).forEach((bar) => addBar("main", "Main", "codex", bar));
    }
    if (!useTurnOverviewBars && !turnScoped) subagentSpans(events).forEach((span) => {
      const agentType = normalizedAgentType(span.agentType || span.label || "subagent");
      const laneKey = `agent:${agentType}`;
      const laneLabel = agentTypeDisplayName(agentType);
      const laneDetail = selectedTurnAgentLaneDetail(agentType, traceRun);
      if (Number.isFinite(span.spawnMs)) {
        const runEndMs = Number.isFinite(span.runMs) ? span.spawnMs + span.runMs : latestMs;
        addBar(laneKey, laneLabel, laneDetail, {
          kind: "subagent-run",
          label: `${agentTypeDisplayName(agentType)} run`,
          detail: span.detail || "",
          agentType,
          agentName: span.agentName || agentTypeDisplayName(agentType),
          startMs: span.spawnMs,
          endMs: runEndMs,
          open: !Number.isFinite(span.runMs),
          batch: span.waitScope === "batch",
          targetIndex: span.targetIndex,
        });
      }
      if (Number.isFinite(span.closeLagMs) && span.closeLagMs > 0 && Number.isFinite(span.endMs)) {
        addBar(laneKey, laneLabel, laneDetail, {
          kind: "close-lag",
          label: "Close lag",
          detail: `close lag ${formatElapsed(span.closeLagMs)}`,
          agentType,
          agentName: span.agentName || agentTypeDisplayName(agentType),
          startMs: span.endMs - span.closeLagMs,
          endMs: span.endMs,
          targetIndex: span.targetIndex,
        });
      }
    });

    const lanes = assignLanes(bars, "spans")
      .map((lane) =>
        Object.assign({}, lane, {
          bars: lane.bars.sort((a, b) => a.startMs - b.startMs || spanKindRank(a.kind) - spanKindRank(b.kind) || a.label.localeCompare(b.label)),
        })
      );
    return {
      hasTimeAxis,
      durationMs: hasTimeAxis ? durationMs : 0,
      kind: turnScoped ? "turn-detail" : useTurnOverviewBars ? "desktop-turns" : "spans",
      eventCount: useTurnOverviewBars ? eventCountForDisplay(traceRun) : events.length,
      activeTimeAxis,
      hiddenIdleMs,
      totalTurnCount: useTurnOverviewBars ? overviewTurns.length : 0,
      hiddenLowSignalTurns: useTurnOverviewBars ? Math.max(0, overviewTurns.length - bars.length) : 0,
      lanes,
      bars,
    };
  }

  function serverTurnSpanBars(turns) {
    return applyDesktopTurnDensity(
      (Array.isArray(turns) ? turns : []).map((turn) => ({
        kind: "desktop-turn",
        label: turn.title && !/^Turn\s+\d+$/i.test(turn.title) ? compact(turn.title, 72) : `Turn ${turn.number}`,
        displayLabel: turn.title && !/^Turn\s+\d+$/i.test(turn.title) ? compact(turn.title, 42) : `Turn ${turn.number}`,
        number: turn.number,
        detail: turnSpanDetail(turn),
        eventCount: turn.eventCount || 0,
        eventLabel: turn.eventLabel || `${formatCompactNumber(turn.eventCount || 0)} events`,
        tokenLabel: turn.tokenLabel || "",
        toolCount: Number(turn.toolCount || 0),
        fileCount: Number(turn.fileCount || 0),
        subagentCount: Number(turn.subagentCount || 0),
        agentType: turnDominantAgentType(turn),
        startMs: turn.startMs,
        endMs: turn.endMs,
        turnKey: turnKey(turn),
        open: Boolean(turn.open),
        targetIndex: turn.targetIndex,
      }))
    );
  }

  function significantDesktopTurns(turns) {
    const rows = (Array.isArray(turns) ? turns : [])
      .filter((turn) => Number.isFinite(Number(turn && turn.startMs)) && Number.isFinite(Number(turn && turn.endMs)))
      .map((turn, index) => ({ turn, index, score: desktopTurnImportanceScore(turn), type: turnDominantAgentType(turn) }));
    if (rows.length <= DESKTOP_OVERVIEW_SIGNIFICANT_TURN_LIMIT) {
      return { turns: rows.map((row) => row.turn), total: rows.length, hidden: 0 };
    }
    const ranked = rows
      .slice()
      .sort((a, b) => b.score - a.score || Number(b.turn.eventCount || 0) - Number(a.turn.eventCount || 0) || b.index - a.index);
    const selectedRows = ranked.slice(0, DESKTOP_OVERVIEW_SIGNIFICANT_TURN_LIMIT);
    ["subagent", "tool", "files", "main"].forEach((type) => {
      const representative = ranked.find((row) => row.type === type);
      if (!representative || selectedRows.some((row) => row.index === representative.index)) return;
      const replaceAt = selectedRows.reduce(
        (bestIndex, row, index) => (row.score < selectedRows[bestIndex].score ? index : bestIndex),
        0
      );
      selectedRows[replaceAt] = representative;
    });
    const selected = selectedRows
      .sort((a, b) => Number(a.turn.startMs || 0) - Number(b.turn.startMs || 0) || a.index - b.index)
      .map((row) => row.turn);
    return { turns: selected, total: rows.length, hidden: Math.max(0, rows.length - selected.length) };
  }

  function desktopTurnImportanceScore(turn) {
    const tokens = tokenValueFromLabel(turn && turn.tokenLabel);
    const events = Number((turn && turn.eventCount) || 0);
    const tools = Number((turn && turn.toolCount) || 0);
    const files = Number((turn && turn.fileCount) || 0);
    const subagents = Number((turn && turn.subagentCount) || 0);
    const duration = Math.max(0, Number((turn && turn.endMs) || 0) - Number((turn && turn.startMs) || 0));
    return (
      Math.log10(tokens + 10) * 140 +
      Math.log10(events + 10) * 45 +
      tools * 7 +
      files * 18 +
      subagents * 120 +
      Math.min(80, duration / 60000)
    );
  }

  function tokenValueFromLabel(label) {
    const text = String(label || "").trim().toUpperCase();
    const match = text.match(/([\d.,]+)\s*([KMB])?/);
    if (!match) return 0;
    const base = Number(match[1].replace(/,/g, ""));
    if (!Number.isFinite(base)) return 0;
    const suffix = match[2] || "";
    if (suffix === "B") return base * 1000000000;
    if (suffix === "M") return base * 1000000;
    if (suffix === "K") return base * 1000;
    return base;
  }

  function turnDominantAgentType(turn) {
    return "main";
  }

  function turnSpanDetail(turn) {
    const parts = [`Turn ${turn.number}`];
    if (turn.durationLabel) parts.push(turn.durationLabel);
    if (turn.tokenLabel) parts.push(turn.tokenLabel);
    if (turn.eventLabel) parts.push(turn.eventLabel);
    if (turn.toolCount) parts.push(`${formatCompactNumber(turn.toolCount)} tools`);
    if (turn.fileCount) parts.push(`${formatCompactNumber(turn.fileCount)} files`);
    if (turn.subagentCount) parts.push(`${formatCompactNumber(turn.subagentCount)} subagents`);
    return parts.join(" · ");
  }

  function packDesktopTurnBarsActiveTime(bars) {
    const ordered = (Array.isArray(bars) ? bars : [])
      .filter((bar) => Number.isFinite(bar.startMs) && Number.isFinite(bar.endMs))
      .slice()
      .sort((a, b) => a.startMs - b.startMs || a.endMs - b.endMs);
    let cursor = 0;
    let previousOriginalEnd = NaN;
    let hiddenIdleMs = 0;
    const packedBars = ordered.map((bar, index) => {
      const originalStartMs = bar.startMs;
      const originalEndMs = Math.max(originalStartMs, bar.endMs);
      const originalDurationMs = Math.max(1000, originalEndMs - originalStartMs);
      let gapMs = 0;
      if (index > 0 && Number.isFinite(previousOriginalEnd)) {
        const rawGapMs = Math.max(0, originalStartMs - previousOriginalEnd);
        if (rawGapMs > DESKTOP_IDLE_GAP_THRESHOLD_MS) {
          gapMs = DESKTOP_ACTIVE_IDLE_GAP_MS;
          hiddenIdleMs += Math.max(0, rawGapMs - gapMs);
        } else {
          gapMs = Math.min(rawGapMs, DESKTOP_ACTIVE_SMALL_GAP_MS);
          hiddenIdleMs += Math.max(0, rawGapMs - gapMs);
        }
      }
      const startMs = cursor + gapMs;
      const endMs = startMs + originalDurationMs;
      cursor = endMs;
      previousOriginalEnd = originalEndMs;
      return Object.assign({}, bar, {
        originalStartMs,
        originalEndMs,
        startMs,
        endMs,
        wallTimeLabel: `${formatTimelineWallTime(originalStartMs)}-${formatTimelineWallTime(originalEndMs)}`,
        hiddenBeforeMs: index > 0 ? Math.max(0, originalStartMs - (ordered[index - 1].endMs || originalStartMs)) : 0,
      });
    });
    return {
      bars: packedBars,
      durationMs: Math.max(1000, cursor),
      hiddenIdleMs,
    };
  }

  function desktopTurnSpanBars(events, latestMs) {
    const timed = (Array.isArray(events) ? events : [])
      .filter((event) => Number.isFinite(event._time_ms))
      .slice()
      .sort((a, b) => a._time_ms - b._time_ms || a._index - b._index);
    if (!timed.length) return [];
    const bars = [];
    let current = null;
    let turnNumber = 0;
    let previousEndMs = timed[0]._time_ms;
    function openTurn(event, startMs) {
      turnNumber += 1;
      current = {
        number: turnNumber,
        startMs,
        startIndex: event._index,
        events: [],
      };
    }
    function closeTurn(event, endMs, open = false) {
      if (!current) return;
      const eventCount = Math.max(current.events.length, 1);
      bars.push({
        kind: "desktop-turn",
        label: `Turn ${current.number}`,
        displayLabel: `Turn ${current.number}`,
        number: current.number,
        detail: `${formatNumber(eventCount)} events`,
        eventCount,
        eventLabel: `${formatCompactNumber(eventCount)} events`,
        startMs: current.startMs,
        endMs,
        open,
        targetIndex: Number.isFinite(event && event._index) ? event._index : current.startIndex,
      });
      previousEndMs = endMs;
      current = null;
    }
    timed.forEach((event) => {
      const type = eventType(event);
      if (type === "turn.started") {
        if (current) closeTurn(event, event._time_ms, true);
        openTurn(event, event._time_ms);
      }
      if (!current && type === "turn.completed") {
        openTurn(event, Number.isFinite(previousEndMs) ? previousEndMs : event._time_ms);
      }
      if (current) current.events.push(event);
      if (type === "turn.completed" && current) {
        closeTurn(event, event._time_ms, false);
      }
    });
    if (current && Number.isFinite(latestMs)) {
      closeTurn(current.events[current.events.length - 1] || null, latestMs, true);
    }
    return applyDesktopTurnDensity(bars);
  }

  function desktopTurnActivitySpanBars(events, turn, category) {
    const startMs = Number(turn && turn.startMs);
    const endMs = Number(turn && turn.endMs);
    if (!Number.isFinite(startMs) || !Number.isFinite(endMs) || endMs <= startMs) return [];
    if (category === "subagent") {
      const nativeBars = desktopTurnNativeSubagentSpanBars(events, turn);
      if (nativeBars.length) return nativeBars;
    }
    const durationMs = Math.max(1, endMs - startMs);
    const gapMs = desktopTurnDetailGapMs(category, durationMs);
    const matching = (Array.isArray(events) ? events : [])
      .filter((event) => Number.isFinite(event._time_ms) && event._time_ms >= startMs && event._time_ms <= endMs && desktopTurnActivityCategory(event) === category)
      .sort((a, b) => a._time_ms - b._time_ms || a._index - b._index);
    if (!matching.length) return [];
    const groups = [];
    matching.forEach((event) => {
      const current = groups[groups.length - 1];
      const bucket = desktopTurnActivityBucket(event, category);
      const sameBucket = current && current.bucket === bucket.key;
      const groupSpanMs = current ? event._time_ms - current.firstMs : 0;
      const withinGroupLimit = !current || groupSpanMs <= desktopTurnDetailMaxGroupMs(category, durationMs);
      if (current && event._time_ms - current.lastMs <= gapMs && sameBucket && withinGroupLimit) {
        current.events.push(event);
        current.lastMs = event._time_ms;
        return;
      }
      groups.push({ events: [event], firstMs: event._time_ms, lastMs: event._time_ms, bucket: bucket.key, bucketLabel: bucket.label, agentType: bucket.agentType });
    });
    return groups.map((group) => {
      const count = group.events.length;
      const end = Math.min(endMs, Math.max(group.lastMs + 1000, group.firstMs + Math.min(5000, durationMs * 0.05)));
      const fileSummary = category === "file" ? fileActivitySummary(group.events) : null;
      const subagentSummary = category === "subagent" ? subagentActivitySummary(group.events) : null;
      const label = category === "file" ? fileSummary.label : category === "model" ? group.bucketLabel : category === "subagent" ? subagentSummary.label : "Tool calls";
      const secondaryLabel = category === "file" ? fileSummary.secondaryLabel : category === "tool" ? `${formatCompactNumber(count)} calls` : `${formatCompactNumber(count)} events`;
      const ownerAgentType = selectedTurnActivityLaneType(category, group.agentType || (category === "model" ? group.bucket : ""));
      return {
        kind: category === "file" ? "file-activity" : category === "model" ? "model-activity" : category === "subagent" ? "subagent-run" : "tool-activity",
        label,
        displayLabel: label,
        detail: category === "file" ? fileSummary.detail : category === "subagent" ? subagentSummary.detail : `${formatNumber(count)} ${plural(count, "event")}`,
        eventCount: count,
        eventLabel: category === "file" ? fileSummary.eventLabel : secondaryLabel,
        startMs: group.firstMs,
        endMs: end,
        targetIndex: group.events[group.events.length - 1]._index,
        secondaryLabel,
        agentType: category === "subagent" ? subagentSummary.agentType : ownerAgentType,
        detailMode: true,
      };
    });
  }

  function selectedTurnActivityLaneType(category, fallbackType) {
    if (category === "tool") return "tool";
    if (category === "file") return "files";
    return normalizedAgentType(fallbackType || "main");
  }

  function selectedTurnAgentLaneLabel(type) {
    const value = normalizedAgentType(type);
    return value === "main" ? "Main" : agentTypeDisplayName(value);
  }

  function selectedTurnAgentLaneDetail(type, run) {
    const value = normalizedAgentType(type);
    const runtime = runtimeForAgentType(run, value);
    const runtimeText = [runtime && runtime.model, runtime && runtime.reasoning].filter(Boolean).join(" · ");
    if (runtimeText) return runtimeText;
    if (value === "tool" || value === "files") return "";
    return value === "main" ? "model role" : "subagent role";
  }

  function decorateTimelineBar(bar, run) {
    const value = normalizedAgentType(bar && bar.agentType ? bar.agentType : "main");
    const meta = timelineModelMetaForAgentType(run, value);
    return Object.assign({}, bar, {
      agentType: value,
      modelLabel: meta.label,
      modelKey: meta.key,
      modelProvider: meta.provider,
      modelProviderBadge: meta.providerBadge,
      effortClass: meta.effortClass,
      providerClass: meta.providerClass,
    });
  }

  function timelineModelMetaForAgentType(run, type) {
    const value = normalizedAgentType(type);
    const runtime = runtimeForAgentType(run, value) || {};
    const model = firstString(runtime.model, runtime.model_name, runtime.modelName, value === "main" ? "codex" : agentTypeDisplayName(value));
    const effort = firstString(runtime.reasoning, runtime.model_reasoning_effort, runtime.reasoningEffort, runtime.effort);
    const provider = providerForRuntime(runtime, model);
    const providerBadge = provider && provider !== "OpenAI" ? provider : "";
    const label = [model, effort].filter(Boolean).join(" · ") || agentTypeDisplayName(value);
    return {
      agentType: value,
      key: `${value}:${model || ""}:${effort || ""}:${provider || ""}`.toLowerCase(),
      label: providerBadge ? `${label} · ${providerBadge}` : label,
      provider,
      providerBadge,
      effortClass: effortClassForReasoning(effort),
      providerClass: providerBadge ? "provider-external" : "",
    };
  }

  function providerForRuntime(runtime, model) {
    const raw = firstString(
      runtime && runtime.provider,
      runtime && runtime.model_provider,
      runtime && runtime.modelProvider,
      runtime && runtime.provider_name,
      runtime && runtime.source
    );
    const text = `${raw} ${model || ""}`.toLowerCase();
    if (text.includes("deepseek")) return "DeepSeek";
    if (text.includes("openai") || /^gpt-|^o\d|codex/.test(String(model || "").toLowerCase())) return "OpenAI";
    return raw ? titleCase(raw) : "";
  }

  function effortClassForReasoning(value) {
    const text = String(value || "").toLowerCase().replace(/[\s_]+/g, "-");
    if (!text) return "effort-unknown";
    if (text.includes("xhigh") || text.includes("extra-high") || text.includes("very-high")) return "effort-xhigh";
    if (text.includes("high")) return "effort-high";
    if (text.includes("medium")) return "effort-medium";
    if (text.includes("low") || text.includes("minimal")) return "effort-low";
    return "effort-unknown";
  }

  function runtimeForAgentType(run, type) {
    const target = normalizedAgentType(type);
    const rows = Array.isArray(run && run.runtimes) ? run.runtimes : [];
    return rows.find((row) => normalizedAgentType(row && row.actor) === target || normalizedAgentType(row && row.role) === target) || null;
  }

  function desktopTurnActivityBucket(event, category) {
    if (category === "file") {
      const owner = activityOwnerAgentType(event);
      return { key: `${owner}:file`, label: "File changes", agentType: owner };
    }
    if (category === "subagent") {
      const type = subagentEventType(event);
      return { key: type, label: agentTypeDisplayName(type), agentType: type };
    }
    if (category === "tool") {
      const owner = activityOwnerAgentType(event);
      return { key: `${owner}:tool`, label: "Tool calls", agentType: owner };
    }
    if (category === "model") {
      const type = modelActivityAgentType(event);
      return { key: type, label: type === "main" ? "Main model" : `${agentTypeDisplayName(type)} model`, agentType: type };
    }
    const type = eventType(event);
    const itype = itemType(event);
    if (type === "turn.started") return { key: "turn-start", label: "Turn start" };
    if (type === "turn.completed") return { key: "turn-complete", label: "Turn complete" };
    if (itype === "token_count") return { key: "token", label: "Token use" };
    if (itype === "plan_update") return { key: "plan", label: "Plan" };
    if (itype === "agent_message") return { key: "message", label: "Message" };
    if (itype) return { key: itype, label: titleCase(itype) };
    return { key: type || "model", label: "Model activity" };
  }

  function modelActivityAgentType(event) {
    const type = normalizedAgentType(
      firstString(
        event && event.agentType,
        event && event.agent_type,
        event && event.agentName,
        event && event.agent_name,
        event && event.subagent_type,
        event && event._collab_actor,
        event && event._actor,
        actorForEvent(event || {}),
        "main"
      )
    );
    return type === "tool" || type === "files" || type === "subagent" ? "main" : type;
  }

  function activityOwnerAgentType(event) {
    const direct = normalizedAgentType(
      firstString(
        event && event.agentType,
        event && event.agent_type,
        event && event.agentName,
        event && event.agent_name,
        event && event.subagent_type,
        event && event._collab_actor,
        ""
      )
    );
    if (direct !== "subagent" && direct !== "tool" && direct !== "files") return direct;
    const actor = normalizedAgentType(firstString(event && event._actor, actorForEvent(event || {}), "main"));
    if (actor === "tool" || actor === "files" || actor === "subagent") return "main";
    return actor || "main";
  }

  function subagentEventType(event) {
    return normalizedAgentType(
      firstString(event && event.subagent_type, event && event._collab_actor, event && event.agentType, event && event.agent_type, event && event._actor, "subagent")
    );
  }

  function subagentActivityKey(event, fallback) {
    const item = getItem(event || {});
    const receiverIds = Array.isArray(item && item.receiver_thread_ids) ? item.receiver_thread_ids : [];
    const threadId = firstString(
      event && event.thread_id,
      event && event.child_thread_id,
      event && event.agent_thread_id,
      event && event.target_thread_id,
      event && event.receiver_thread_id,
      item && item.thread_id,
      item && item.child_thread_id,
      item && item.receiver_thread_id,
      receiverIds[0]
    );
    if (threadId) return threadId;
    const agentType = subagentEventType(event || {});
    const nickname = firstString(event && event.agent_nickname, event && event.agentNickname, item && item.agent_nickname);
    return firstString(nickname ? `${agentType}:${nickname}` : "", fallback);
  }

  function subagentActivitySummary(events) {
    const rows = Array.isArray(events) ? events : [];
    const agentType = subagentEventType(rows[0] || {});
    const nickname = firstString(rows[0] && rows[0].agent_nickname, rows[0] && rows[0].agentNickname);
    const label = nickname ? `${agentTypeDisplayName(agentType)} · ${nickname}` : `${agentTypeDisplayName(agentType)} run`;
    const count = rows.length;
    return {
      agentType,
      label,
      detail: `${formatNumber(count)} ${plural(count, "event")}`,
    };
  }

  function desktopTurnNativeSubagentSpanBars(events, turn) {
    const startMs = Number(turn && turn.startMs);
    const endMs = Number(turn && turn.endMs);
    if (!Number.isFinite(startMs) || !Number.isFinite(endMs) || endMs <= startMs) return [];
    const rows = (Array.isArray(events) ? events : [])
      .filter((event) => Number.isFinite(event._time_ms) && event._time_ms >= startMs && event._time_ms <= endMs)
      .filter((event) => event.type === "SubagentStart" || event.type === "SubagentStop")
      .sort((a, b) => a._time_ms - b._time_ms || a._index - b._index);
    if (!rows.length) return [];
    const active = new Map();
    const barsByKey = new Map();
    const bars = [];
    const upsertBar = (key, bar) => {
      const existing = barsByKey.get(key);
      if (!existing) {
        barsByKey.set(key, bar);
        bars.push(bar);
        return;
      }
      existing.startMs = Math.min(existing.startMs, bar.startMs);
      existing.endMs = Math.max(existing.endMs, bar.endMs);
      existing.eventCount = Math.max(existing.eventCount || 0, 0) + Math.max(bar.eventCount || 0, 0);
      existing.targetIndex = Math.max(existing.targetIndex || 0, bar.targetIndex || 0);
      existing.open = Boolean(existing.open || bar.open);
      if (!existing.detail || bar.detail.includes("running") || bar.detail.includes("tok")) existing.detail = bar.detail;
      if (!existing.eventLabel || bar.eventLabel.includes("tok") || bar.eventLabel === "running") existing.eventLabel = bar.eventLabel;
      existing.secondaryLabel = existing.eventLabel || formatElapsed(Math.max(0, existing.endMs - existing.startMs));
    };
    rows.forEach((event) => {
      const key = subagentActivityKey(event, `subagent-${bars.length}`);
      if (event.type === "SubagentStart") {
        active.set(key, event);
        return;
      }
      const startEvent = active.get(key);
      active.delete(key);
      const agentType = subagentEventType(event);
      const nickname = firstString(event.agent_nickname, startEvent && startEvent.agent_nickname);
      const label = nickname ? `${agentTypeDisplayName(agentType)} · ${nickname}` : `${agentTypeDisplayName(agentType)} run`;
      const start = Number(startEvent && startEvent._time_ms);
      const fallbackDuration = Math.min(30000, Math.max(5000, (endMs - startMs) * 0.04));
      const barStartMs = Number.isFinite(start) ? start : Math.max(startMs, event._time_ms - fallbackDuration);
      const usage = event.usage && typeof event.usage === "object" ? event.usage : {};
      const tokenTotal = Number(usage.input_tokens || 0) + Number(usage.output_tokens || 0);
      const tokenText = tokenTotal > 0 ? `${formatCompactNumber(tokenTotal)} tok` : "";
      upsertBar(key, {
        kind: "subagent-run",
        label,
        displayLabel: label,
        detail: [agentTypeDisplayName(agentType), nickname, tokenText].filter(Boolean).join(" · "),
        eventCount: startEvent ? 2 : 1,
        eventLabel: tokenText || `${agentTypeDisplayName(agentType)} run`,
        startMs: barStartMs,
        endMs: Math.max(barStartMs + 1000, Math.min(endMs, event._time_ms)),
        targetIndex: event._index,
        secondaryLabel: tokenText || formatElapsed(Math.max(0, event._time_ms - barStartMs)),
        agentType,
      });
    });
    active.forEach((event) => {
      const key = subagentActivityKey(event, `subagent-${bars.length}`);
      const agentType = subagentEventType(event);
      const nickname = firstString(event.agent_nickname, event.agentNickname);
      const label = nickname ? `${agentTypeDisplayName(agentType)} · ${nickname}` : `${agentTypeDisplayName(agentType)} run`;
      upsertBar(key, {
        kind: "subagent-run",
        label,
        displayLabel: label,
        detail: [agentTypeDisplayName(agentType), nickname, "running"].filter(Boolean).join(" · "),
        eventCount: 1,
        eventLabel: "running",
        startMs: event._time_ms,
        endMs,
        targetIndex: event._index,
        secondaryLabel: "running",
        agentType,
      });
    });
    return bars.sort((a, b) => a.startMs - b.startMs || a.endMs - b.endMs);
  }

  function fileActivitySummary(events) {
    const rows = Array.isArray(events) ? events : [];
    const paths = rows.map(fileEventPath).filter(Boolean);
    const uniquePaths = Array.from(new Set(paths));
    const directories = Array.from(new Set(uniquePaths.map(directoryName).filter(Boolean)));
    const fileCount = uniquePaths.length || rows.length;
    const primaryDir = directories[0] || "files";
    const label = `${formatCompactNumber(fileCount)} ${plural(fileCount, "file")}`;
    const moreDirs = Math.max(0, directories.length - 1);
    const detail = [
      `${formatNumber(fileCount)} ${plural(fileCount, "file")}`,
      primaryDir,
      moreDirs ? `+${moreDirs} more ${moreDirs === 1 ? "directory" : "directories"}` : "",
      `${formatNumber(rows.length)} ${plural(rows.length, "event")}`,
    ].filter(Boolean).join(" · ");
    return {
      label,
      detail,
      eventLabel: `${formatCompactNumber(fileCount)} ${plural(fileCount, "file")}`,
      secondaryLabel: directories.length > 1 ? `${directories.length} dirs` : `${formatCompactNumber(fileCount)} ${plural(fileCount, "file")}`,
    };
  }

  function fileEventDirectory(event) {
    return directoryName(fileEventPath(event));
  }

  function fileEventPath(event) {
    const item = getItem(event);
    return firstString(
      item.path,
      item.file,
      item.filename,
      item.name,
      event && event.path,
      event && event.file,
      event && event.filename
    );
  }

  function directoryName(path) {
    const normalized = String(path || "").replace(/\\/g, "/").replace(/^<repo>\//, "");
    if (!normalized || !normalized.includes("/")) return normalized || "files";
    return normalized.split("/").slice(0, -1).join("/") + "/";
  }

  function desktopTurnActivityCategory(event) {
    if (event && (event.type === "SubagentStart" || event.type === "SubagentStop")) return "subagent";
    const actor = String((event && event._actor) || "").toLowerCase();
    const type = itemType(event);
    if (actor === "files" || type === "file_change") return "file";
    if (TOOL_ACTORS.has(actor) || ["tool_call", "mcp_tool_call", "command_execution"].includes(type)) return "tool";
    const collabActor = firstString(event && event._collab_actor);
    if (collabActor && isSubagentType(collabActor)) return "subagent";
    return "model";
  }

  function desktopTurnSummaries(run) {
    if (!run || !isCodexSessionRun(run)) return [];
    const events = Array.isArray(run.events) ? run.events : [];
    if (run._desktopTurnSummaryEvents === events && Array.isArray(run._desktopTurnSummaryCache)) {
      return run._desktopTurnSummaryCache;
    }
    const timed = events.filter((event) => Number.isFinite(event._time_ms));
    if (!timed.length) return [];
    const latestMs = timed.reduce((max, event) => Math.max(max, event._time_ms), timed[0]._time_ms);
    const tokenSnapshots = desktopTokenSnapshots(events);
    const summaries = desktopTurnSpanBars(events, latestMs).map((bar, index) => {
      const turnEvents = events.filter((event) => Number.isFinite(event._time_ms) && event._time_ms >= bar.startMs && event._time_ms <= bar.endMs);
      const usage = desktopTurnUsageDelta(tokenSnapshots, bar.startMs, bar.endMs);
      const toolCount = countWhere(turnEvents, (event) => TOOL_ACTORS.has(event._actor) || ["tool_call", "mcp_tool_call", "command_execution"].includes(itemType(event)));
      const fileCount = countWhere(turnEvents, (event) => itemType(event) === "file_change" || event._actor === "files");
      const subagentCount = new Set(
        turnEvents
          .map((event) => event._actor)
          .filter((actor) => actor && actor !== "main" && !TOOL_ACTORS.has(actor))
      ).size;
      const subagentRoles = normalizeCoordinationRoles(turnEvents.map((event) => selectedTurnEventAgentType(event)));
      const modeInfo = inferCoordinationModeFromSignals({
        toolCount,
        fileCount,
        subagentCount,
        roles: subagentRoles,
      });
      return {
        number: Number.isFinite(bar.number) ? bar.number : index + 1,
        title: desktopTurnTitle(turnEvents, index + 1),
        startMs: bar.startMs,
        endMs: bar.endMs,
        targetIndex: bar.targetIndex,
        durationLabel: bar.durationLabel || formatElapsed(Math.max(0, (bar.endMs || bar.startMs) - bar.startMs)),
        wallTimeLabel: bar.wallTimeLabel || `${formatTimelineWallTime(bar.startMs)}-${formatTimelineWallTime(bar.endMs)}`,
        eventCount: Number(bar.eventCount || turnEvents.length || 0),
        eventLabel: `${formatCompactNumber(bar.eventCount || turnEvents.length || 0)} events`,
        toolCount,
        fileCount,
        subagentCount,
        subagentRoles,
        coordinationMode: modeInfo.mode,
        tokenLabel: totalTokens(usage) ? `${formatCompactNumber(totalTokens(usage))} tok` : "",
      };
    });
    run._desktopTurnSummaryEvents = events;
    run._desktopTurnSummaryCache = summaries;
    return summaries;
  }

  function desktopTokenSnapshots(events) {
    return (Array.isArray(events) ? events : [])
      .filter((event) => Number.isFinite(event._time_ms) && event.token_total_usage && totalTokens(event.token_total_usage) > 0)
      .map((event) => ({ ms: event._time_ms, usage: normalizeUsageObject(event.token_total_usage) }))
      .sort((a, b) => a.ms - b.ms);
  }

  function desktopTurnUsageDelta(snapshots, startMs, endMs) {
    const end = latestSnapshotAtOrBefore(snapshots, endMs);
    if (!end) return {};
    const before = latestSnapshotBefore(snapshots, startMs);
    return usageDifference(end.usage, before ? before.usage : {});
  }

  function latestSnapshotAtOrBefore(snapshots, ms) {
    let found = null;
    (snapshots || []).forEach((snapshot) => {
      if (snapshot.ms <= ms) found = snapshot;
    });
    return found;
  }

  function latestSnapshotBefore(snapshots, ms) {
    let found = null;
    (snapshots || []).forEach((snapshot) => {
      if (snapshot.ms < ms) found = snapshot;
    });
    return found;
  }

  function usageDifference(endUsage, startUsage) {
    const diff = {};
    ["input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens"].forEach((key) => {
      const value = Math.max(0, Number((endUsage || {})[key] || 0) - Number((startUsage || {})[key] || 0));
      if (value > 0) diff[key] = value;
    });
    return diff;
  }

  function desktopTurnTitle(turnEvents, fallbackNumber) {
    const userTitle = firstNaturalTurnTitle(turnEvents, (event) => firstString(event.rollout_payload_type) === "user_message");
    if (userTitle) return userTitle;
    const planTitle = firstNaturalTurnTitle(turnEvents, (event) => ["plan_update", "agent_message"].includes(itemType(event)));
    if (planTitle) return planTitle;
    return `Turn ${fallbackNumber}`;
  }

  function firstNaturalTurnTitle(turnEvents, predicate) {
    for (const event of turnEvents || []) {
      if (predicate && !predicate(event)) continue;
      if (itemType(event) === "token_count") continue;
      const candidate = naturalTurnTitleText(firstString(getItem(event).text, getItem(event).message, getItem(event).name));
      if (candidate) return candidate;
    }
    return "";
  }

  function naturalTurnTitleText(value) {
    const text = String(value || "").replace(/\r/g, "");
    if (!text.trim()) return "";
    let inFence = false;
    const lines = text.split("\n");
    for (const rawLine of lines) {
      let line = rawLine.trim();
      if (!line) continue;
      if (line.startsWith("```")) {
        inFence = !inFence;
        continue;
      }
      if (inFence) continue;
      line = line.replace(/^#{1,6}\s+/, "").trim();
      if (isNoisyTurnTitleLine(line)) continue;
      const sentence = firstNaturalSentence(line);
      if (sentence) return compact(sentence, 92);
    }
    return "";
  }

  function isNoisyTurnTitleLine(line) {
    const value = String(line || "").trim();
    const lower = value.toLowerCase();
    if (!value) return true;
    if (value.length < 2) return true;
    if (lower.startsWith("<environment_context") || lower.startsWith("</environment_context")) return true;
    if (lower.startsWith("<current_date>") || lower.startsWith("<timezone>")) return true;
    if (lower.startsWith("# files mentioned") || lower.startsWith("files mentioned by the user")) return true;
    if (lower.startsWith("my request for codex")) return true;
    if (lower.startsWith("the attached pasted text")) return true;
    if (/^##?\s*codex-clipboard[-_]/i.test(value)) return true;
    if (/^codex-clipboard[-_].*\.(png|jpg|jpeg|webp|gif):/i.test(value)) return true;
    if (/^<image\b/i.test(value)) return true;
    if (/^[a-z]:[\\/][^\s]+/i.test(value)) return true;
    if (/^\\\\[^\\]+\\/.test(value)) return true;
    if (/^[-*]\s*$/.test(value)) return true;
    if (/^\{.*\}$/.test(value) || /^\[.*\]$/.test(value)) return true;
    return false;
  }

  function firstNaturalSentence(line) {
    const trimmed = String(line || "").trim();
    if (!trimmed) return "";
    const match = trimmed.match(/^(.{8,80}?[。.!?！？])(\s|$)/);
    return match ? match[1].trim() : trimmed;
  }

  function applyDesktopTurnDensity(bars) {
    const counts = (bars || []).map((bar) => Math.max(1, Number(bar.eventCount || 1)));
    const maxLog = Math.max.apply(null, counts.map((count) => Math.log10(count + 1)));
    return (bars || []).map((bar) => {
      const count = Math.max(1, Number(bar.eventCount || 1));
      const level = maxLog > 0 ? Math.ceil((Math.log10(count + 1) / maxLog) * 5) : 1;
      const secondaryParts = [formatElapsed(Math.max(0, (bar.endMs || bar.startMs) - bar.startMs))];
      if (bar.tokenLabel) secondaryParts.push(bar.tokenLabel);
      else secondaryParts.push(`${formatCompactNumber(count)} events`);
      return Object.assign({}, bar, {
        densityLevel: Math.max(1, Math.min(5, level)),
        secondaryLabel: secondaryParts.join(" · "),
      });
    });
  }

  function mainTurnSpanBars(events, latestMs) {
    const bars = [];
    let started = null;
    const timed = (Array.isArray(events) ? events : [])
      .filter((event) => Number.isFinite(event._time_ms))
      .slice()
      .sort((a, b) => a._time_ms - b._time_ms || a._index - b._index);
    const observedStartMs = timed.length ? timed[0]._time_ms : NaN;
    timed.forEach((event) => {
      const type = eventType(event);
      if (type === "turn.started") {
        started = event;
        return;
      }
      if (type !== "turn.completed") return;
      if (started) {
        bars.push({
          kind: "main-turn",
          label: "Turn",
          detail: "main turn",
          startMs: started._time_ms,
          endMs: event._time_ms,
          targetIndex: event._index,
        });
        started = null;
        return;
      }
      bars.push({
        kind: "main-turn",
        label: "Turn",
        detail: "observed turn",
        startMs: Number.isFinite(observedStartMs) ? observedStartMs : event._time_ms,
        endMs: event._time_ms,
        targetIndex: event._index,
      });
    });
    if (started && Number.isFinite(latestMs)) {
      bars.push({
        kind: "main-turn",
        label: "Turn",
        detail: "main turn still open",
        startMs: started._time_ms,
        endMs: latestMs,
        open: true,
        targetIndex: started._index,
      });
    }
    return bars;
  }

  function mainWaitSpanBars(events, latestMs) {
    const starts = {};
    const bars = [];
    (Array.isArray(events) ? events : []).forEach((event) => {
      const item = getItem(event);
      if (itemType(event) !== "collab_tool_call" || item.tool !== "wait" || !Number.isFinite(event._time_ms)) return;
      const ids = collabReceiverIds(item);
      const explicitKey = firstString(item.id, item.call_id, item.callId);
      const key = explicitKey || `implicit:${event._line_number || event._index || Object.keys(starts).length}`;
      const status = eventStatus(event);
      if (status === "started" || status === "in_progress") {
        starts[key] = {
          event,
          receiverCount: ids.length,
          batch: ids.length > 1,
        };
        return;
      }
      if (status !== "completed") return;
      const startKey = starts[key] ? key : !explicitKey ? Object.keys(starts)[0] : "";
      if (!startKey || !starts[startKey]) return;
      const started = starts[startKey];
      bars.push({
        kind: "main-wait",
        label: started.batch ? "Batch wait" : "Wait",
        detail: `${Math.max(started.receiverCount || ids.length || 1, 1)} ${plural(Math.max(started.receiverCount || ids.length || 1, 1), "target")}`,
        startMs: started.event._time_ms,
        endMs: event._time_ms,
        batch: Boolean(started.batch || ids.length > 1),
        targetIndex: event._index,
      });
      delete starts[startKey];
    });
    Object.values(starts).forEach(({ event, receiverCount, batch }) => {
      if (!Number.isFinite(latestMs)) return;
      bars.push({
        kind: "main-wait",
        label: batch ? "Batch wait" : "Wait",
        detail: `${Math.max(receiverCount || 1, 1)} ${plural(Math.max(receiverCount || 1, 1), "target")} · still waiting`,
        startMs: event._time_ms,
        endMs: latestMs,
        batch: Boolean(batch),
        open: true,
        targetIndex: event._index,
      });
    });
    return bars;
  }

  function latestEventMs(events) {
    return (Array.isArray(events) ? events : []).reduce((latest, event) => {
      if (!Number.isFinite(event._time_ms)) return latest;
      return Number.isFinite(latest) ? Math.max(latest, event._time_ms) : event._time_ms;
    }, NaN);
  }

  function spanKindRank(kind) {
    if (kind === "main-turn") return 0;
    if (kind === "desktop-turn" || kind === "desktop-turn-band") return 0;
    if (kind === "subagent-run") return 1;
    if (kind === "main-wait") return 2;
    if (kind === "close-lag") return 3;
    return 4;
  }

  function delegationConcurrencyMetrics(subagents, events) {
    const intervals = [];
    let totalRunMs = 0;
    (subagents || []).forEach((span) => {
      if (!Number.isFinite(span.spawnMs) || !Number.isFinite(span.runMs) || span.runMs <= 0) return;
      intervals.push([span.spawnMs, span.spawnMs + span.runMs]);
      totalRunMs += span.runMs;
    });
    if (!intervals.length) {
      return { maxConcurrentAgents: 0, parallelEfficiency: null, mainWaitBlockedMs: mainWaitBlockedMs(events) };
    }
    let active = 0;
    let maxConcurrentAgents = 0;
    intervals
      .flatMap(([start, end]) => [
        [start, 1],
        [end, -1],
      ])
      .sort((a, b) => a[0] - b[0] || a[1] - b[1])
      .forEach(([, delta]) => {
        active += delta;
        maxConcurrentAgents = Math.max(maxConcurrentAgents, active);
      });
    const starts = intervals.map(([start]) => start);
    const ends = intervals.map(([, end]) => end);
    const agentWallMs = Math.max.apply(null, ends) - Math.min.apply(null, starts);
    return {
      maxConcurrentAgents,
      parallelEfficiency: agentWallMs > 0 ? totalRunMs / agentWallMs : null,
      mainWaitBlockedMs: mainWaitBlockedMs(events),
    };
  }

  function mainWaitBlockedMs(events) {
    const starts = {};
    let total = 0;
    (events || []).forEach((event) => {
      const item = getItem(event);
      if (itemType(event) !== "collab_tool_call" || item.tool !== "wait" || !Number.isFinite(event._time_ms)) return;
      const key = String(item.id || event._line_number || event._index || Object.keys(starts).length);
      const status = eventStatus(event);
      if (status === "started" || status === "in_progress") {
        starts[key] = event._time_ms;
      } else if (status === "completed" && Number.isFinite(starts[key])) {
        total += Math.max(0, event._time_ms - starts[key]);
        delete starts[key];
      }
    });
    return total;
  }

  function commandDurations(events) {
    const starts = {};
    const rows = [];
    const latestMs = (Array.isArray(events) ? events : []).reduce((latest, event) => (Number.isFinite(event._time_ms) ? Math.max(latest, event._time_ms) : latest), -Infinity);
    events.forEach((event) => {
      const item = getItem(event);
      if (itemType(event) !== "command_execution") return;
      const id = commandKey(item, event);
      if (eventType(event).endsWith(".started")) {
        starts[id] = event;
        return;
      }
      if (!eventType(event).endsWith(".completed")) return;
      const started = starts[id];
      const durationMs = started && Number.isFinite(started._time_ms) && Number.isFinite(event._time_ms) ? event._time_ms - started._time_ms : NaN;
      delete starts[id];
      rows.push({
        label: commandLabel(item.command || (started && getItem(started).command) || "command"),
        value: Number.isFinite(durationMs) ? formatElapsed(durationMs) : "Done",
        detail: item.exit_code === 0 ? "exit 0" : item.exit_code == null ? displayStatus(item.status || event._status) : `exit ${item.exit_code}`,
        sortMs: Number.isFinite(durationMs) ? durationMs : -1,
        targetIndex: event._index,
      });
    });
    Object.entries(starts).forEach(([id, started]) => {
      const item = getItem(started);
      const durationMs = Number.isFinite(started._time_ms) && Number.isFinite(latestMs) ? latestMs - started._time_ms : NaN;
      rows.push({
        label: commandLabel(item.command || id || "command"),
        value: Number.isFinite(durationMs) ? formatElapsed(durationMs) : "Running",
        detail: "in progress",
        sortMs: Number.isFinite(durationMs) ? durationMs : -1,
        targetIndex: started._index,
        pending: true,
      });
    });
    return rows.sort((a, b) => b.sortMs - a.sortMs || a.label.localeCompare(b.label));
  }

  function commandKey(item, event) {
    if (item.id) return item.id;
    const command = firstString(item.command, item.cmd, item.argv && item.argv.join(" "));
    if (command) return command;
    return `cmd-${event._index}`;
  }

  function idleGaps(events, thresholdMs = thresholdValue("idleGapMs", DEFAULT_THRESHOLDS.idleGapMs)) {
    const timed = events
      .filter((event) => Number.isFinite(event._time_ms))
      .slice()
      .sort((a, b) => a._time_ms - b._time_ms);
    const gaps = [];
    for (let index = 1; index < timed.length; index += 1) {
      const previous = timed[index - 1];
      const current = timed[index];
      const gapMs = current._time_ms - previous._time_ms;
      if (gapMs < thresholdMs) continue;
      gaps.push({
        label: formatElapsed(gapMs),
        value: "gap",
        detail: `${timelineEventName(previous)} → ${timelineEventName(current)}`,
        sortMs: gapMs,
        targetIndex: current._index,
      });
    }
    return gaps.sort((a, b) => b.sortMs - a.sortMs);
  }

  function commandLabel(command) {
    const text = compact(command, 54);
    if (/python(\.exe)?\s+-m\s+unittest/i.test(text)) return "python -m unittest";
    if (/node(\.exe)?\s+--check/i.test(text)) return "node --check";
    return text || "command";
  }

  function renderTimeline() {
    const sourceRun = activeRun();
    if (sourceRun && isCodexSessionRun(sourceRun) && !selectedTurnForRun(sourceRun) && !turnSummariesForDisplay(sourceRun).length) {
      els.timelinePanel.hidden = true;
      els.timelineGrid.innerHTML = "";
      return;
    }
    const run = timelineRunForDisplay(sourceRun);
    if (!run) return;
    syncTimelineModeControls();
    if (isRolloutSummaryMode(run)) {
      els.timelinePanel.hidden = true;
      els.timelineGrid.innerHTML = "";
      return;
    }
    els.timelinePanel.hidden = false;
    state.timelineView = "execution";
    renderSpanTimeline(run);
  }

  function renderTimelineDetailEmptyState(run, indexedEvents) {
    els.timelineGrid.innerHTML = timelineDetailEmptyHtml(run, indexedEvents);
    const button = els.timelineGrid.querySelector("[data-action='load-timeline-detail']");
    if (button) button.addEventListener("click", () => loadRunDetails(run.id));
  }

  function timelineDetailEmptyHtml(run, indexedEvents) {
    return renderHelpers.timelineDetailEmptyHtml(run, indexedEvents);
  }

  function rebaseTimelineEventsForWindow(events, startMs, endMs) {
    const rows = Array.isArray(events) ? events : [];
    const durationMs = Number.isFinite(startMs) && Number.isFinite(endMs) ? Math.max(0, endMs - startMs) : 0;
    const orderDenominator = Math.max(rows.length - 1, 1);
    return rows.map((event, index) => {
      const copy = Object.assign({}, event);
      copy._turn_scoped = true;
      if (durationMs > 0 && Number.isFinite(copy._time_ms)) {
        copy._timeline_position = clamp((copy._time_ms - startMs) / durationMs, 0, 1);
        copy._timeline_label = formatElapsed(Math.max(0, copy._time_ms - startMs));
      } else {
        copy._timeline_position = index / orderDenominator;
        copy._timeline_label = `#${index + 1}`;
      }
      return copy;
    });
  }

  function timelineRunForDisplay(run) {
    if (!run || !isCodexSessionRun(run)) return run;
    const turn = selectedTurnForRun(run);
    if (!turn) return run;
    const startMs = Number(turn.startMs);
    const endMs = Number(turn.endMs);
    const cached = cachedTurnEvents(run, turn);
    const baseEvents = cached || (run._detailsLoaded ? run.events : []);
    const events = (Array.isArray(baseEvents) ? baseEvents : []).filter((event) => {
      if (!Number.isFinite(event._time_ms)) return false;
      return event._time_ms >= startMs && event._time_ms <= endMs;
    });
    const scopedEvents = rebaseTimelineEventsForWindow(events, startMs, endMs);
    const scopedRuntimes = runtimeForActors(scopedEvents, state.agentProfiles || {});
    return Object.assign({}, run, {
      events: scopedEvents,
      eventCount: Number(turn.eventCount || scopedEvents.length || 0),
      turns: 1,
      runtimes: scopedRuntimes.length ? scopedRuntimes : run.runtimes,
      turnSummaries: [turn],
      timelineMode: Number.isFinite(startMs) && Number.isFinite(endMs) && endMs > startMs ? "time" : run.timelineMode,
      timelineStartMs: Number.isFinite(startMs) ? startMs : run.timelineStartMs,
      timelineDurationMs: Number.isFinite(startMs) && Number.isFinite(endMs) ? Math.max(0, endMs - startMs) : run.timelineDurationMs,
      _turnScoped: true,
      _selectedTurn: turn,
      _turnDetailLoaded: Boolean(cached) || Boolean(run._detailsLoaded),
      _turnDetailLoading: run._turnDetailsLoadingKey === turnKey(turn) || Boolean(run._detailsLoading),
      _turnDetailError: run._turnDetailError || "",
    });
  }

  function renderSpanTimeline(run) {
    if (els.timelineTitle) els.timelineTitle.textContent = "Execution Timeline";
    const rawSummary = timelineSpanBars(run);
    renderTimelineLegend(timelineLegendItemsForSpanSummary(rawSummary));
    const summary = applyTimelineAgentFilterToSpanSummary(rawSummary);
    els.timelineGrid.className =
      "timeline-grid span-mode" +
      (summary.kind === "desktop-turns" ? " desktop-turn-mode" : "") +
      (summary.kind === "turn-detail" ? " turn-detail-mode" : "") +
      (state.density === "compact" ? " compact" : "");
    if (!summary.hasTimeAxis) {
      els.timelineSubtitle.textContent = "No captured timestamps; execution bars are unavailable";
      els.timelineGrid.innerHTML = `<div class="empty-state"><div><strong>No time axis</strong><span>Execution view needs captured timestamps.</span></div></div>`;
      return;
    }
    if (!summary.bars.length && run._turnScoped && isCodexSessionRun(run) && !run._turnDetailLoaded && run.source) {
      const sourceRun = state.runs.find((entry) => entry.id === run.id) || run;
      if (!run._turnDetailLoading) maybeLoadSelectedTurnDetails(sourceRun);
      const turn = run._selectedTurn || {};
      const error = run._turnDetailError ? ` · ${run._turnDetailError}` : "";
      els.timelineSubtitle.textContent = `Selected turn · loading event detail${error}`;
      els.timelineGrid.innerHTML = `<div class="empty-state"><div><strong>${run._turnDetailError ? "Turn detail unavailable" : "Loading selected turn"}</strong><span>${run._turnDetailError ? "Use raw event detail if you need the full replay." : "Fetching only this turn's rollout events before drawing the timeline."}</span></div></div>`;
      return;
    }
    if (!summary.bars.length) {
      els.timelineSubtitle.textContent = `0 execution bars · time axis from captured timestamps`;
      els.timelineGrid.innerHTML = `<div class="empty-state"><div><strong>No execution spans detected</strong><span>No turn, wait, or delegated-agent duration spans were found.</span></div></div>`;
      return;
    }
    renderSpanSummary(
      run,
      summary,
      summary.kind === "turn-detail"
        ? () => turnDetailTimelineSubtitle(run, summary)
        : summary.kind === "desktop-turns"
          ? (rendered) => desktopTurnTimelineSubtitle(run, summary, rendered)
          : null
    );
  }

  function renderDesktopTurnTimeline(run) {
    const summary = timelineSpanBars(run);
    els.timelineGrid.className = "timeline-grid span-mode desktop-turn-mode" + (state.density === "compact" ? " compact" : "");
    if (!summary.hasTimeAxis || !summary.bars.length) {
      els.timelineSubtitle.textContent = "Desktop thread has no turn timing data";
      els.timelineGrid.innerHTML = `<div class="empty-state"><div><strong>No turn timing</strong><span>Rollout detail did not expose turn start and completion timestamps.</span></div></div>`;
      return;
    }
    renderSpanSummary(run, summary, (rendered) => desktopTurnTimelineSubtitle(run, summary, rendered));
  }

  function desktopTurnTimelineSubtitle(run, summary, renderedBars) {
    const rendered = Number.isFinite(renderedBars) ? renderedBars : (summary.bars || []).length;
    const totalTurns = Number(summary.totalTurnCount || summary.bars.length || 0);
    const hiddenTurns = Number(summary.hiddenLowSignalTurns || 0);
    const shownTurns = Math.max(0, totalTurns - hiddenTurns) || summary.bars.length;
    const turnText = hiddenTurns
      ? `${formatNumber(summary.eventCount || (run.events || []).length)} events across ${formatNumber(totalTurns)} turns · showing ${formatNumber(shownTurns)} significant turns · ${formatNumber(hiddenTurns)} low-signal hidden`
      : `${formatNumber(summary.eventCount || (run.events || []).length)} events grouped into ${formatNumber(summary.bars.length)} turns`;
    const axisText = summary.activeTimeAxis
      ? `active-time axis · ${formatElapsed(summary.hiddenIdleMs || 0)} idle hidden`
      : "wall-clock axis";
    return rendered < (summary.bars || []).length
      ? `${turnText} · ${formatNumber(rendered)} bars · ${axisText}`
      : `${turnText} · ${axisText}`;
  }

  function turnDetailTimelineSubtitle(run, summary) {
    const turn = run && run._selectedTurn;
    const bars = Number((summary && summary.bars && summary.bars.length) || 0);
    const token = firstString(turn && turn.tokenLabel);
    return [
      formatElapsed(Number(turn && turn.durationMs) || Number(run && run.timelineDurationMs) || 0),
      `${formatCompactNumber(Number(turn && turn.eventCount) || Number(run && run.eventCount) || 0)} events`,
      token,
      `${formatNumber(bars)} ${plural(bars, "bar")}`,
    ].filter(Boolean).join(" · ");
  }

  function renderSpanSummary(run, summary, subtitle) {
    const laneLayouts = summary.lanes.map((lane) => ({ lane, layout: layoutSpanBarsForLane(lane.bars, { disableClustering: lane.disableClustering, detailMode: lane.detailMode }) }));
    const renderedBars = laneLayouts.reduce((sum, entry) => sum + entry.layout.bars.length, 0);
    const subtitleText = typeof subtitle === "function" ? subtitle(renderedBars) : subtitle;
    els.timelineSubtitle.textContent = subtitleText || spanTimelineSubtitle(summary, renderedBars);
    const gridLines = renderGridLines();
    const lanes = laneLayouts
      .map(({ lane, layout }) => {
        const bars = layout.bars
          .map((bar) => {
            const selected = Number.isFinite(bar.targetIndex) && bar.targetIndex === state.selectedIndex ? " selected" : "";
        const agentClass = spanAgentClass(lane, bar);
        const widthClass = spanWidthClass(bar);
        const classes = ["span-bar", bar.kind || "span", spanDensityClass(bar), agentClass, widthClass, bar.narrow ? "narrow" : "", bar.clustered ? "span-cluster" : "", bar.batch ? "batch" : "", bar.open ? "open" : "", selected].filter(Boolean).join(" ");
            const title = spanBarTitle(lane, bar);
            const theme = agentThemeStyle(timelineAgentType(lane, bar, []));
            const turnAttr = bar.turnKey ? ` data-turn-key="${escapeHtml(bar.turnKey)}"` : "";
            const text = spanBarDisplayText(bar);
            const textClass = text.primary ? "" : " textless";
            return `
              <button class="${classes}${textClass}" style="left:${bar.left}%;width:${bar.width}%;top:${bar.top}px;${theme}" type="button" data-index="${Number.isFinite(bar.targetIndex) ? bar.targetIndex : ""}"${turnAttr} title="${escapeHtml(title)}">
                ${text.primary ? `<strong>${escapeHtml(text.primary)}</strong>` : ""}
                ${text.secondary ? `<span>${escapeHtml(text.secondary)}</span>` : ""}
              </button>
            `;
          })
          .join("");
        return `
          <div class="actor-lane span-lane" style="--lane-height:${layout.height}px;">
            <div class="actor-label"><strong>${escapeHtml(lane.label)}</strong><span>${escapeHtml(lane.detail)}</span></div>
            <div class="lane-track">${gridLines}${bars}</div>
          </div>
        `;
      })
      .join("");
    els.timelineGrid.innerHTML = `
      <div class="timeline-inner">
        <div class="time-axis">
          <div class="axis-label">Lane</div>
          <div class="axis-track">${renderAxisTicks(axisRunForSpanSummary(run, summary))}</div>
        </div>
        ${lanes}
      </div>
    `;
    els.timelineGrid.querySelectorAll(".span-bar").forEach((node) => {
      node.addEventListener("click", () => {
        const rawTurnKey = node.getAttribute("data-turn-key") || "";
        if (rawTurnKey) {
          const sourceRun = activeRun();
          state.userSelectedRun = true;
          if (state.selectedTurnKey === rawTurnKey) {
            clearSelection();
          } else {
            state.selectedTurnKey = rawTurnKey;
            state.selectedIndex = -1;
            state.timelineView = "execution";
            maybeLoadSelectedTurnDetails(sourceRun);
          }
          saveViewState();
          render(TURN_DETAIL_PANELS);
          return;
        }
        const rawIndex = node.getAttribute("data-index");
        if (rawIndex == null || rawIndex === "") return;
        const index = Number(rawIndex);
        if (!Number.isFinite(index)) return;
        state.selectedIndex = index;
        render(EVENT_DETAIL_PANELS);
      });
    });
  }

  function spanBarDisplayText(bar) {
    const width = Number(bar && bar.width);
    const kind = String((bar && bar.kind) || "");
    const primary = firstString(bar && bar.displayLabel, bar && bar.label);
    const secondary = firstString(bar && bar.secondaryLabel, bar && bar.durationLabel);
    if (!Number.isFinite(width)) return { primary, secondary };
    if (width < 3.4) return { primary: "", secondary: "" };
    if (width < 6.5) return { primary: compactSpanInitial(bar), secondary: "" };
    if (width < 12) return { primary: compactSpanPrimary(primary, kind), secondary: "" };
    if (width < 18) return { primary: compactSpanPrimary(primary, kind), secondary: compactSpanSecondary(secondary) };
    return { primary, secondary };
  }

  function compactSpanInitial(bar) {
    const kind = String((bar && bar.kind) || "");
    if (kind.includes("file")) return "";
    if (kind.includes("tool")) return "";
    if (kind.includes("subagent")) return String(firstString(bar && bar.label, "A")).charAt(0).toUpperCase();
    if (kind.includes("model")) return "";
    const label = firstString(bar && bar.displayLabel, bar && bar.label);
    return label ? label.charAt(0).toUpperCase() : "";
  }

  function compactSpanPrimary(label, kind) {
    const text = String(label || "");
    if (!text) return "";
    if (kind.includes("model")) return text.replace(/\s+model$/i, "") || "Model";
    if (kind.includes("tool")) return text.replace(/\s+calls$/i, "") || "Tools";
    if (kind.includes("file")) return text;
    if (text.length > 18) return compact(text, 18);
    return text;
  }

  function compactSpanSecondary(label) {
    const text = String(label || "");
    if (!text) return "";
    if (/^\d+(\.\d+)?[KMB]?\s+events$/i.test(text)) return text.replace(/\s+events$/i, " ev");
    if (/^\d+(\.\d+)?[KMB]?\s+calls$/i.test(text)) return text.replace(/\s+calls$/i, " calls");
    return text.length > 18 ? compact(text, 18) : text;
  }

  function timelineLegendItemsForEvents(run, events) {
    const entries = timelineLaneEntries(Array.isArray(events) ? events : [], run);
    if (run && run._turnScoped) return timelineLegendItemsFromModelRows(run, entries);
    const counts = new Map();
    entries.forEach((entry) => {
      const lane = { key: entry._lane_key, label: entry._lane_label, detail: entry._lane_detail };
      const type = timelineAgentType(lane, entry, [entry]);
      counts.set(type, (counts.get(type) || 0) + 1);
    });
    return timelineLegendItemsFromCounts(counts);
  }

  function timelineLegendItemsForSpanSummary(summary) {
    if (summary && summary.kind === "turn-detail") return timelineLegendItemsFromModelRows(null, (summary.bars || []));
    const counts = new Map();
    ((summary && summary.lanes) || []).forEach((lane) => {
      (lane.bars || []).forEach((bar) => {
        const type = timelineAgentType(lane, bar, []);
        counts.set(type, (counts.get(type) || 0) + 1);
      });
    });
    return timelineLegendItemsFromCounts(counts);
  }

  function timelineLegendItemsFromModelRows(run, rows) {
    const counts = new Map();
    (Array.isArray(rows) ? rows : []).forEach((row) => {
      const type = normalizedAgentType(row && row.agentType ? row.agentType : row && row._lane_agent_type ? row._lane_agent_type : "main");
      const meta = row && row.modelKey
        ? {
            key: row.modelKey,
            label: row.modelLabel || selectedTurnAgentLaneDetail(type, run),
            agentType: type,
            providerBadge: row.modelProviderBadge || "",
          }
        : timelineModelMetaForAgentType(run, type);
      const key = meta.key || `${type}:${meta.label}`;
      const existing = counts.get(key) || {
        type,
        classType: type,
        label: meta.label || agentTypeDisplayName(type),
        providerBadge: meta.providerBadge || "",
        count: 0,
      };
      existing.count += 1;
      counts.set(key, existing);
    });
    const rowsOut = Array.from(counts.values()).sort((a, b) => timelineAgentSortRank(a.type) - timelineAgentSortRank(b.type) || a.label.localeCompare(b.label));
    const total = rowsOut.reduce((sum, item) => sum + item.count, 0);
    return total ? [{ type: "all", classType: "all", label: "All", count: total }].concat(rowsOut) : [];
  }

  function timelineLegendItemsFromCounts(counts) {
    const rows = TIMELINE_AGENT_TYPES.map((type) => ({
      type,
      label: agentTypeDisplayName(type),
      count: Number(counts.get(type) || 0),
    })).filter((item) => item.count > 0);
    const total = rows.reduce((sum, item) => sum + item.count, 0);
    return total ? [{ type: "all", label: "All", count: total }].concat(rows) : [];
  }

  function renderTimelineLegend(items) {
    if (!els.timelineLegend) return;
    const rows = Array.isArray(items) ? items : [];
    if (!rows.length) {
      els.timelineLegend.hidden = true;
      els.timelineLegend.innerHTML = "";
      return;
    }
    const active = normalizeTimelineAgentFilter(state.timelineAgentFilter);
    els.timelineLegend.hidden = false;
    els.timelineLegend.innerHTML = timelineLegendHtml(rows, active);
    els.timelineLegend.querySelectorAll("[data-agent-filter]").forEach((button) => {
      button.addEventListener("click", () => {
        const next = normalizeTimelineAgentFilter(button.getAttribute("data-agent-filter"));
        state.timelineAgentFilter = active === next && next !== "all" ? "all" : next;
        saveViewState();
        renderTimeline();
      });
    });
  }

  function applyTimelineAgentFilterToEvents(events, run = null) {
    const filter = normalizeTimelineAgentFilter(state.timelineAgentFilter);
    if (filter === "all") return Array.isArray(events) ? events : [];
    if (run && run._turnScoped) {
      return timelineLaneEntries(Array.isArray(events) ? events : [], run).filter((event) => timelineAgentType(null, event, [event]) === filter);
    }
    return (Array.isArray(events) ? events : []).filter((event) => timelineAgentType(null, event, [event]) === filter);
  }

  function applyTimelineAgentFilterToSpanSummary(summary) {
    const filter = normalizeTimelineAgentFilter(state.timelineAgentFilter);
    if (filter === "all" || !summary) return summary;
    const lanes = ((summary && summary.lanes) || [])
      .map((lane) => {
        const bars = (lane.bars || []).filter((bar) => timelineAgentType(lane, bar, []) === filter);
        return Object.assign({}, lane, { bars });
      })
      .filter((lane) => lane.bars.length);
    const bars = lanes.flatMap((lane) => lane.bars);
    return Object.assign({}, summary, { lanes, bars });
  }

  function axisRunForSpanSummary(run, summary) {
    if (!summary || !summary.activeTimeAxis) return run;
    return Object.assign({}, run, {
      _activeTimeAxis: true,
      timelineMode: "time",
      timelineStartMs: 0,
      timelineDurationMs: summary.durationMs || 0,
    });
  }

  function spanTimelineSubtitle(summary, renderedBars) {
    const rendered = Number.isFinite(renderedBars) ? renderedBars : (summary.bars || []).length;
    return rendered < summary.bars.length
      ? `${summary.bars.length} bars compressed into ${rendered} across ${summary.lanes.length} ${plural(summary.lanes.length, "lane")}`
      : `${summary.bars.length} bars across ${summary.lanes.length} ${plural(summary.lanes.length, "lane")}`;
  }

  function shouldRenderDesktopTurnOverview(run, events) {
    return Boolean(isCodexSessionRun(run) && !state.query && state.status === "all" && (events || []).length >= TIMELINE_LARGE_EVENT_THRESHOLD);
  }

  function spanBarTitle(lane, bar) {
    const parts = [
      lane.label,
      bar.label,
      bar.durationLabel,
      bar.detail,
      bar.eventLabel || "",
      bar.wallTimeLabel || "",
      bar.elapsedRangeLabel ? `elapsed ${bar.elapsedRangeLabel}` : "",
      bar.batch ? "batch wait" : "",
      bar.open ? "open span" : "",
      bar.startLabel ? `starts ${bar.startLabel}` : "",
    ].filter(Boolean);
    return parts.join(" · ");
  }

  function layoutSpanBarsForLane(bars, options = {}) {
    const displayBars = options.disableClustering ? (Array.isArray(bars) ? bars.slice() : []) : clusterSpanBarsForDisplay(bars, options);
    const compact = state.density === "compact";
    const baseTop = compact ? 14 : 16;
    const rowGap = compact ? 22 : 26;
    if (options.disableClustering) {
      const laidOut = displayBars
        .slice()
        .sort((a, b) => a.left - b.left || spanKindRank(a.kind) - spanKindRank(b.kind) || a.label.localeCompare(b.label))
        .map((bar) => Object.assign({}, bar, { top: baseTop, narrow: bar.width < 4.8 }));
      return { bars: laidOut, height: compact ? 58 : 68 };
    }
    const minGap = displayBars.length >= TIMELINE_SPAN_CLUSTER_MIN_BARS ? 1.2 : 0.7;
    const levels = [];
    const laidOut = displayBars
      .slice()
      .sort((a, b) => a.left - b.left || spanKindRank(a.kind) - spanKindRank(b.kind) || a.label.localeCompare(b.label))
      .map((bar) => {
        const right = Math.min(100, bar.left + bar.width);
        let level = levels.findIndex((lastRight) => bar.left > lastRight + minGap);
        if (level < 0) {
          level = levels.length;
          levels.push(-Infinity);
        }
        levels[level] = right;
        return Object.assign({}, bar, { top: baseTop + level * rowGap });
      });
    const height = Math.max(compact ? 58 : 68, baseTop + Math.max(1, levels.length) * rowGap + (compact ? 12 : 14));
    return { bars: laidOut, height };
  }

  function clusterSpanBarsForDisplay(bars, options = {}) {
    const items = Array.isArray(bars) ? bars.slice().sort((a, b) => a.startMs - b.startMs || a.endMs - b.endMs) : [];
    if (items.length < TIMELINE_SPAN_CLUSTER_MIN_BARS) return items;
    if (options.detailMode && !shouldClusterDetailSpanBars(items)) return items;
    if (items.every((bar) => bar.kind === "desktop-turn")) return clusterDesktopTurnBarsByIdle(items);
    const gap = items.length >= 50 ? 3.2 : 2.2;
    const clusters = [];
    items.forEach((bar) => {
      const right = Math.min(100, bar.left + bar.width);
      const current = clusters[clusters.length - 1];
      if (current && bar.left <= current.right + gap) {
        current.bars.push(bar);
        current.right = Math.max(current.right, right);
        current.startMs = Math.min(current.startMs, bar.startMs);
        current.endMs = Math.max(current.endMs, bar.endMs);
        return;
      }
      clusters.push({
        bars: [bar],
        left: bar.left,
        right,
        startMs: bar.startMs,
        endMs: bar.endMs,
      });
    });
    return clusters.flatMap((cluster) => {
      if (cluster.bars.length === 1) return cluster.bars;
      const first = cluster.bars[0];
      const representative = cluster.bars.find((bar) => Number.isFinite(bar.targetIndex)) || first;
      const kinds = Array.from(new Set(cluster.bars.map((bar) => bar.kind || "span")));
      const onlyDesktopTurns = kinds.length === 1 && kinds[0] === "desktop-turn";
      const durationMs = Math.max(0, cluster.endMs - cluster.startMs);
      const eventCount = cluster.bars.reduce((sum, bar) => sum + Math.max(0, Number(bar.eventCount || 0)), 0);
      const maxDensity = cluster.bars.reduce((max, bar) => Math.max(max, Number(bar.densityLevel || 0)), 0);
      const wallTimeLabel = `${formatTimelineWallTime(cluster.startMs)}-${formatTimelineWallTime(cluster.endMs)}`;
      return [
        Object.assign({}, representative, {
          kind: onlyDesktopTurns ? "desktop-turn-band" : "span-cluster",
          label: onlyDesktopTurns ? `${cluster.bars.length} turns` : `${cluster.bars.length} spans`,
          displayLabel: onlyDesktopTurns ? `${cluster.bars.length} turns` : "",
          detail: onlyDesktopTurns ? desktopTurnBandDetail(cluster.bars, eventCount) : spanClusterDetail(cluster.bars, kinds),
          startMs: cluster.startMs,
          endMs: cluster.endMs,
          durationMs,
          left: cluster.left,
          width: Math.max(2.4, cluster.right - cluster.left),
          startLabel: first.startLabel,
          durationLabel: formatElapsed(durationMs),
          secondaryLabel: onlyDesktopTurns ? `${formatElapsed(durationMs)} · ${formatCompactNumber(eventCount)} events` : "",
          eventCount,
          eventLabel: onlyDesktopTurns ? `${formatCompactNumber(eventCount)} events` : "",
          wallTimeLabel,
          densityLevel: onlyDesktopTurns ? Math.max(1, Math.min(5, maxDensity || 1)) : representative.densityLevel,
          sourceCount: cluster.bars.length,
          turnKey: "",
          clustered: true,
          batch: cluster.bars.some((bar) => bar.batch),
          open: cluster.bars.some((bar) => bar.open),
          targetIndex: representative.targetIndex,
        }),
      ];
    });
  }

  function shouldClusterDetailSpanBars(items) {
    const rows = Array.isArray(items) ? items : [];
    if (rows.length < TIMELINE_SPAN_CLUSTER_MIN_BARS) return false;
    return rows.every((bar) => bar.kind === "file-activity" || bar.kind === "tool-activity");
  }

  function clusterDesktopTurnBarsByIdle(items) {
    const groups = [];
    items.forEach((bar) => {
      const current = groups[groups.length - 1];
      if (current && Number(bar.hiddenBeforeMs || 0) <= DESKTOP_IDLE_GAP_THRESHOLD_MS) {
        current.push(bar);
        return;
      }
      groups.push([bar]);
    });
    return groups.flatMap((group) => {
      if (group.length === 1) return group;
      const first = group[0];
      const last = group[group.length - 1];
      const representative = group.reduce((best, bar) => (Number(bar.eventCount || 0) > Number(best.eventCount || 0) ? bar : best), first);
      const eventCount = group.reduce((sum, bar) => sum + Math.max(0, Number(bar.eventCount || 0)), 0);
      const maxDensity = group.reduce((max, bar) => Math.max(max, Number(bar.densityLevel || 0)), 0);
      const startMs = first.startMs;
      const endMs = last.endMs;
      const durationMs = Math.max(0, endMs - startMs);
      return [
        Object.assign({}, representative, {
          kind: "desktop-turn-band",
          label: `${group.length} turns`,
          displayLabel: `${group.length} turns`,
          detail: desktopTurnBandDetail(group, eventCount),
          startMs,
          endMs,
          durationMs,
          left: first.left,
          width: Math.max(2.8, Math.min(100, last.left + last.width) - first.left),
          durationLabel: formatElapsed(durationMs),
          secondaryLabel: `${formatElapsed(durationMs)} · ${formatCompactNumber(eventCount)} events`,
          eventCount,
          eventLabel: `${formatCompactNumber(eventCount)} events`,
          wallTimeLabel: `${first.wallTimeLabel || ""}${last.wallTimeLabel && last !== first ? ` → ${last.wallTimeLabel}` : ""}`,
          densityLevel: Math.max(1, Math.min(5, maxDensity || 1)),
          sourceCount: group.length,
          turnKey: "",
          clustered: true,
          batch: group.some((bar) => bar.batch),
          open: group.some((bar) => bar.open),
          targetIndex: representative.targetIndex,
        }),
      ];
    });
  }

  function desktopTurnBandDetail(bars, eventCount) {
    const openCount = bars.filter((bar) => bar.open).length;
    const parts = [`${bars.length} turns`, `${formatCompactNumber(eventCount)} events`];
    if (openCount) parts.push(`${openCount} open`);
    return parts.join(" · ");
  }

  function spanClusterDetail(bars, kinds) {
    const kindLabels = (kinds || []).map((kind) => titleCase(String(kind).replace(/-/g, " "))).slice(0, 3);
    const waitCount = bars.filter((bar) => bar.kind === "main-wait").length;
    const parts = [`${bars.length} source spans`];
    if (kindLabels.length) parts.push(kindLabels.join(", "));
    if (waitCount) parts.push(`${waitCount} waits`);
    return parts.join(" · ");
  }

  function timelineLaneEntries(events, run = null) {
    const entries = [];
    const sourceEvents = run && run._turnScoped && !events.every((event) => event && event._semantic_timeline_item)
      ? selectedTurnSemanticTimelineItems(events, run)
      : events;
    sourceEvents.forEach((event) => {
      if (run && run._turnScoped) {
        const agentType = selectedTurnLaneAgentType(event);
        const meta = timelineModelMetaForAgentType(run, agentType);
        entries.push(
          Object.assign({}, event, {
            agentType,
            _lane_agent_type: agentType,
            _lane_key: `agent:${agentType}`,
            _lane_label: selectedTurnAgentLaneLabel(agentType),
            _lane_detail: selectedTurnAgentLaneDetail(agentType, run),
            _lane_sort_ms: event._time_ms,
            modelLabel: meta.label,
            modelKey: meta.key,
            modelProvider: meta.provider,
            modelProviderBadge: meta.providerBadge,
            effortClass: meta.effortClass,
            providerClass: meta.providerClass,
          })
        );
        return;
      }
      const item = getItem(event);
      const ids = item.type === "collab_tool_call" ? collabReceiverIds(item) : [];
      if (ids.length) {
        const agentType = normalizedAgentType(event._collab_actor || actorForEvent(event) || "subagent");
        ids.forEach((threadId) => {
          entries.push(
            Object.assign({}, event, {
              _lane_key: `agent:${agentType}`,
              _lane_label: agentTypeDisplayName(agentType),
              _lane_detail: selectedTurnAgentLaneDetail(agentType, run),
              _lane_sort_ms: event._time_ms,
              threadId,
              agentType,
            })
          );
        });
        return;
      }
      const actor = event._actor || actorForEvent(event) || "main";
      entries.push(
        Object.assign({}, event, {
          _lane_key: `actor:${actor}`,
          _lane_label: titleCase(actor),
          _lane_detail: laneDetailForActor(actor),
          _lane_sort_ms: event._time_ms,
        })
      );
    });
    return assignLanes(entries, "events").flatMap((lane) => lane.events);
  }

  function selectedTurnSemanticTimelineItems(events, run = null) {
    const rows = Array.isArray(events) ? events : [];
    const turn = run && run._selectedTurn;
    const startMs = Number(turn && turn.startMs);
    const endMs = Number(turn && turn.endMs);
    if (!rows.length || !run || !run._turnScoped || !Number.isFinite(startMs) || !Number.isFinite(endMs) || endMs <= startMs) return rows;
    const items = [];
    ["model", "subagent", "tool", "file"].forEach((category) => {
      desktopTurnActivitySpanBars(rows, turn, category).forEach((bar) => {
        items.push(semanticTimelineItemFromBar(bar, rows, run, category));
      });
    });
    return items
      .filter(Boolean)
      .sort((a, b) => (a._time_ms - b._time_ms) || (a._index - b._index));
  }

  function semanticTimelineItemFromBar(bar, events, run, category) {
    if (!bar) return null;
    const turn = run && run._selectedTurn;
    const timelineStart = Number(run && run.timelineStartMs);
    const timelineDuration = Number(run && run.timelineDurationMs);
    const startMs = Number(bar.startMs);
    const endMs = Number(bar.endMs);
    if (!Number.isFinite(startMs)) return null;
    const duration = Number.isFinite(timelineDuration) && timelineDuration > 0
      ? timelineDuration
      : Math.max(1, Number(turn && turn.endMs) - Number(turn && turn.startMs));
    const origin = Number.isFinite(timelineStart) ? timelineStart : Number(turn && turn.startMs);
    const startPosition = Number.isFinite(origin) ? clamp((startMs - origin) / duration, 0, 1) : 0;
    const endPosition = Number.isFinite(origin) && Number.isFinite(endMs) ? clamp((endMs - origin) / duration, startPosition, 1) : startPosition;
    const targetIndex = Number.isFinite(Number(bar.targetIndex)) ? Number(bar.targetIndex) : -1;
    const representative = events.find((event) => event && event._index === targetIndex) || events.find((event) => desktopTurnActivityCategory(event) === category) || events[0] || {};
    const agentType = selectedTurnActivityLaneType(category, bar.agentType);
    const meta = timelineModelMetaForAgentType(run, agentType);
    const label = semanticTimelineItemLabel(bar, category);
    const rangeLabel = semanticTimelineRangeLabel(run, startMs, endMs);
    const secondary = semanticTimelineItemSecondary(bar, category, rangeLabel);
    return Object.assign({}, representative, {
      _semantic_timeline_item: true,
      _semantic_category: category,
      _semantic_source_count: Number(bar.eventCount || 1),
      _semantic_label: label,
      _semantic_secondary: secondary,
      _semantic_title: semanticTimelineItemTitle(bar, category, rangeLabel),
      _semantic_start_position: startPosition,
      _semantic_end_position: Math.max(endPosition, startPosition),
      _index: Number.isFinite(targetIndex) ? targetIndex : Number(representative._index || 0),
      _time_ms: startMs,
      _timeline_position: startPosition,
      _timeline_label: elapsedLabelForMs(run, startMs),
      agentType,
      _lane_agent_type: agentType,
      _lane_key: `agent:${agentType}`,
      _lane_label: selectedTurnAgentLaneLabel(agentType),
      _lane_detail: selectedTurnAgentLaneDetail(agentType, run),
      _lane_sort_ms: startMs,
      modelLabel: meta.label,
      modelKey: meta.key,
      modelProvider: meta.provider,
      modelProviderBadge: meta.providerBadge,
      effortClass: meta.effortClass,
      providerClass: meta.providerClass,
    });
  }

  function semanticTimelineItemLabel(bar, category) {
    if (category === "file") return bar.eventLabel || bar.label || "File changes";
    if (category === "tool") return bar.eventLabel || "Tool calls";
    return bar.displayLabel || bar.label || agentTypeDisplayName(bar.agentType);
  }

  function semanticTimelineItemSecondary(bar, category, rangeLabel) {
    if (category === "file") {
      return bar.secondaryLabel && bar.secondaryLabel !== bar.eventLabel ? bar.secondaryLabel : firstString(rangeLabel, bar.durationLabel);
    }
    if (category === "tool") return firstString(rangeLabel, bar.durationLabel, bar.secondaryLabel);
    return firstString(bar.eventLabel, bar.durationLabel, bar.secondaryLabel);
  }

  function semanticTimelineItemTitle(bar, category, rangeLabel) {
    return Array.from(new Set([
      semanticTimelineItemLabel(bar, category),
      rangeLabel,
      bar.elapsedRangeLabel || [bar.startLabel, bar.endLabel].filter(Boolean).join("-"),
      bar.durationLabel,
      bar.detail,
      bar.eventLabel,
    ].filter(Boolean))).join(" · ");
  }

  function elapsedLabelForMs(run, value) {
    const start = Number(run && run.timelineStartMs);
    return Number.isFinite(start) && Number.isFinite(value) ? formatElapsed(Math.max(0, value - start)) : "";
  }

  function semanticTimelineRangeLabel(run, startMs, endMs) {
    const start = elapsedLabelForMs(run, startMs);
    const end = elapsedLabelForMs(run, endMs);
    if (!start) return "";
    return end && end !== start ? `${start}-${end}` : start;
  }

  function selectedTurnEventAgentType(event) {
    const category = desktopTurnActivityCategory(event);
    if (category === "subagent") return normalizedAgentType(subagentEventType(event));
    if (category === "model") return normalizedAgentType(modelActivityAgentType(event));
    return normalizedAgentType(activityOwnerAgentType(event));
  }

  function selectedTurnLaneAgentType(event) {
    const category = desktopTurnActivityCategory(event);
    if (category === "tool") return "tool";
    if (category === "file") return "files";
    return selectedTurnEventAgentType(event);
  }

  function timelineAgentSortRank(type) {
    const value = normalizedAgentType(type);
    const index = TIMELINE_AGENT_TYPES.indexOf(value);
    return index < 0 ? TIMELINE_AGENT_TYPES.length : index;
  }

  function laneDetailForActor(actor) {
    const value = String(actor || "").toLowerCase();
    if (value === "main") return "codex";
    if (value === "tool" || value === "shell" || value === "web") return "Tool calls";
    if (value === "files") return "File changes";
    return TOOL_ACTORS.has(value) ? "Tool activity" : "subagent";
  }

  function layoutActorEvents(actorEvents) {
    const topSets = {
      1: [50],
      2: [35, 65],
      3: [24, 50, 76],
      4: [16, 39, 62, 85],
      5: [10, 30, 50, 70, 90],
    };
    const heights = state.density === "compact" ? [0, 78, 96, 112, 132, 152] : [0, 84, 104, 124, 146, 166];
    const minGap = actorEvents.length >= TIMELINE_LARGE_EVENT_THRESHOLD ? (state.density === "compact" ? 22 : 24) : state.density === "compact" ? 16 : 18;
    const maxLevels = 5;
    const lastRightByLevel = Array.from({ length: maxLevels }, () => -Infinity);
    const orderedEvents = actorEvents
      .slice()
      .sort((a, b) => (a._timeline_position - b._timeline_position) || (a._index - b._index));
    const timelineItems = clusterTimelineEvents(orderedEvents);
    const laidOut = timelineItems.map((item) => {
        const position = Number.isFinite(item.position) ? item.position : item.event._index / Math.max(actorEvents.length - 1, 1);
        const startPosition = Number.isFinite(item.start) ? item.start : position;
        const endPosition = Number.isFinite(item.end) ? Math.max(item.end, startPosition) : startPosition;
        const left = axisPositionForRatio(startPosition);
        const right = axisPositionForRatio(endPosition);
        const bandLike = (item.events && item.events.length > 1) || Boolean(item.event && item.event._semantic_timeline_item);
        const width = Math.max(bandLike ? 3.2 : 0, right - left);
        const occupiedRight = bandLike ? left + width : left;
        let level = lastRightByLevel.findIndex((lastRight) => left - lastRight >= minGap);
        if (level < 0) {
          level = lastRightByLevel.indexOf(Math.min.apply(null, lastRightByLevel));
        }
        lastRightByLevel[level] = occupiedRight;
        return { event: item.event, events: item.events, left, width, level };
      });
    const levelsUsed = Math.max(1, Math.min(maxLevels, Math.max.apply(null, laidOut.map((node) => node.level + 1))));
    const tops = topSets[levelsUsed] || topSets[maxLevels];
    return {
      height: heights[levelsUsed] || heights[maxLevels],
      nodes: laidOut.map((node) => Object.assign({}, node, { top: tops[Math.min(node.level, tops.length - 1)] })),
    };
  }

  function clusterTimelineEvents(events) {
    if (!Array.isArray(events)) return [];
    if (events.every((event) => event && event._semantic_timeline_item)) {
      return events.map(semanticTimelineClusterItem);
    }
    if (events.length < TIMELINE_CLUSTER_MIN_EVENTS) {
      return events.map((event) => ({ event, events: [event], position: event._timeline_position, start: event._timeline_position, end: event._timeline_position }));
    }
    const turnScoped = events.some((event) => event && event._turn_scoped);
    const clusterGap = timelineClusterGap(events.length, turnScoped);
    const clusters = [];
    events.forEach((event) => {
      const position = Number.isFinite(event._timeline_position) ? event._timeline_position : 0;
      const bucket = turnScoped ? timelineEventClusterBucket(event) : "";
      const current = clusters[clusters.length - 1];
      const eventMs = Number(event && event._time_ms);
      const timeGapMs = Number.isFinite(eventMs) && Number.isFinite(current && current.lastMs) ? eventMs - current.lastMs : 0;
      const maxTurnScopedGapMs = turnScoped ? timelineEventClusterMaxGapMs(event, events.length) : Infinity;
      if (current && position - current.end <= clusterGap && (!turnScoped || (current.bucket === bucket && timeGapMs <= maxTurnScopedGapMs))) {
        current.events.push(event);
        current.end = Math.max(current.end, position);
        if (Number.isFinite(eventMs)) current.lastMs = eventMs;
        current.position = current.events.reduce((sum, entry) => sum + (Number.isFinite(entry._timeline_position) ? entry._timeline_position : position), 0) / current.events.length;
        return;
      }
      clusters.push({ events: [event], start: position, end: position, position, bucket, lastMs: Number.isFinite(eventMs) ? eventMs : NaN });
    });
    return clusters.map((cluster) => ({
      event: cluster.events[0],
      events: cluster.events,
      position: cluster.position,
      start: cluster.start,
      end: cluster.end,
    }));
  }

  function semanticTimelineClusterItem(event) {
    const start = Number.isFinite(event && event._semantic_start_position) ? event._semantic_start_position : event && event._timeline_position;
    const end = Number.isFinite(event && event._semantic_end_position) ? event._semantic_end_position : start;
    return {
      event,
      events: [event],
      position: Number.isFinite(start) && Number.isFinite(end) ? (start + end) / 2 : start,
      start,
      end,
    };
  }

  function timelineEventClusterBucket(event) {
    const category = desktopTurnActivityCategory(event);
    if (category === "file") return `file:${activityOwnerAgentType(event) || "files"}`;
    if (category === "tool") return `tool:${activityOwnerAgentType(event) || "tool"}`;
    const activity = desktopTurnActivityBucket(event, category);
    return `${category}:${activity.key}`;
  }

  function timelineClusterLabel(clusterEvents, lane) {
    const events = Array.isArray(clusterEvents) ? clusterEvents : [];
    if (events.length === 1 && events[0] && events[0]._semantic_label) return events[0]._semantic_label;
    const count = events.length || Number(clusterEvents || 0);
    const category = dominantTimelineEvidenceCategory(events);
    if (category === "file") return fileActivitySummary(events).eventLabel;
    if (category === "tool") return `${formatCompactNumber(count)} calls`;
    const label = evidenceLabelForLane(lane, events[0], events);
    return label || `${formatCompactNumber(count)} events`;
  }

  function timelineClusterTimeLabel(clusterEvents, anchorEvent) {
    const events = Array.isArray(clusterEvents) ? clusterEvents : [];
    if (events.length === 1 && events[0] && events[0]._semantic_secondary) return events[0]._semantic_secondary;
    const first = events[0] || anchorEvent || {};
    const last = events[events.length - 1] || first;
    const timeLabel = first._timeline_label && last._timeline_label && first._timeline_label !== last._timeline_label ? `${first._timeline_label}-${last._timeline_label}` : (anchorEvent && anchorEvent._timeline_label) || first._timeline_label || "";
    const category = dominantTimelineEvidenceCategory(events);
    if (category === "file") return [timeLabel, fileActivitySummary(events).eventLabel].filter(Boolean).join(" · ");
    if (category === "tool") return [timeLabel, `${formatCompactNumber(events.length || 1)} calls`].filter(Boolean).join(" · ");
    return [timeLabel, `${formatCompactNumber(events.length || 1)} events`].filter(Boolean).join(" · ");
  }

  function timelinePointLabel(event, lane) {
    if (event && event._semantic_label) return event._semantic_label;
    const type = timelineAgentType(lane, event, [event]);
    if (isSpecificSubagentType(type)) return agentTypeDisplayName(type);
    const category = desktopTurnActivityCategory(event);
    if (category === "file") return "File";
    if (category === "tool") return "Tool";
    return timelineEventName(event);
  }

  function timelinePointSecondary(event, lane) {
    if (event && event._semantic_secondary) return event._semantic_secondary;
    const type = timelineAgentType(lane, event, [event]);
    const time = event._timeline_label || `#${event._index + 1}`;
    if (isSpecificSubagentType(type)) {
      return [timelineEventName(event).replace(/^Agent\s+/i, ""), time].filter(Boolean).join(" · ");
    }
    return time;
  }

  function timelineEvidenceClass(lane, event, events) {
    const category = dominantTimelineEvidenceCategory(events && events.length ? events : [event]);
    if (category === "file") return "evidence-files";
    if (category === "tool") return "evidence-tools";
    if (category === "subagent") return "evidence-subagent";
    const type = timelineAgentType(lane, event, events);
    const key = String((lane && lane.key) || "").toLowerCase();
    const detail = String((lane && lane.detail) || "").toLowerCase();
    if (isSubagentType(type) || detail.includes("subagent") || key.includes("thread:")) return "evidence-subagent";
    return "evidence-main";
  }

  function dominantTimelineEvidenceCategory(events) {
    const counts = new Map();
    (Array.isArray(events) ? events : []).forEach((event) => {
      const category = event && event._semantic_category ? event._semantic_category : desktopTurnActivityCategory(event);
      counts.set(category, (counts.get(category) || 0) + 1);
    });
    let best = "model";
    let bestCount = -1;
    counts.forEach((count, category) => {
      if (count > bestCount) {
        best = category;
        bestCount = count;
      }
    });
    return best;
  }

  function evidenceLabelForLane(lane, event, events) {
    const type = timelineAgentType(lane, event, events);
    if (isSpecificSubagentType(type)) return `${agentTypeDisplayName(type)} activity`;
    const klass = timelineEvidenceClass(lane, event, events);
    if (klass === "evidence-files") return "File changes";
    if (klass === "evidence-tools") return "Tool calls";
    if (klass === "evidence-subagent") return "Subagent activity";
    return "Model activity";
  }

  function timelineAgentClass(lane, event, events) {
    const role = timelineAgentType(lane, event, events);
    const effort = firstString(event && event.effortClass, lane && lane.effortClass);
    const provider = firstString(event && event.providerClass, lane && lane.providerClass);
    return [`agent-${role}`, effort, provider].filter(Boolean).join(" ");
  }

  function spanAgentClass(lane, bar) {
    const role = timelineAgentType(lane, bar, []);
    return [`agent-${role}`, bar && bar.effortClass, bar && bar.providerClass].filter(Boolean).join(" ");
  }

  function timelineAgentType(lane, event, events) {
    const rows = Array.isArray(events) ? events : [];
    const directCandidates = [
      event && event.agentType,
      event && event.agent_type,
      event && event.agentName,
      event && event.agent_name,
      event && event._collab_actor,
      event && event._actor,
    ].filter((candidate) => String(candidate || "").trim());
    for (const candidate of directCandidates) {
      const type = normalizedAgentType(candidate);
      if (type !== "subagent" || explicitSubagentCandidate(candidate)) return type;
    }
    const candidates = [
      lane && lane.label,
      lane && lane.detail,
      lane && lane.key,
    ];
    rows.forEach((row) => {
      candidates.push(row && row._collab_actor, row && row._actor);
    });
    for (const candidate of candidates) {
      const type = normalizedAgentType(candidate);
      if (type !== "subagent") return type;
    }
    return candidates.some((candidate) => normalizedAgentType(candidate) === "subagent") ? "subagent" : "main";
  }

  function explicitSubagentCandidate(value) {
    const raw = String(value || "").toLowerCase();
    return raw.includes("subagent") || raw.includes("thread:") || raw.includes("agent");
  }

  function normalizedAgentType(value) {
    const raw = String(value || "").toLowerCase();
    if (!raw) return "subagent";
    const squashed = raw.replace(/[\s_]+/g, "-");
    if (squashed.includes("mech-executor") || squashed.includes("mech") || squashed.includes("executor")) return "mech-executor";
    if (squashed.includes("reviewer") || squashed.includes("review")) return "reviewer";
    if (squashed.includes("explorer") || squashed.includes("explore")) return "explorer";
    if (squashed.includes("file")) return "files";
    if (squashed.includes("tool") || squashed.includes("shell") || squashed.includes("web") || squashed.includes("command")) return "tool";
    if (squashed.includes("main") || squashed.includes("codex") || squashed.includes("model")) return "main";
    if (squashed.includes("subagent") || squashed.includes("thread:") || squashed.includes("agent")) return "subagent";
    return "subagent";
  }

  function agentTypeDisplayName(type) {
    const value = normalizedAgentType(type);
    if (value === "mech-executor") return "Mech Executor";
    if (value === "reviewer") return "Reviewer";
    if (value === "explorer") return "Explorer";
    if (value === "files") return "File changes";
    if (value === "tool") return "Tool calls";
    if (value === "main") return "Main";
    return "Subagent";
  }

  function isSubagentType(type) {
    const value = normalizedAgentType(type);
    return value === "subagent" || isSpecificSubagentType(value);
  }

  function isSpecificSubagentType(type) {
    const value = normalizedAgentType(type);
    return value === "explorer" || value === "mech-executor" || value === "reviewer";
  }

  function renderAxisTicks(run) {
    return renderTimelineAxisTicksHtml(run, AXIS_POSITIONS);
  }

  function renderGridLines() {
    return timelineGridLinesHtml(AXIS_POSITIONS);
  }

  function renderDistribution() {
    const run = activeRun();
    if (!run) {
      els.distributionPanel.hidden = true;
      return;
    }
    if (isRolloutSummaryMode(run)) {
      els.distributionPanel.hidden = true;
      els.distributionGrid.innerHTML = "";
      return;
    }
    if (isCodexSessionRun(run) && serverTurnSummaries(run).length && !(run.events || []).length) {
      els.distributionPanel.hidden = true;
      els.distributionGrid.innerHTML = "";
      els.eventTableBody.innerHTML = "";
      return;
    }
    els.distributionPanel.hidden = false;
    const events = filteredEvents(run);
    const counts = countBy(events.map((event) => displayEventName(event)));
    const rows = Object.entries(counts).sort((a, b) => b[1] - a[1]);
    els.distributionGrid.innerHTML = distributionGridHtml(rows, events.length, DISTRIBUTION_PALETTE);
    els.eventTableWrap.hidden = !state.tableOpen;
    if (!state.tableOpen) {
      els.eventTableBody.innerHTML = "";
      return;
    }
    const tableEvents = events.slice(0, EVENT_TABLE_ROW_LIMIT);
    els.eventTableBody.innerHTML = eventTableRowsHtml(tableEvents, state.selectedIndex, events.length);
    els.eventTableBody.querySelectorAll("tr[data-index]").forEach((row) => {
      row.addEventListener("click", () => {
        state.selectedIndex = Number(row.getAttribute("data-index"));
        render(EVENT_DETAIL_PANELS);
      });
    });
  }

  function renderInspector() {
    const run = activeRun();
    if (run && isRolloutSummaryMode(run)) {
      renderSessionInspector(run);
      return;
    }
    if (run && isCodexSessionRun(run) && selectedTurnForRun(run) && state.selectedIndex < 0) {
      renderTurnInspector(run, selectedTurnForRun(run));
      return;
    }
    if (run && isCodexSessionRun(run) && !selectedTurnForRun(run)) {
      renderSessionInspector(run);
      return;
    }
    const event = run && run.events[state.selectedIndex];
    if (!event) {
      els.inspectorBody.innerHTML = `<div class="empty-state"><div><strong>No event selected</strong><span>Select a node or table row to inspect details.</span></div></div>`;
      return;
    }
    const evidence = verificationEvidence(run.events);
    const status = event._status || "event";
    const statusClass = status === "failed" ? "failed" : status === "in_progress" || event._event_type === "parse_error" ? "warning" : "";
    els.inspectorBody.innerHTML = `
      <section class="inspector-section selected-summary">
        <h3>${escapeHtml(displayEventName(event))} <span class="status-pill ${statusClass}">${escapeHtml(displayStatus(status))}</span></h3>
        <p title="${escapeHtml(event._detail)}">${escapeHtml(humanDetail(event, 180))}</p>
        <div class="kv-list">
          ${kv("Event", event._event_type)}
          ${kv("Item", event._item_type || "-")}
          ${kv("Lane", event._actor)}
          ${kv("Position", event._timeline_label || `#${event._index + 1}`)}
          ${Number.isFinite(event._time_ms) ? kv("Captured", formatTimestamp(event._time_ms)) : ""}
          ${kv("Line", event._line_number || event.line_number || "-")}
          ${event.thread_id ? kv("Thread", event.thread_id) : ""}
        </div>
      </section>
      <section class="inspector-section">
        <details>
          <summary>Raw JSON</summary>
          <pre class="code-block">${escapeHtml(JSON.stringify(stripPrivateFields(event), null, 2))}</pre>
        </details>
      </section>
      ${runDiagnosticsSection(run)}
      <section class="inspector-section">
        <h3>Observed Evidence (${evidence.length})</h3>
        <div class="evidence-list">
          ${evidence.length ? evidence.slice(0, 4).map(evidenceItem).join("") : '<span class="muted">No completed command, file, or agent activity detected.</span>'}
          ${evidence.length > 4 ? `<span class="muted">+ ${evidence.length - 4} more observed items in the event stream.</span>` : ""}
        </div>
      </section>
    `;
    els.inspectorBody.querySelectorAll(".diagnostic-jump").forEach((button) => {
      button.addEventListener("click", () => {
        selectDiagnosticEvent(Number(button.getAttribute("data-index")));
      });
    });
  }

  function renderSessionInspector(run) {
    const lifecycle = run.lifecycle || {};
    const rows = sessionContextRows(run);
    els.inspectorBody.innerHTML = `
      <section class="inspector-section selected-summary">
        <h3>Desktop Thread <span class="status-pill ${lifecycleClass(lifecycle)}">${escapeHtml(lifecycleMetricLabel(lifecycle))}</span></h3>
        <p>${escapeHtml((lifecycle && lifecycle.detail) || "Desktop rollout thread metadata")}</p>
        <div class="kv-list">
          ${rows.map((row) => kv(row.label, row.value)).join("")}
          ${kv("Raw events", formatNumber(eventCountForDisplay(run)))}
          ${kv("Rendered", `${formatNumber((run.events || []).length)} synthetic summary ${plural((run.events || []).length, "event")}`)}
        </div>
      </section>
      <section class="inspector-section">
        <details>
          <summary>Thread Metadata</summary>
          <pre class="code-block">${escapeHtml(JSON.stringify((run && run.traceMeta) || {}, null, 2))}</pre>
        </details>
      </section>
      <section class="inspector-section">
        <h3>Observed Evidence (0)</h3>
        <span class="muted">Summary-only Desktop threads do not expose completed command/file activity.</span>
      </section>
    `;
  }

  function coordinationSummaryForTurn(run, turn) {
    const scopedRun = timelineRunForDisplay(run);
    const events = Array.isArray(scopedRun && scopedRun.events) ? scopedRun.events : [];
    const delegation = summarizeDelegation(scopedRun || run, { scope: "turn" });
    const roleSet = new Set(normalizeCoordinationRoles(turn && turn.subagentRoles));
    delegation.links.forEach((link) => {
      const type = normalizedAgentType(link.actor || link.label);
      if (type && !["main", "tool", "files", "subagent"].includes(type)) roleSet.add(type);
    });
    if (events.length) {
      selectedTurnRuntimeAgentTypes(scopedRun).forEach((type) => {
        if (type && !["main", "tool", "files", "subagent"].includes(type)) roleSet.add(type);
      });
    }
    const toolCount = Number(turn && turn.toolCount) || countWhere(events, (event) => TOOL_ACTORS.has(event._actor) || ["tool_call", "mcp_tool_call", "command_execution"].includes(itemType(event)));
    const fileCount = Number(turn && turn.fileCount) || countWhere(events, (event) => itemType(event) === "file_change" || event._actor === "files");
    const subagentCount = Math.max(Number(turn && turn.subagentCount) || 0, delegation.links.length, roleSet.size);
    const modeInfo = inferCoordinationModeFromSignals({
      toolCount,
      fileCount,
      subagentCount,
      roles: Array.from(roleSet),
    });
    const recordedMode = firstString(turn && turn.coordinationMode);
    const mode = recordedMode ? normalizeCoordinationMode(recordedMode) : modeInfo.mode;
    return {
      mode,
      roles: Array.from(roleSet).sort((a, b) => timelineAgentSortRank(a) - timelineAgentSortRank(b) || a.localeCompare(b)),
      toolCount,
      fileCount,
      subagentCount,
      links: delegation.links,
      phases: coordinationPhaseRows(mode, Array.from(roleSet), { toolCount, fileCount, subagentCount, linkCount: delegation.links.length }),
    };
  }

  function renderTurnInspector(run, turn) {
    const coordination = coordinationSummaryForTurn(run, turn);
    els.inspectorBody.innerHTML = `
      <section class="inspector-section selected-summary">
        <h3>Turn ${escapeHtml(String(turn.number))} <span class="status-pill">${escapeHtml(turn.open ? "Open" : "Selected")}</span></h3>
        <p title="${escapeHtml(turn.title)}">${escapeHtml(turn.title)}</p>
        <div class="kv-list">
          ${kv("Mode", coordinationModeLabel(coordination.mode))}
          ${kv("Time", turn.wallTimeLabel || "-")}
          ${kv("Duration", turn.durationLabel || formatElapsed(Number(turn.durationMs) || 0))}
          ${kv("Events", turn.eventLabel || formatCompactNumber(turn.eventCount || 0))}
          ${turn.tokenLabel ? kv("Tokens", turn.tokenLabel) : ""}
          ${turn.toolCount ? kv("Tool calls", formatNumber(turn.toolCount)) : ""}
          ${turn.fileCount ? kv("File changes", formatNumber(turn.fileCount)) : ""}
          ${turn.subagentCount ? kv("Subagents", formatNumber(turn.subagentCount)) : ""}
        </div>
      </section>
      <section class="inspector-section">
        <h3>Coordination <span class="status-pill">${escapeHtml(coordinationModeLabel(coordination.mode))}</span></h3>
        <p>${escapeHtml(coordinationModeDetail(coordination.mode))}</p>
        <div class="coordination-flow">
          ${coordination.phases.map((phase) => `
            <div class="coordination-step">
              <span>${escapeHtml(phase.label)}</span>
              <strong>${escapeHtml(phase.value)}</strong>
              <em>${escapeHtml(phase.detail)}</em>
            </div>
          `).join("")}
        </div>
      </section>
      <section class="inspector-section">
        <h3>Selection</h3>
        <span class="muted">Click the selected turn card again to return to the thread overview. Click a timeline bar to inspect concrete evidence.</span>
      </section>
      <section class="inspector-section">
        <details>
          <summary>Thread Metadata</summary>
          <pre class="code-block">${escapeHtml(JSON.stringify((run && run.traceMeta) || {}, null, 2))}</pre>
        </details>
      </section>
    `;
  }

  function selectDiagnosticEvent(index) {
    const run = activeRun();
    if (!run || !Number.isFinite(index) || !run.events.some((event) => event._index === index)) return;
    state.selectedIndex = index;
    state.userSelectedRun = true;
    state.timelineView = "execution";
    state.tableOpen = true;
    let presetChanged = false;
    if (!panelVisibleForPreset("timelinePanel", state.viewPreset)) {
      state.viewPreset = "review";
      presetChanged = true;
      syncViewPresetControl();
    }
    saveViewState();
    render(presetChanged ? undefined : EVENT_DETAIL_PANELS);
    window.setTimeout(() => {
      const selected = (els.timelineGrid && els.timelineGrid.querySelector(`.span-bar[data-index="${index}"]`)) ||
        (els.eventTableBody && els.eventTableBody.querySelector(`tr[data-index="${index}"]`));
      if (selected) {
        selected.scrollIntoView({ block: "center", inline: "center", behavior: "smooth" });
        selected.focus({ preventScroll: true });
      } else if (els.timelinePanel) {
        els.timelinePanel.scrollIntoView({ block: "start", behavior: "smooth" });
      }
    }, 0);
  }

  function runDiagnosticsSection(run) {
    if (isRolloutSummaryMode(run)) return "";
    const row = comparisonRowForRun(run, state.activeRunId);
    const flags = row.flags || [];
    return `
      <section class="inspector-section run-diagnostics">
        <h3>Run Diagnostics (${flags.length})</h3>
        ${
          flags.length
            ? `<div class="diagnostic-list">${flags.map(diagnosticItem).join("")}</div>`
            : '<span class="muted">No performance flags for this run.</span>'
        }
      </section>
    `;
  }

  function diagnosticItem(flag) {
    return diagnosticItemHtml(flag);
  }

  function filteredEvents(run, options = {}) {
    return run.events.filter((event) => {
      const matchesStatus = state.status === "all" || (event._status || "event") === state.status;
      if (!matchesStatus) return false;
      const matchesQuery = !state.query || String(event._search || "").includes(state.query);
      if (!matchesQuery) return false;
      if (options.includeAgentFilter === false) return true;
      return applyTimelineAgentFilterToEvents([event], run).length > 0;
    });
  }

  function activeRun() {
    const runs = visibleRuns();
    return runs.find((run) => run.id === state.activeRunId) || runs[0] || null;
  }

  function currentStaleAfterMs() {
    return normalizeStaleAfterMs(state.staleAfterMs);
  }

  function normalizeStaleAfterMs(value) {
    const numeric = Number(value);
    const values = staleThresholdValues();
    return values.includes(numeric) ? numeric : thresholdValue("staleAfterMs", DEFAULT_STALE_AFTER_MS);
  }

  function thresholdConfig() {
    const value = state.viewerMeta && state.viewerMeta.thresholds;
    return value && typeof value === "object" && !Array.isArray(value) ? value : {};
  }

  function thresholdValue(key, fallback) {
    const value = Number(thresholdConfig()[key]);
    return Number.isFinite(value) && value > 0 ? value : fallback;
  }

  function staleThresholdValues() {
    const values = thresholdConfig().staleOptionsMs;
    const normalized = Array.isArray(values) ? values.map(Number).filter((value) => Number.isFinite(value) && value > 0) : [];
    return normalized.length ? normalized : DEFAULT_THRESHOLDS.staleOptionsMs.slice();
  }

  function syncStaleThresholdControl() {
    if (!els.staleThresholdControl) return;
    const values = staleThresholdValues();
    const existing = Array.from(els.staleThresholdControl.options || []).map((option) => Number(option.value));
    if (existing.length !== values.length || existing.some((value, index) => value !== values[index])) {
      els.staleThresholdControl.innerHTML = values
        .map((value) => `<option value="${escapeHtml(String(value))}">${escapeHtml(staleOptionLabel(value))}</option>`)
        .join("");
    }
    els.staleThresholdControl.value = String(currentStaleAfterMs());
  }

  function staleOptionLabel(ms) {
    const minutes = ms / 60000;
    return Number.isInteger(minutes) ? `Stale ${minutes}m` : `Stale ${formatElapsed(ms)}`;
  }

  function sessionLifecycle(events, lastEventMs, nowMs = Date.now(), staleAfterMs = DEFAULT_STALE_AFTER_MS) {
    const traceEvents = Array.isArray(events) ? events : [];
    if (!traceEvents.length) {
      return { state: "waiting", label: "Waiting", detail: "No events captured yet", ageMs: NaN };
    }
    const terminal = traceEvents.some(isTerminalRunEvent);
    const failed = traceEvents.some((event) => eventStatus(event) === "failed" || eventType(event) === "error");
    const hasTime = Number.isFinite(lastEventMs);
    const ageMs = hasTime ? Math.max(0, Number(nowMs || 0) - lastEventMs) : NaN;
    if (terminal) {
      return {
        state: "completed",
        label: "Completed",
        detail: hasTime ? `Finished at ${formatTimestamp(lastEventMs)}` : "Terminal event captured",
        ageMs,
      };
    }
    if (failed) {
      return {
        state: "failed",
        label: "Failed",
        detail: hasTime ? `Failure after ${formatAge(ageMs)} without completion` : "Failure event without completion",
        ageMs,
      };
    }
    if (!hasTime) {
      return { state: "waiting", label: "Waiting", detail: "No captured timestamps yet", ageMs: NaN };
    }
    if (ageMs > staleAfterMs) {
      return {
        state: "stale",
        label: "Stale",
        detail: `No update for ${formatAge(ageMs)}`,
        ageMs,
      };
    }
    return {
      state: "running",
      label: "Running",
      detail: ageMs < 2000 ? "Last update just now" : `Last update ${formatAge(ageMs)} ago`,
      ageMs,
    };
  }

  function codexSessionLifecycle(run, nowMs = Date.now(), staleAfterMs = DEFAULT_STALE_AFTER_MS) {
    const events = Array.isArray(run && run.events) ? run.events : [];
    const eventTimes = events.map((event) => event._time_ms).filter(Number.isFinite);
    const lastEventMs = Number.isFinite(run && run.lastEventMs)
      ? run.lastEventMs
      : eventTimes.length
        ? Math.max.apply(null, eventTimes)
        : NaN;
    if (!Number.isFinite(lastEventMs)) {
      return { state: "waiting", label: "Waiting", detail: "Desktop thread indexed without a usable timestamp", ageMs: NaN };
    }
    const ageMs = Math.max(0, Number(nowMs || 0) - lastEventMs);
    if (ageMs > staleAfterMs) {
      return {
        state: "stale",
        label: "Idle",
        detail: `Idle since ${formatTimestamp(lastEventMs)}`,
        ageMs,
      };
    }
    return {
      state: "running",
      label: "Active",
      detail: `Latest Desktop event ${formatAge(ageMs)} ago`,
      ageMs,
    };
  }

  function isTerminalRunEvent(event) {
    const type = eventType(event).toLowerCase();
    return type === "turn.completed" || type === "thread.completed" || type === "session.completed" || type === "response.completed";
  }

  function laneSummary(run) {
    const actors = Array.isArray(run.actors) ? run.actors : [];
    const subagentCount = subagentActors(run).length;
    const toolCount = actors.filter((actor) => actor && TOOL_ACTORS.has(actor)).length;
    const captureCount = linkedCaptures(run).length;
    const parts = [subagentCount > 0 ? `${subagentCount} ${plural(subagentCount, "subagent")}` : "main only"];
    if (toolCount > 0) {
      parts.push(`${toolCount} tool ${plural(toolCount, "lane")}`);
    }
    if (captureCount > 0) {
      parts.push(`${captureCount} ${plural(captureCount, "capture")}`);
    }
    return parts.join(" · ");
  }

  function delegationDetail(run) {
    const subagents = subagentActors(run);
    if (!subagents.length) {
      return "No subagents spawned";
    }
    return `${subagents.length} ${plural(subagents.length, "subagent")}: ${subagents.map(titleCase).join(", ")}`;
  }

  function subagentActors(run) {
    const actors = Array.isArray(run && run.actors) ? run.actors : [];
    const actorSubagents = actors.filter((actor) => actor && actor !== "main" && !TOOL_ACTORS.has(actor));
    if (actorSubagents.length) return actorSubagents;
    const meta = (run && run.traceMeta) || {};
    const childRollouts = Array.isArray(meta.childRollouts) ? meta.childRollouts : [];
    return childRollouts
      .map((child) => firstString(child && child.role, child && child.agentRole, child && child.nickname, "subagent"))
      .filter((actor) => actor && actor !== "main");
  }

  function linkedCaptures(run) {
    const meta = (run && run.traceMeta) || {};
    return Array.isArray(meta.linkedCaptures) ? meta.linkedCaptures : [];
  }

  function runtimeForActors(events, agentProfiles) {
    const profileMap = normalizeProfileMap(agentProfiles);
    const actors = Array.from(new Set(events.map((event) => event._actor).filter((actor) => actor && !TOOL_ACTORS.has(actor))));
    return actors.map((actor) => {
      const actorEvents = events.filter((event) => event._actor === actor);
      const traceRuntime = runtimeFromEvents(actorEvents);
      const profile = profileMap[actor.toLowerCase()] || {};
      const model = traceRuntime.model || profile.model || "";
      const reasoning = traceRuntime.reasoning || profile.reasoning || profile.model_reasoning_effort || "";
      const source = traceRuntime.source || profile.source || (model || reasoning ? "config" : "missing");
      return {
        actor,
        role: actor === "main" ? "codex" : "subagent",
        model,
        reasoning,
        usage: tokenUsage(actorEvents),
        source,
      };
    });
  }

  function normalizeProfileMap(agentProfiles) {
    const profileMap = {};
    Object.entries(agentProfiles || {}).forEach(([key, value]) => {
      if (!value || typeof value !== "object") return;
      const actor = String(value.name || key || "").toLowerCase();
      if (!actor) return;
      profileMap[actor] = {
        model: firstString(value.model, value.model_name),
        reasoning: firstString(value.reasoning, value.reasoning_effort, value.model_reasoning_effort),
        source: firstString(value.source) || "config",
      };
    });
    return profileMap;
  }

  function runtimeFromEvents(events) {
    for (let index = 0; index < events.length; index += 1) {
      const event = events[index];
      const item = getItem(event);
      const model = firstString(event.model, event.model_name, event.agent_model, event.codex_model, item.model, item.model_name, item.agent_model);
      const reasoning = firstString(
        event.reasoning,
        event.reasoning_effort,
        event.model_reasoning_effort,
        item.reasoning,
        item.reasoning_effort,
        item.model_reasoning_effort
      );
      if (model || reasoning) return { model, reasoning, source: "trace" };
    }
    return {};
  }

  function eventType(event) {
    return firstString(event.type, event.event, event.name) || "unknown";
  }

  function getItem(event) {
    return event.item && typeof event.item === "object" ? event.item : {};
  }

  function itemType(event) {
    return firstString(getItem(event).type) || "";
  }

  function eventStatus(event) {
    const item = getItem(event);
    const value = firstString(event.status, item.status);
    if (value) return value;
    const type = eventType(event);
    if (type.endsWith(".completed")) return "completed";
    if (type.endsWith(".started")) return "started";
    if (type.endsWith(".failed") || type === "error") return "failed";
    return "";
  }

  function actorForEvent(event) {
    const item = getItem(event);
    const value = firstString(
      event.agent,
      event.agent_name,
      event.subagent,
      event.subagent_type,
      event.thread_label,
      event.thread_name,
      item.agent,
      item.agent_name,
      item.subagent,
      item.subagent_type,
      item.thread_label
    );
    if (value) return value;
    const type = eventType(event).toLowerCase();
    const itype = itemType(event);
    if (itype === "collab_tool_call" && event._collab_actor) return event._collab_actor;
    if (type.includes("subagent")) return "subagent";
    if (itype === "command_execution") return "shell";
    if (itype === "mcp_tool_call" || itype === "tool_call") return "tool";
    if (itype === "web_search") return "web";
    if (itype === "file_change") return "files";
    return "main";
  }

  function labelForEvent(event) {
    const item = getItem(event);
    const type = eventType(event);
    const itype = itemType(event);
    if (itype === "collab_tool_call") {
      return `${type}: ${collabToolLabel(item.tool)} ${event._collab_actor || "subagent"}`;
    }
    if (itype === "command_execution") return `${type}: ${compact(item.command || "")}`;
    if (itype === "mcp_tool_call" || itype === "tool_call") return `${type}: ${item.tool_name || item.name || "tool"}`;
    if (itype === "agent_message") return `${type}: ${compact(item.text || "")}`;
    if (itype === "file_change") return `${type}: ${item.path || item.id || "file_change"}`;
    if (itype) return `${type}: ${itype} ${compact(item.id || item.name || item.text || "")}`.trim();
    if (type === "turn.completed" && event.usage) {
      return `${type}: ${event.usage.input_tokens || 0} in / ${event.usage.output_tokens || 0} out`;
    }
    if (type === "SubagentStart" || type === "SubagentStop") return `${type}: ${actorForEvent(event)}`;
    return type;
  }

  function displayEventName(event) {
    const type = event._event_type || eventType(event);
    const itype = event._item_type || itemType(event);
    if (type === "SubagentStart") return "Agent started";
    if (type === "SubagentStop") return "Agent stopped";
    if (type === "turn.started") return "Turn started";
    if (type === "turn.completed") return "Turn complete";
    if (type === "thread.started") return "Thread opened";
    if (type === "parse_error") return "Parse issue";
    if (itype === "collab_tool_call") {
      return collabToolLabel(getItem(event).tool);
    }
    if (type === "item.started" && itype === "command_execution") return "Command started";
    if (type === "item.completed" && itype === "command_execution") return "Command done";
    if (type === "item.completed" && itype === "file_change") return "File changed";
    if (type === "item.completed" && itype === "agent_message") return "Agent note";
    if (type === "item.completed" && itype === "plan_update") return "Plan update";
    if (itype) return titleCase(itype);
    return type;
  }

  function timelineEventName(event) {
    const name = displayEventName(event);
    const shortNames = {
      "Thread opened": "Open",
      "Turn started": "Turn",
      "Turn complete": "Done",
      "Plan update": "Plan",
      "Agent started": "Start",
      "Agent stopped": "Stop",
      "Command started": "Run",
      "Command done": "OK",
      "File changed": "File",
      "Agent note": "Note",
      "Agent spawn": "Spawn",
      "Agent wait": "Wait",
      "Agent close": "Close",
    };
    return shortNames[name] || compact(name, 18);
  }

  function humanDetail(event, maxLength = 110) {
    const item = getItem(event);
    const itype = event._item_type || itemType(event);
    const type = event._event_type || eventType(event);
    if (itype === "command_execution") return compact(item.command || "Command execution", maxLength);
    if (itype === "file_change") return compact(item.path || item.id || "File changed", maxLength);
    if (itype === "agent_message") return compact(item.text || "Agent message", maxLength);
    if (itype === "plan_update") return compact(item.text || item.id || "Plan update", maxLength);
    if (itype === "collab_tool_call") return `${collabToolLabel(item.tool)} · ${titleCase(event._collab_actor || "subagent")}`;
    if (type === "turn.completed" && event.usage) {
      return `${formatCompactNumber(event.usage.input_tokens || 0)} input · ${formatCompactNumber(event.usage.output_tokens || 0)} output`;
    }
    if (type === "SubagentStart" || type === "SubagentStop") return actorForEvent(event);
    return compact(labelForEvent(event), maxLength);
  }

  function displayStatus(status) {
    if (!status) return "Event";
    if (status === "in_progress") return "Running";
    return titleCase(status);
  }

  function traceQualityLabel(status) {
    if (status === "ok") return "Clean trace";
    if (status === "warning") return "Parser warning";
    if (status === "failed") return "Review flagged events";
    return "Trace state unknown";
  }

  function lifecycleClass(lifecycle) {
    const state = typeof lifecycle === "string" ? lifecycle : (lifecycle && lifecycle.state) || "unknown";
    if (state === "completed") return "completed";
    if (state === "running") return "running";
    if (state === "stale") return "stale";
    if (state === "failed") return "failed";
    return "waiting";
  }

  function lifecycleMetricLabel(lifecycle) {
    const state = (lifecycle && lifecycle.state) || "unknown";
    if (state === "completed") return "Complete";
    return (lifecycle && lifecycle.label) || "Unknown";
  }

  function displayEvidenceType(type) {
    if (type === "command_execution") return "Command";
    if (type === "file_change") return "File diff";
    if (type === "agent_message") return "Agent note";
    return titleCase(type || "Evidence");
  }

  function tokenUsage(events) {
    const totals = {};
    events.forEach((event) => {
      if (!event.usage || typeof event.usage !== "object") return;
      Object.entries(event.usage).forEach(([key, value]) => {
        if (Number.isFinite(value)) totals[key] = (totals[key] || 0) + value;
      });
    });
    return totals;
  }

  function usageTelemetry(events, usage, lifecycle) {
    const total = totalTokens(usage || {});
    const aggregation = "sum_usage_objects";
    const usageEvents = (Array.isArray(events) ? events : []).filter((event) => event.usage && typeof event.usage === "object" && totalTokens(event.usage) > 0);
    const lifecycleState = (lifecycle && lifecycle.state) || "unknown";
    const active = lifecycleState === "running" || lifecycleState === "stale" || lifecycleState === "waiting";
    if (total > 0) {
      const label = active ? "Latest reported" : "Reported";
      const detail = usageEvents.length
        ? `${usageEvents.length} ${plural(usageEvents.length, "usage event")} captured`
        : "Usage object captured";
      return {
        state: active ? "partial" : "reported",
        label,
        valueLabel: formatCompactNumber(total),
        detail: active ? `${detail}; active run may change` : detail,
        title: `${formatNumber(total)} total tokens · ${label.toLowerCase()}`,
        hasUsage: true,
        totalTokens: total,
        usageEventCount: usageEvents.length,
        aggregation,
      };
    }
    if (active) {
      return {
        state: "pending",
        label: "Pending",
        valueLabel: "Pending",
        detail: "Codex usually reports usage when a turn completes",
        title: "No usage object has appeared in this live trace yet.",
        hasUsage: false,
        totalTokens: 0,
        usageEventCount: 0,
        aggregation,
      };
    }
    return {
      state: "missing",
      label: "Unreported",
      valueLabel: "Unreported",
      detail: "No usage object found in this trace",
      title: "This trace finished without a token usage object.",
      hasUsage: false,
      totalTokens: 0,
      usageEventCount: 0,
      aggregation,
    };
  }

  function verificationEvidence(events) {
    return events
      .filter((event) => {
        const itype = event._item_type || itemType(event);
        const status = event._status || eventStatus(event);
        return status === "completed" && (itype === "command_execution" || itype === "file_change" || itype === "agent_message");
      })
      .slice(-6)
      .map((event) => ({
        type: event._item_type || itemType(event) || event._event_type,
        source: event._actor || actorForEvent(event),
        status: "Completed",
        detail: event._detail || labelForEvent(event),
      }));
  }

  function evidenceItem(item) {
    return evidenceItemHtml(item);
  }

  function kv(label, value) {
    return kvHtml(label, value);
  }

  function countBy(values) {
    return values.reduce((acc, value) => {
      const key = value || "unknown";
      acc[key] = (acc[key] || 0) + 1;
      return acc;
    }, {});
  }

  function countWhere(values, predicate) {
    return values.reduce((count, value) => count + (predicate(value) ? 1 : 0), 0);
  }

  function totalTokens(usage) {
    return (usage.input_tokens || 0) + (usage.output_tokens || 0);
  }

  function runtimeTokenSummary(runtime, run) {
    const usage = (runtime && runtime.usage) || {};
    const total = totalTokens(usage);
    if (!total) return "Tokens unreported";
    if (runtime && runtime.actor === "main" && subagentActors(run).length > 0) {
      return `Trace total ${formatCompactNumber(total)}`;
    }
    return `Tokens ${formatCompactNumber(total)}`;
  }

  function runtimeTokenDetail(runtime, run) {
    const usage = (runtime && runtime.usage) || {};
    const total = totalTokens(usage);
    if (!total) {
      const usageStatus = run && run.usageTelemetry;
      if (usageStatus && usageStatus.state === "pending") return "Pending until usage event";
      if (usageStatus && usageStatus.state === "missing") return "No usage in trace";
      return "No per-agent usage event";
    }
    if (runtime && runtime.actor === "main" && subagentActors(run).length > 0) {
      return "Trace total; not split by agent";
    }
    return `In ${formatCompactNumber(usage.input_tokens || 0)} · Out ${formatCompactNumber(usage.output_tokens || 0)}`;
  }

  function runtimeTokenTitle(runtime, run) {
    const usage = (runtime && runtime.usage) || {};
    const total = totalTokens(usage);
    if (!total) {
      const usageStatus = run && run.usageTelemetry;
      if (usageStatus && usageStatus.state === "pending") return "No token usage object has appeared yet; live traces usually report usage at turn completion.";
      if (usageStatus && usageStatus.state === "missing") return "This trace has no token usage object.";
      return "No per-agent usage event found in this trace.";
    }
    const cached = usage.cached_input_tokens || 0;
    const reasoning = usage.reasoning_output_tokens || 0;
    const parts = [
      `${formatNumber(total)} total tokens`,
      `${formatNumber(usage.input_tokens || 0)} input`,
      `${formatNumber(usage.output_tokens || 0)} output`,
      cached ? `${formatNumber(cached)} cached input` : "",
      reasoning ? `${formatNumber(reasoning)} reasoning output` : "",
    ];
    if (runtime && runtime.actor === "main" && subagentActors(run).length > 0) {
      parts.push("reported as trace total; no per-agent split");
    }
    return parts
      .filter(Boolean)
      .join(" · ");
  }

  function percent(value, total) {
    if (!total) return "0%";
    return `${Math.round((value / total) * 1000) / 10}%`;
  }

  function clamp(value, min, max) {
    return Math.min(Math.max(value, min), max);
  }

  function titleCase(value) {
    return String(value)
      .replace(/[-_]/g, " ")
      .replace(/\b\w/g, (char) => char.toUpperCase());
  }

  function friendlyName(value) {
    const text = String(value || "session")
      .replace(/\.[^.]+$/, "")
      .replace(/[-_]+/g, " ")
      .replace(/\s+/g, " ")
      .trim();
    return titleCase(text || "session");
  }

  function firstString() {
    for (let index = 0; index < arguments.length; index += 1) {
      const value = arguments[index];
      if (typeof value === "string" && value.trim()) return value.trim();
    }
    return "";
  }

  function compact(value, maxLength = 88) {
    const text = String(value || "").replace(/\s+/g, " ").trim();
    if (text.length <= maxLength) return text;
    return text.slice(0, maxLength - 1).trim() + "...";
  }

  function middleEllipsis(value, maxLength = 56) {
    const text = String(value || "").replace(/\s+/g, " ").trim();
    if (!text || text.length <= maxLength) return text;
    const keep = Math.max(8, maxLength - 3);
    const head = Math.ceil(keep * 0.55);
    const tail = keep - head;
    return `${text.slice(0, head).trim()}...${text.slice(text.length - tail).trim()}`;
  }

  function formatNumber(value) {
    return Number(value || 0).toLocaleString("en-US");
  }

  function formatCompactNumber(value) {
    const number = Number(value || 0);
    const abs = Math.abs(number);
    if (abs >= 1000000000) return trimFixed(number / 1000000000) + "B";
    if (abs >= 1000000) return trimFixed(number / 1000000) + "M";
    if (abs >= 1000) return trimFixed(number / 1000) + "K";
    return formatNumber(number);
  }

  function formatElapsed(ms) {
    const totalSeconds = Math.max(0, Math.round(Number(ms || 0) / 1000));
    const hours = Math.floor(totalSeconds / 3600);
    const minutes = Math.floor((totalSeconds % 3600) / 60);
    const seconds = totalSeconds % 60;
    if (hours) return `${hours}:${pad2(minutes)}:${pad2(seconds)}`;
    return `${pad2(minutes)}:${pad2(seconds)}`;
  }

  function formatTimestamp(ms) {
    if (!Number.isFinite(ms)) return "-";
    return new Date(ms).toLocaleString([], {
      month: "short",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  }

  function formatTimeOnly(ms) {
    if (!Number.isFinite(ms)) return "-";
    return new Date(ms).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function formatTimelineWallTime(ms) {
    return formatTimeOnly(ms);
  }

  function formatTimelineWallDateTime(ms) {
    if (!Number.isFinite(ms)) return "-";
    return new Date(ms).toLocaleString([], {
      month: "short",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function shortIsoTimeLabel(value) {
    const text = firstString(value);
    const match = text.match(/T(\d{2}:\d{2})/);
    return match ? match[1] : "";
  }

  function formatAge(ms) {
    if (!Number.isFinite(ms)) return "unknown age";
    const seconds = Math.max(0, Math.round(ms / 1000));
    if (seconds < 2) return "just now";
    if (seconds < 60) return `${seconds}s`;
    const minutes = Math.round(seconds / 60);
    if (minutes < 60) return `${minutes}m`;
    const hours = Math.round(minutes / 60);
    if (hours < 24) return `${hours}h`;
    const days = Math.round(hours / 24);
    return `${days}d`;
  }

  function pad2(value) {
    return String(value).padStart(2, "0");
  }

  function trimFixed(value) {
    const rounded = Math.abs(value) < 10 ? value.toFixed(1) : value.toFixed(0);
    return rounded.replace(/\.0$/, "");
  }

  function plural(count, noun) {
    return count === 1 ? noun : noun + "s";
  }

  function stripPrivateFields(event) {
    const copy = {};
    Object.entries(event).forEach(([key, value]) => {
      if (!key.startsWith("_")) copy[key] = value;
    });
    return copy;
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  window.TraceViewer = { parseJsonl, normalizeEvents, summarizeRun, summarizePerformance, summarizeDelegation, summarizeSessionComparison, summarizeDelegationFit, comparisonExportPayload, trendReportFromPayload, sessionLifecycle, codexSessionLifecycle, lifecycleCounts, attentionTitle, usageTelemetry, panelVisibleForPreset, normalizeViewPreset, normalizeTimelineView, normalizeTimelineAgentFilter, assignLanes, timelineSpanBars, layoutSpanBarsForLane, clusterTimelineEvents, rebaseTimelineEventsForWindow, desktopTurnSummaries, desktopTurnActivitySpanBars, selectedTurnSemanticTimelineItems, fileActivitySummary, labelForEvent, actorForEvent, extractTimeMs, friendlyName, markdownForRun, projectFromTraceMeta, projectNameForRun, projectVisibilityRows, projectFilteredRuns, runPromptSummary, runSubtitleFromMeta, runUsageLabels, runGroupSourceSummary, shouldShowRunSourceBadges, runGroupHeadingHtml, runCardInnerHtml, timelineDetailEmptyHtml, generatedFreshnessLabel, shortThreadId, eventCountForDisplay, isRolloutSummaryMode, timelineAgentType, timelineAgentClass, spanAgentClass, timelineBandSizeClass, timelineLegendItemsForEvents, timelineLegendItemsForSpanSummary, selectedTurnRuntimeAgentTypes, inferCoordinationModeFromSignals, coordinationSummaryForTurn, coordinationModeLabel, coordinationModeDetail, dirtyPanelSet, liveIndexRenderPanels, shouldFollowLiveReading, shouldDeferLiveReadingRefresh, latestTurnForRun, prunePendingLiveUpdates, pendingLiveUpdateCountForCurrentView, turnKey, reconcileSelectedTurnSelection, cachedTurnEvents, turnStreamLastLine, mergeTurnStreamEvents, handleTurnStreamEvents, handleTurnStreamSummary, syncActiveTurnStream, loadSelectedTurnDetails, maybeLoadSelectedTurnDetails, timelineRunForDisplay, __testState: state };
  document.addEventListener("DOMContentLoaded", init);
})();
