(function () {
  "use strict";

  function createTimelineHelpers(config) {
    const options = config || {};
    const axisPositions = Array.isArray(options.axisPositions) && options.axisPositions.length ? options.axisPositions : [10, 30, 50, 70, 90];
    const clusterMinEvents = Number(options.timelineClusterMinEvents || 24);
    const defaultClusterGap = Number(options.timelineClusterGap || 0.018);
    const clamp = options.clamp || ((value, min, max) => Math.min(max, Math.max(min, Number(value || 0))));
    const desktopTurnActivityCategory = options.desktopTurnActivityCategory || (() => "model");

    function desktopTurnDetailGapMs(category, durationMs) {
      const duration = Math.max(1, Number(durationMs || 0));
      if (category === "model") return Math.max(25000, Math.min(90000, duration * 0.08));
      if (category === "tool") return Math.max(45000, Math.min(150000, duration * 0.12));
      if (category === "file") return Math.max(45000, Math.min(180000, duration * 0.16));
      return Math.max(8000, Math.min(60000, duration * 0.08));
    }

    function desktopTurnDetailMaxGroupMs(category, durationMs) {
      const duration = Math.max(1, Number(durationMs || 0));
      if (category === "model") return Math.max(90000, Math.min(5 * 60 * 1000, duration * 0.18));
      if (category === "tool") return Math.max(90000, Math.min(5 * 60 * 1000, duration * 0.18));
      if (category === "file") return Math.max(120000, Math.min(8 * 60 * 1000, duration * 0.32));
      return duration;
    }

    function spanDensityClass(bar) {
      const level = Number(bar && bar.densityLevel);
      return Number.isFinite(level) && level > 0 ? `density-${Math.max(1, Math.min(5, Math.round(level)))}` : "";
    }

    function timelineEventClusterMaxGapMs(event, eventCount) {
      const category = desktopTurnActivityCategory(event);
      const count = Number(eventCount || 0);
      if (category === "file") return count >= 200 ? 180000 : 90000;
      if (category === "tool") return count >= 200 ? 90000 : 45000;
      if (category === "subagent") return 30000;
      return 12000;
    }

    function timelineClusterGap(eventCount, turnScoped = false) {
      const count = Number(eventCount || 0);
      if (turnScoped) {
        if (count >= 250) return 0.012;
        if (count >= 80) return 0.016;
        if (count >= clusterMinEvents) return 0.02;
        return defaultClusterGap;
      }
      if (count >= 5000) return 0.08;
      if (count >= 1000) return 0.07;
      if (count >= 250) return 0.06;
      if (count >= 80) return 0.055;
      if (count >= clusterMinEvents) return 0.04;
      return defaultClusterGap;
    }

    function timelineBandSizeClass(width) {
      const value = Number(width || 0);
      if (value < 4.5) return "dot-like";
      if (value < 8) return "narrow";
      if (value < 14) return "compact-band";
      return "";
    }

    function spanWidthClass(bar) {
      const width = Number(bar && bar.width);
      if (!Number.isFinite(width)) return "";
      if (width < 2.8) return "dot-like";
      if (width < 6) return "narrow";
      if (width < 11) return "compact-band";
      return "";
    }

    function axisPositionForRatio(ratio) {
      return axisPositions[0] + clamp(ratio, 0, 1) * (axisPositions[axisPositions.length - 1] - axisPositions[0]);
    }

    return {
      desktopTurnDetailGapMs,
      desktopTurnDetailMaxGroupMs,
      spanDensityClass,
      timelineEventClusterMaxGapMs,
      timelineClusterGap,
      timelineBandSizeClass,
      spanWidthClass,
      axisPositionForRatio,
    };
  }

  window.TraceViewerTimeline = Object.assign({}, window.TraceViewerTimeline, {
    createTimelineHelpers,
  });
})();
