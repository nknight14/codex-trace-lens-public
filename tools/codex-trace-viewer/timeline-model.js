(function () {
  "use strict";

  const AGENT_THEME = {
    main: { hue: 222, saturation: 78, foreground: "hsl(224 76% 36%)", shadow: "rgba(30, 64, 175, 0.08)" },
    explorer: { hue: 150, saturation: 58, foreground: "hsl(150 84% 22%)", shadow: "rgba(21, 128, 61, 0.08)" },
    "mech-executor": { hue: 32, saturation: 82, foreground: "hsl(24 76% 28%)", shadow: "rgba(180, 83, 9, 0.08)" },
    reviewer: { hue: 264, saturation: 70, foreground: "hsl(264 68% 34%)", shadow: "rgba(91, 33, 182, 0.08)" },
    subagent: { hue: 188, saturation: 66, foreground: "hsl(190 86% 26%)", shadow: "rgba(14, 116, 144, 0.08)" },
    tool: { hue: 332, saturation: 74, foreground: "hsl(332 78% 30%)", shadow: "rgba(157, 23, 77, 0.08)" },
    files: { hue: 212, saturation: 18, foreground: "hsl(215 25% 27%)", shadow: "rgba(51, 65, 85, 0.08)" },
  };

  function assignLanes(items, mode = "events") {
    const itemList = Array.isArray(items) ? items : [];
    const bucketName = mode === "spans" ? "bars" : "events";
    const lanesByKey = new Map();

    itemList.forEach((item, index) => {
      const descriptor = laneDescriptor(item, index);
      if (!lanesByKey.has(descriptor.key)) {
        lanesByKey.set(descriptor.key, {
          key: descriptor.key,
          label: descriptor.label,
          detail: descriptor.detail,
          sortMs: descriptor.sortMs,
          disableClustering: false,
          detailMode: false,
          [bucketName]: [],
        });
      }
      const lane = lanesByKey.get(descriptor.key);
      lane.sortMs = Math.min(lane.sortMs, descriptor.sortMs);
      lane.disableClustering = lane.disableClustering || Boolean(item && item.noCluster);
      lane.detailMode = lane.detailMode || Boolean(item && item.detailMode);
      lane[bucketName].push(Object.assign({}, item, {
        _lane_key: descriptor.key,
        _lane_label: descriptor.label,
        _lane_detail: descriptor.detail,
      }));
    });

    return Array.from(lanesByKey.values())
      .map((lane) => {
        const sorted = lane[bucketName]
          .slice()
          .sort((a, b) => itemSortMs(a) - itemSortMs(b) || itemOrder(a) - itemOrder(b) || itemLabel(a).localeCompare(itemLabel(b)));
        return Object.assign({}, lane, { [bucketName]: sorted });
      })
      .sort((a, b) => laneSortRank(a) - laneSortRank(b) || a.sortMs - b.sortMs || a.label.localeCompare(b.label));
  }

  function laneDescriptor(item, index) {
    const key = firstString(item && item._lane_key, item && item.laneKey, item && item.key, item && item.agentType && `agent:${item.agentType}`, "main");
    const label = firstString(item && item._lane_label, item && item.laneLabel, item && item.label, titleCase(key.replace(/^agent:/, "").replace(/^actor:/, "").replace(/^thread:/, "")));
    const detail = item && Object.prototype.hasOwnProperty.call(item, "_lane_detail")
      ? String(item._lane_detail == null ? "" : item._lane_detail).trim()
      : firstString(item && item.laneDetail, item && item.detail, "");
    return {
      key,
      label,
      detail,
      sortMs: itemSortMs(item, index),
    };
  }

  function laneSortRank(lane) {
    const key = String(lane && lane.key || "");
    if (key === "main" || key === "agent:main") return 0;
    if (key === "agent:explorer") return 10;
    if (key === "agent:mech-executor") return 20;
    if (key === "agent:reviewer") return 30;
    if (key === "agent:subagent") return 40;
    if (key === "agent:tool" || key === "actor:tool" || key === "actor:shell") return 50;
    if (key === "agent:files" || key === "actor:files") return 60;
    if (key.startsWith("agent:")) return 45;
    if (key.startsWith("thread:")) return 70;
    return 80;
  }

  function itemSortMs(item, fallback = Number.MAX_SAFE_INTEGER) {
    const value = Number(firstFinite(item && item._lane_sort_ms, item && item.sortMs, item && item.startMs, item && item._time_ms));
    return Number.isFinite(value) ? value : fallback;
  }

  function itemOrder(item) {
    const value = Number(firstFinite(item && item._index, item && item.targetIndex));
    return Number.isFinite(value) ? value : Number.MAX_SAFE_INTEGER;
  }

  function itemLabel(item) {
    return String(firstString(item && item.label, item && item.displayLabel, ""));
  }

  function firstString(...values) {
    for (const value of values) {
      const text = String(value == null ? "" : value).trim();
      if (text) return text;
    }
    return "";
  }

  function firstFinite(...values) {
    for (const value of values) {
      const number = Number(value);
      if (Number.isFinite(number)) return number;
    }
    return NaN;
  }

  function titleCase(value) {
    return String(value || "")
      .split(/[\s_-]+/)
      .filter(Boolean)
      .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
      .join(" ");
  }

  function agentThemeStyle(type) {
    const theme = AGENT_THEME[normalizedAgentType(type)] || AGENT_THEME.main;
    const hue = Number(theme.hue);
    const saturation = Number(theme.saturation);
    const bg = `hsl(${hue} ${saturation}% 95%)`;
    const border = `hsl(${hue} ${Math.max(22, saturation - 8)}% 70% / 0.58)`;
    const fg = theme.foreground || `hsl(${hue} ${saturation}% 32%)`;
    const shadow = theme.shadow || "rgba(15, 23, 42, 0.08)";
    return `--timeline-node-bg:${bg};--timeline-node-border:${border};--timeline-node-fg:${fg};--timeline-node-shadow:${shadow};`;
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

  window.TraceViewerTimelineModel = Object.assign({}, window.TraceViewerTimelineModel, {
    agentThemeStyle,
    assignLanes,
  });
})();
