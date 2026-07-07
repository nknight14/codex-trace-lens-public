(function () {
  "use strict";

  function createInitialState(defaultStaleAfterMs) {
    return {
      runs: [],
      activeRunId: "",
      selectedIndex: -1,
      selectedTurnKey: "",
      timelineAgentFilter: "all",
      query: "",
      status: "all",
      density: "comfortable",
      timelineView: "execution",
      tableOpen: false,
      comparisonSort: { field: "duration", direction: "desc" },
      comparisonFilter: "all",
      staleAfterMs: defaultStaleAfterMs,
      viewPreset: "review",
      trendReports: [],
      viewerMeta: {},
      liveChecking: false,
      liveFallbackTimer: 0,
      liveStatusMode: "ready",
      liveStatusClockTimer: 0,
      liveSource: null,
      turnStreamSource: null,
      turnStreamRunId: "",
      turnStreamKey: "",
      turnStreamCacheKey: "",
      turnStreamLastLine: 0,
      turnStreamRenderQueued: false,
      pendingLiveRunIds: new Set(),
      userSelectedRun: false,
      apiLoading: false,
      pendingApiRefresh: false,
      pendingApiRefreshForceReading: false,
      loadingRunIds: new Set(),
      agentProfiles: {},
      deepLinkRunId: "",
      workspaceScrollTop: 0,
      runListScrollTop: 0,
      scrollRestored: false,
      scrollSaveTimer: 0,
      hiddenProjects: new Set(),
    };
  }

  window.TraceViewerState = Object.assign({}, window.TraceViewerState, {
    createInitialState,
  });
})();
