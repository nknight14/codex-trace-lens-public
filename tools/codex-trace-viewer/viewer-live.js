(function () {
  "use strict";

  function apiIndexAvailable(meta, locationLike) {
    return Boolean(meta && meta.live && meta.runsEndpoint && (!locationLike || locationLike.protocol !== "file:"));
  }

  function endpointUrl(endpoint, href) {
    return new URL(endpoint, href).toString();
  }

  function pendingLiveUpdateCountForCurrentView(activeRunId, pendingLiveRunIds) {
    return activeRunId && pendingLiveRunIds && pendingLiveRunIds.has(activeRunId) ? 1 : 0;
  }

  function statusTitle(version, parser, generatedAt, assetHash) {
    const parts = [`Viewer v${version}`, `Parser ${parser}`];
    if (generatedAt) parts.push(`Generated ${generatedAt}`);
    if (assetHash) parts.push(`Assets ${assetHash}`);
    return parts.join(" · ");
  }

  function generatedFreshnessLabel(value, nowMs = Date.now()) {
    if (!value) return "";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "";
    const seconds = Math.max(0, Math.round((Number(nowMs) - date.getTime()) / 1000));
    if (seconds < 5) return "synced just now";
    if (seconds < 60) return `synced ${seconds}s ago`;
    const minutes = Math.round(seconds / 60);
    if (minutes < 60) return `synced ${minutes}m ago`;
    const hours = Math.round(minutes / 60);
    if (hours < 24) return `synced ${hours}h ago`;
    const days = Math.round(hours / 24);
    return `synced ${days}d ago`;
  }

  window.TraceViewerLive = {
    apiIndexAvailable,
    endpointUrl,
    pendingLiveUpdateCountForCurrentView,
    statusTitle,
    generatedFreshnessLabel,
  };
})();
