(function () {
  "use strict";

  function createSelectors(config) {
    const viewPresetHiddenPanels = config.viewPresetHiddenPanels || {};
    const timelineAgentTypes = config.timelineAgentTypes || [];
    const liveIndexPanels = config.liveIndexPanels;

    function liveIndexRenderPanels(previousActiveId, nextActiveId) {
      return previousActiveId && previousActiveId === nextActiveId ? liveIndexPanels : undefined;
    }

    function normalizeViewPreset(value) {
      const text = String(value || "").toLowerCase();
      return Object.prototype.hasOwnProperty.call(viewPresetHiddenPanels, text) ? text : "review";
    }

    function normalizeTimelineView(value) {
      return "execution";
    }

    function normalizeTimelineAgentFilter(value) {
      const text = String(value || "").toLowerCase();
      return text === "all" || timelineAgentTypes.includes(text) ? text : "all";
    }

    function panelVisibleForPreset(panelId, preset) {
      const hidden = viewPresetHiddenPanels[normalizeViewPreset(preset)] || [];
      return !hidden.includes(panelId);
    }

    return {
      liveIndexRenderPanels,
      normalizeViewPreset,
      normalizeTimelineView,
      normalizeTimelineAgentFilter,
      panelVisibleForPreset,
    };
  }

  window.TraceViewerSelectors = Object.assign({}, window.TraceViewerSelectors, {
    createSelectors,
  });
})();
