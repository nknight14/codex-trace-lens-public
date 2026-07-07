(function () {
  "use strict";

  function defaultEscapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function createRenderHelpers(deps) {
    const escapeHtml = deps.escapeHtml || defaultEscapeHtml;
    const formatCompactNumber = deps.formatCompactNumber || ((value) => String(value == null ? "" : value));
    const formatNumber = deps.formatNumber || formatCompactNumber;
    const sourceKindLabel = deps.sourceKindLabel || (() => "");
    const runGroupSourceSummary = deps.runGroupSourceSummary || (() => "");
    const sessionLifecycle = deps.sessionLifecycle || (() => ({ label: "Unknown", detail: "" }));
    const runCardEventSummary = deps.runCardEventSummary || (() => "0 events");
    const runUsageLabels = deps.runUsageLabels || (() => ({ showTokenRow: false }));
    const runSubtitleFromMeta = deps.runSubtitleFromMeta || (() => "");
    const runPromptSummary = deps.runPromptSummary || (() => "");
    const lifecycleClass = deps.lifecycleClass || (() => "");
    const laneSummary = deps.laneSummary || (() => "");
    const eventCountForDisplay = deps.eventCountForDisplay || (() => 0);
    const agentThemeStyle = deps.agentThemeStyle || (() => "");
    const displayEventName = deps.displayEventName || (() => "");
    const displayStatus = deps.displayStatus || ((value) => String(value || ""));
    const humanDetail = deps.humanDetail || (() => "");
    const percent = deps.percent || (() => "");
    const compact = deps.compact || ((value) => String(value == null ? "" : value));
    const displayEvidenceType = deps.displayEvidenceType || ((value) => String(value || ""));
    const formatElapsed = deps.formatElapsed || ((value) => String(value || ""));
    const formatTimestamp = deps.formatTimestamp || ((value) => String(value || ""));
    const formatTimelineWallTime = deps.formatTimelineWallTime || formatTimestamp;
    const formatTimelineWallDateTime = deps.formatTimelineWallDateTime || formatTimelineWallTime;
    const isCodexSessionRun = deps.isCodexSessionRun || (() => false);
    const timelineEventName = deps.timelineEventName || displayEventName;
    const titleCase = deps.titleCase || ((value) => String(value || ""));
    const plural = deps.plural || ((count, noun) => (Number(count) === 1 ? noun : `${noun}s`));
    const agentTypeDisplayName = deps.agentTypeDisplayName || ((value) => titleCase(value));

    function comparisonFlagChips(flags) {
      if (!Array.isArray(flags) || !flags.length) return "";
      return `
        <span class="comparison-flags" aria-label="Performance flags">
          ${flags.map((flag) => `<span class="comparison-flag ${escapeHtml(flag.severity || "info")}" title="${escapeHtml(flag.evidence || flag.code)}">${escapeHtml(flag.label)}</span>`).join("")}
        </span>
      `;
    }

    function comparisonHeaderButton(field, label, sort) {
      const active = sort.field === field;
      const direction = active ? sort.direction : "none";
      const marker = active ? (sort.direction === "asc" ? "↑" : "↓") : "";
      return `
        <span>
          <button class="comparison-sort${active ? " active" : ""}" type="button" data-sort-field="${escapeHtml(field)}" data-sort-direction="${escapeHtml(direction)}" aria-pressed="${active ? "true" : "false"}" title="Sort by ${escapeHtml(label)}">
            ${escapeHtml(label)}
            <span class="sort-marker" aria-hidden="true">${escapeHtml(marker)}</span>
          </button>
        </span>
      `;
    }

    function runGroupHeadingHtml(group) {
      const sourceSummary = runGroupSourceSummary(group && group.runs);
      return `
        <span>${escapeHtml((group && group.project) || "Unknown")}</span>
        <span class="run-group-meta">
          ${sourceSummary ? `<span>${escapeHtml(sourceSummary)}</span>` : ""}
          <strong>${formatNumber(((group && group.runs) || []).length)}</strong>
        </span>
      `;
    }

    function runCardInnerHtml(run, showSourceBadges) {
      const lifecycle = run.lifecycle || sessionLifecycle(run.events || [], run.lastEventMs);
      const eventCount = Number(run.eventCount || (run.events || []).length || 0);
      const eventSummary = runCardEventSummary(run, eventCount);
      const usageLabels = runUsageLabels(run);
      const sourceKind = sourceKindLabel(run);
      const subtitle = run.subtitle || runSubtitleFromMeta(run) || runPromptSummary(run);
      return `
        <div class="run-title">
          <span class="status-dot ${run.status === "warning" ? "warning" : run.status === "failed" ? "failed" : ""}"></span>
          <span class="run-label" title="${escapeHtml(run.label)}">${escapeHtml(run.label)}</span>
        </div>
        <div class="run-badges">
          ${showSourceBadges ? `<span class="run-source">${escapeHtml(sourceKind)}</span>` : ""}
          <span class="run-lifecycle ${lifecycleClass(lifecycle)}" title="${escapeHtml(lifecycle.detail)}">${escapeHtml(lifecycle.label)}</span>
        </div>
        ${subtitle ? `<div class="run-prompt" title="${escapeHtml(subtitle)}">${escapeHtml(subtitle)}</div>` : ""}
        <div class="run-meta">
          <span>${escapeHtml(eventSummary)} · ${laneSummary(run)}</span>
        </div>
        ${usageLabels.showTokenRow ? `<div class="run-token-row">
          <span><strong title="${escapeHtml(usageLabels.tokenTitle)}">${escapeHtml(usageLabels.tokenLabel)}</strong> tok</span>
          <span>In <strong>${escapeHtml(usageLabels.inputLabel)}</strong></span>
          <span>Out <strong>${escapeHtml(usageLabels.outputLabel)}</strong></span>
        </div>` : ""}
      `;
    }

    function timelineDetailEmptyHtml(run, indexedEvents) {
      const count = Number(indexedEvents || eventCountForDisplay(run) || 0);
      return `
        <div class="empty-state timeline-load-state">
          <div>
            <strong>Timeline not loaded</strong>
            <span>Select a turn to load its events, or load the full event replay manually.</span>
          </div>
          <button class="control-button subtle" type="button" data-action="load-timeline-detail">${run && run._detailsLoading ? "Loading detail..." : `Load raw event detail (${formatCompactNumber(count)})`}</button>
        </div>
      `;
    }

    function performanceColumnHtml(title, rows, emptyText) {
      const body = (Array.isArray(rows) && rows.length)
        ? rows
            .map(
              (row) => `
                <div class="performance-row">
                  <strong title="${escapeHtml(row.label)}">${escapeHtml(row.label)}</strong>
                  <span class="performance-value">${escapeHtml(row.value)}</span>
                  <span class="performance-detail" title="${escapeHtml(row.detail)}">${escapeHtml(row.detail)}</span>
                </div>
              `
            )
            .join("")
        : `<div class="performance-empty">${escapeHtml(emptyText)}</div>`;
      return `
        <div class="performance-column">
          <h3>${escapeHtml(title)}</h3>
          ${body}
        </div>
      `;
    }

    function timelineLegendHtml(items, active) {
      return (Array.isArray(items) ? items : [])
        .map((item) => {
          const selected = active === item.type;
          const classType = item.classType || item.type;
          const agentClass = classType === "all" ? "agent-all" : `agent-${classType}`;
          const label = `${item.label}: ${formatNumber(item.count)}`;
          return `
            <button class="timeline-legend-chip ${agentClass}${selected ? " active" : ""}" style="${agentThemeStyle(classType)}" type="button" data-agent-filter="${escapeHtml(item.type)}" aria-pressed="${selected ? "true" : "false"}" title="${escapeHtml(label)}">
              <span class="legend-swatch" aria-hidden="true"></span>
              <strong>${escapeHtml(item.label)}</strong>
              <span>${escapeHtml(formatCompactNumber(item.count))}</span>
              ${item.providerBadge ? `<em>${escapeHtml(item.providerBadge)}</em>` : ""}
            </button>
          `;
        })
        .join("");
    }

    function distributionGridHtml(rows, totalEvents, palette) {
      const total = totalEvents || 1;
      const colors = Array.isArray(palette) && palette.length ? palette : ["#94a3b8"];
      const distribution = (Array.isArray(rows) ? rows : [])
        .slice(0, 6)
        .map(([name, count], index) => {
          const color = colors[index % colors.length];
          return `
            <div class="dist-row">
              <span class="dist-color" style="background:${color};"></span>
              <span class="dist-name" title="${escapeHtml(name)}">${escapeHtml(name)}</span>
              <span class="dist-bar"><span style="width:${Math.max(6, (count / total) * 100)}%;background:${color};"></span></span>
              <span class="mono">${escapeHtml(count)}</span>
              <span class="muted">${escapeHtml(percent(count, total))}</span>
            </div>
          `;
        })
        .join("");
      return `${distribution}<div class="dist-total"><span>Total Events</span><strong>${escapeHtml(totalEvents)}</strong></div>`;
    }

    function eventTableRowsHtml(events, selectedIndex, totalCount) {
      const rows = Array.isArray(events) ? events : [];
      const body = rows
        .map((event, visibleIndex) => {
          return `
            <tr data-index="${escapeHtml(event._index)}" class="${event._index === selectedIndex ? "selected-row" : ""}">
              <td>${visibleIndex + 1}</td>
              <td>${escapeHtml(event._actor)}</td>
              <td>${escapeHtml(displayEventName(event))}</td>
              <td>${escapeHtml(displayStatus(event._status || "event"))}</td>
              <td title="${escapeHtml(event._detail)}">${escapeHtml(humanDetail(event, 100))}</td>
            </tr>
          `;
        })
        .join("");
      const truncatedRows = Number(totalCount || 0) - rows.length;
      return body + (truncatedRows > 0 ? `<tr class="table-truncation"><td colspan="5">Showing first ${formatNumber(rows.length)} of ${formatNumber(totalCount)} filtered events. Narrow the search to inspect older rows.</td></tr>` : "");
    }

    function diagnosticItemHtml(flag) {
      return `
        <article class="diagnostic-item ${escapeHtml(flag.severity || "info")}">
          <strong>${escapeHtml(flag.label)}</strong>
          <span>${escapeHtml(flag.evidence || flag.code)}</span>
          ${Number.isFinite(flag.targetIndex) ? `<button class="diagnostic-jump" type="button" data-index="${escapeHtml(String(flag.targetIndex))}">Show Event</button>` : ""}
        </article>
      `;
    }

    function evidenceItemHtml(item) {
      return `
        <div class="evidence-item">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12l4 4L19 6" /></svg>
          <div><strong>${escapeHtml(displayEvidenceType(item.type))}</strong><br /><span class="muted" title="${escapeHtml(item.detail)}">${escapeHtml(compact(item.detail, 72))}</span></div>
          <span class="status-pill">${escapeHtml(item.status)}</span>
        </div>
      `;
    }

    function kvHtml(label, value) {
      return `<div class="kv-row"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`;
    }

    function metricCardsHtml(metrics) {
      return (Array.isArray(metrics) ? metrics : [])
        .map((metric) => {
          const numeric = Number.isFinite(metric.value);
          const displayValue = metric.display || (numeric ? formatCompactNumber(metric.value) : String(metric.value));
          const title = metric.title || (numeric ? formatNumber(metric.value) : String(metric.value));
          const compactValue = !numeric && displayValue.length > 6;
          return `
            <article class="metric-card${compactValue ? " compact-value" : ""}">
              <div class="metric-label">${escapeHtml(metric.label)}</div>
              <div class="metric-value" title="${escapeHtml(title)}">${escapeHtml(displayValue)}</div>
              <div class="metric-detail">${escapeHtml(metric.detail)}</div>
            </article>
          `;
        })
        .join("");
    }

    function rolloutSummaryHtml(summary) {
      const data = summary || {};
      return `
        <div class="rollout-summary-copy">
          <strong>Desktop rollout summary</strong>
          <span>${escapeHtml(data.summaryHint || "")}</span>
        </div>
        <div class="rollout-summary-actions">
          <span class="summary-chip muted" title="${escapeHtml(data.summaryOnlyReason || "")}">${data.canLoadDetail ? `${formatCompactNumber(data.indexedEvents || 0)} indexed events` : "Summary only"}</span>
        </div>
      `;
    }

    function sessionContextHtml(rows) {
      const body = (Array.isArray(rows) ? rows : [])
        .map(
          (row) => `
            <div class="context-row">
              <span>${escapeHtml(row.label)}</span>
              <strong class="${escapeHtml(row.className || "")}" title="${escapeHtml(row.title || row.value)}">${escapeHtml(row.value)}</strong>
            </div>
          `
        )
        .join("");
      return `
        <div class="session-context-heading">
          <h2>Thread Context</h2>
          <span>Desktop thread metadata from rollout index</span>
        </div>
        <div class="session-context-grid">
          ${body}
        </div>
      `;
    }

    function threadTurnsLoadPromptHtml(loading) {
      return `
        <div class="section-title compact-title">
          <div>
            <h2>Thread Turns</h2>
            <span>Turn summaries are loaded from this Codex Desktop thread on demand</span>
          </div>
          <button class="control-button subtle" type="button" data-action="load-thread-turns" ${loading ? "disabled" : ""}>${loading ? "Loading..." : "Load turns"}</button>
        </div>
      `;
    }

    function threadTurnsEmptyHtml() {
      return `
        <div class="section-title compact-title">
          <div>
            <h2>Thread Turns</h2>
            <span>No turn boundaries were found in this Desktop rollout</span>
          </div>
        </div>
        <div class="turn-empty">This thread has indexed rollout data, but no usable turn start/completion timestamps.</div>
      `;
    }

    function threadTurnsListHtml(rows, selectedTurnKey) {
      const turns = Array.isArray(rows) ? rows : [];
      const selected = Boolean(selectedTurnKey);
      return `
        <div class="section-title compact-title">
          <div>
            <h2>Thread Turns</h2>
            <span>${formatNumber(turns.length)} turns in this Codex thread · latest first${selected ? " · click selected turn again to return to thread overview" : ""}</span>
          </div>
        </div>
        <div class="turn-list">
          ${turns
            .map(
              (turn) => `
                <button class="turn-card${turn.selected ? " selected" : ""}" type="button" data-turn-key="${escapeHtml(turn.key)}" title="${escapeHtml(turn.title)}">
                  <span class="turn-card-main">
                    <em>${escapeHtml(turn.title)}</em>
                    <strong>Turn ${escapeHtml(String(turn.number))}</strong>
                  </span>
                  <span class="turn-card-meta">
                    <span>${escapeHtml(turn.wallTimeLabel)}</span>
                    <span>${escapeHtml(turn.durationLabel)}</span>
                    <span>${escapeHtml(turn.eventLabel)}</span>
                  </span>
                  <span class="turn-card-chips">
                    <span class="coordination-mode-chip" title="${escapeHtml(turn.coordinationModeDetail)}">${escapeHtml(turn.coordinationModeLabel)}</span>
                    ${turn.toolCount ? `<span>${formatCompactNumber(turn.toolCount)} tools</span>` : ""}
                    ${turn.fileCount ? `<span>${formatCompactNumber(turn.fileCount)} files</span>` : ""}
                    ${turn.subagentCount ? `<span>${formatCompactNumber(turn.subagentCount)} subagents</span>` : ""}
                    ${turn.tokenLabel ? `<span>${escapeHtml(turn.tokenLabel)}</span>` : ""}
                  </span>
                </button>
              `
            )
            .join("")}
        </div>
      `;
    }

    function timelineClusterTitle(clusterEvents, anchorEvent) {
      const events = Array.isArray(clusterEvents) ? clusterEvents : [];
      const first = events[0] || anchorEvent || {};
      const last = events[events.length - 1] || first;
      const actors = Array.from(new Set(events.map((event) => event._actor).filter(Boolean))).slice(0, 3);
      const kinds = Array.from(new Set(events.map((event) => timelineEventName(event)).filter(Boolean))).slice(0, 4);
      const timeLabel = first._timeline_label && last._timeline_label && first._timeline_label !== last._timeline_label ? `${first._timeline_label}-${last._timeline_label}` : (anchorEvent && anchorEvent._timeline_label) || first._timeline_label || "";
      return [
        `${formatCompactNumber(events.length)} events`,
        timeLabel ? `around ${timeLabel}` : "",
        actors.length ? `lanes: ${actors.map(titleCase).join(", ")}` : "",
        kinds.length ? `types: ${kinds.join(", ")}` : "",
        "click to inspect the first event in this block",
      ]
        .filter(Boolean)
        .join(" · ");
    }

    function timelineAxisTickLabel(run, ratio, index) {
      if (run.timelineMode !== "time") {
        return `#${Math.round(1 + Math.max(run.events.length - 1, 0) * ratio)}`;
      }
      const elapsedMs = (run.timelineDurationMs || 0) * ratio;
      if (run._activeTimeAxis) {
        return formatElapsed(elapsedMs);
      }
      if (isCodexSessionRun(run)) {
        const tickMs = Number(run.timelineStartMs || 0) + elapsedMs;
        return index === 0 ? formatTimelineWallDateTime(tickMs) : formatTimelineWallTime(tickMs);
      }
      return formatElapsed(elapsedMs);
    }

    function timelineAxisTickTitle(run, ratio) {
      if (run.timelineMode !== "time") return "Event order";
      const elapsedMs = (run.timelineDurationMs || 0) * ratio;
      if (run._activeTimeAxis) return `active time ${formatElapsed(elapsedMs)}`;
      const wallMs = Number(run.timelineStartMs || 0) + elapsedMs;
      return isCodexSessionRun(run) ? `${formatTimestamp(wallMs)} · elapsed ${formatElapsed(elapsedMs)}` : `elapsed ${formatElapsed(elapsedMs)}`;
    }

    function renderTimelineAxisTicksHtml(run, axisPositions) {
      return timelineAxisTicksHtml(run, axisPositions, timelineAxisTickLabel, timelineAxisTickTitle);
    }

    function coordinationPhaseRows(mode, roles, counts) {
      const roleSet = new Set(roles || []);
      const rowCounts = counts || {};
      const rows = [{ label: "Coordinate", value: "Main", detail: "The main thread kept planning and final decision authority." }];
      if (roleSet.has("explorer")) rows.push({ label: "Scout", value: "Explorer", detail: "Read-heavy reconnaissance was delegated." });
      if (roleSet.has("mech-executor")) rows.push({ label: "Execute", value: "Mech Executor", detail: "Mechanical implementation was delegated." });
      if (!roleSet.has("mech-executor") && Number(rowCounts.fileCount || 0) > 0) {
        rows.push({ label: "Execute", value: "Main / tools", detail: `${formatNumber(rowCounts.fileCount)} file ${plural(Number(rowCounts.fileCount || 0), "change")} observed.` });
      }
      if (roleSet.has("reviewer")) rows.push({ label: "Review", value: "Reviewer", detail: "Independent review activity was observed." });
      const otherRoles = (roles || []).filter((role) => !["explorer", "mech-executor", "reviewer"].includes(role));
      otherRoles.forEach((role) => rows.push({ label: "Agent", value: agentTypeDisplayName(role), detail: "Additional delegated role observed." }));
      const evidenceParts = [];
      if (rowCounts.toolCount) evidenceParts.push(`${formatNumber(rowCounts.toolCount)} tool ${plural(Number(rowCounts.toolCount), "call")}`);
      if (rowCounts.fileCount) evidenceParts.push(`${formatNumber(rowCounts.fileCount)} file ${plural(Number(rowCounts.fileCount), "change")}`);
      if (rowCounts.linkCount) evidenceParts.push(`${formatNumber(rowCounts.linkCount)} delegated ${plural(Number(rowCounts.linkCount), "route")}`);
      if (evidenceParts.length) rows.push({ label: "Evidence", value: evidenceParts.join(" · "), detail: "Timeline bars are supporting evidence, not the coordination model itself." });
      if (rows.length === 1 && mode === "main-only") rows[0].detail = "No delegated-agent evidence was captured for this turn.";
      return rows;
    }

    function comparisonInsightsHtml(insights) {
      return (Array.isArray(insights) ? insights : [])
        .map(
          (insight) => `
            <div class="comparison-insight">
              <span>${escapeHtml(insight.label)}</span>
              <strong title="${escapeHtml(insight.title)}">${escapeHtml(insight.value)}</strong>
            </div>
          `
        )
        .join("");
    }

    function comparisonTableHtml(summary) {
      const rows = Array.isArray(summary.rows) ? summary.rows : [];
      return `
        <div class="comparison-header" role="row">
          ${comparisonHeaderButton("label", "Session", summary.sort)}
          ${comparisonHeaderButton("duration", "Duration", summary.sort)}
          ${comparisonHeaderButton("tokens", "Tokens", summary.sort)}
          ${comparisonHeaderButton("subagents", "Subagents", summary.sort)}
          ${comparisonHeaderButton("commands", "Commands", summary.sort)}
          ${comparisonHeaderButton("lifecycle", "Run State", summary.sort)}
        </div>
        ${
          rows.length
            ? rows
                .map(
                  (row) => `
              <button class="comparison-row${row.active ? " active" : ""}" type="button" data-run-id="${escapeHtml(row.id)}" aria-pressed="${row.active ? "true" : "false"}">
                <span class="comparison-session" title="${escapeHtml([row.label, row.subtitle].filter(Boolean).join(" · "))}">
                  <strong>${escapeHtml(row.label)}</strong>
                  ${row.subtitle ? `<em>${escapeHtml(row.subtitle)}</em>` : ""}
                  ${comparisonFlagChips(row.flags)}
                </span>
                <span title="${escapeHtml(row.durationTitle)}">${escapeHtml(row.durationLabel)}</span>
                <span title="${escapeHtml(row.tokenTitle)}">${escapeHtml(row.tokenLabel)}</span>
                <span>${escapeHtml(String(row.subagentCount))}</span>
                <span>${escapeHtml(String(row.commandCount))}</span>
                <span><span class="status-pill ${row.lifecycleClass}" title="${escapeHtml(row.lifecycleDetail)}">${escapeHtml(row.lifecycleLabel)}</span></span>
              </button>
            `
                )
                .join("")
            : `<div class="comparison-empty">No threads match this state filter.</div>`
        }
      `;
    }

    function delegationFitGridHtml(cards) {
      return (Array.isArray(cards) ? cards : [])
        .map(
          (card) => `
            <div class="delegation-fit-card">
              <span>${escapeHtml(card.label)}</span>
              <strong>${escapeHtml(formatCompactNumber(card.value || 0))}</strong>
              <em title="${escapeHtml(card.detail)}">${escapeHtml(card.detail)}</em>
            </div>
          `
        )
        .join("");
    }

    function timelineAxisTicksHtml(run, positions, axisTickLabel, axisTickTitle) {
      return (Array.isArray(positions) ? positions : [])
        .map((safeLeft, index) => {
          const ratio = index / 4;
          const label = axisTickLabel(run, ratio, index);
          const title = axisTickTitle(run, ratio);
          return `<span class="axis-tick" style="left:${safeLeft}%;" title="${escapeHtml(title)}">${escapeHtml(label)}</span>`;
        })
        .join("");
    }

    function timelineGridLinesHtml(positions) {
      return (Array.isArray(positions) ? positions : []).map((left) => `<span class="lane-grid-line" style="left:${left}%;"></span>`).join("");
    }

    return {
      comparisonFlagChips,
      comparisonHeaderButton,
      runGroupHeadingHtml,
      runCardInnerHtml,
      timelineDetailEmptyHtml,
      performanceColumnHtml,
      timelineLegendHtml,
      distributionGridHtml,
      eventTableRowsHtml,
      diagnosticItemHtml,
      evidenceItemHtml,
      kvHtml,
      metricCardsHtml,
      rolloutSummaryHtml,
      sessionContextHtml,
      threadTurnsLoadPromptHtml,
      threadTurnsEmptyHtml,
      threadTurnsListHtml,
      timelineClusterTitle,
      renderTimelineAxisTicksHtml,
      coordinationPhaseRows,
      comparisonInsightsHtml,
      comparisonTableHtml,
      delegationFitGridHtml,
      timelineAxisTicksHtml,
      timelineGridLinesHtml,
    };
  }

  window.TraceViewerRender = Object.assign({}, window.TraceViewerRender, {
    createRenderHelpers,
  });
})();
