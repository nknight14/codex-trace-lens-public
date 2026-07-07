(function () {
  "use strict";

  const COMPARISON_SORT_FIELDS = new Set(["label", "duration", "tokens", "subagents", "commands", "lifecycle"]);
  const COMPARISON_FILTERS = new Set(["all", "flagged", "completed", "running", "stale", "failed", "waiting"]);
  const LIFECYCLE_RANKS = { failed: 0, stale: 1, running: 2, waiting: 3, completed: 4 };

  function normalizeComparisonSort(sort) {
    const field = sort && COMPARISON_SORT_FIELDS.has(sort.field) ? sort.field : "duration";
    const direction = sort && sort.direction === "asc" ? "asc" : "desc";
    return { field, direction };
  }

  function normalizeComparisonFilter(filter) {
    return COMPARISON_FILTERS.has(filter) ? filter : "all";
  }

  function comparisonRowMatchesFilter(row, filter) {
    if (filter === "all") return true;
    if (filter === "flagged") return (row.flags || []).length > 0;
    return row.lifecycleState === filter;
  }

  function nextComparisonSort(current, field) {
    const normalized = normalizeComparisonSort(current);
    if (normalized.field !== field) {
      return { field, direction: defaultComparisonDirection(field) };
    }
    return { field, direction: normalized.direction === "asc" ? "desc" : "asc" };
  }

  function defaultComparisonDirection(field) {
    return field === "label" || field === "lifecycle" ? "asc" : "desc";
  }

  function compareComparisonRows(a, b, sort) {
    const normalized = normalizeComparisonSort(sort);
    const direction = normalized.direction === "asc" ? 1 : -1;
    let result = 0;
    if (normalized.field === "label") {
      result = a.label.localeCompare(b.label);
    } else if (normalized.field === "duration") {
      result = compareNumbers(a.durationMs, b.durationMs);
    } else if (normalized.field === "tokens") {
      result = compareNumbers(a.tokens, b.tokens);
    } else if (normalized.field === "subagents") {
      result = compareNumbers(a.subagentCount, b.subagentCount);
    } else if (normalized.field === "commands") {
      result = compareNumbers(a.commandCount, b.commandCount);
    } else if (normalized.field === "lifecycle") {
      result = compareNumbers(lifecycleRank(a.lifecycleState), lifecycleRank(b.lifecycleState));
    }
    return result * direction || b.durationMs - a.durationMs || b.tokens - a.tokens || a.label.localeCompare(b.label);
  }

  function compareNumbers(a, b) {
    return Number(a || 0) - Number(b || 0);
  }

  function lifecycleRank(state) {
    return LIFECYCLE_RANKS[state] == null ? 5 : LIFECYCLE_RANKS[state];
  }

  window.TraceViewerModel = Object.assign({}, window.TraceViewerModel, {
    normalizeComparisonSort,
    normalizeComparisonFilter,
    comparisonRowMatchesFilter,
    nextComparisonSort,
    defaultComparisonDirection,
    compareComparisonRows,
    compareNumbers,
    lifecycleRank,
  });
})();
