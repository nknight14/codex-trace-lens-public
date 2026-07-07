# Module Boundaries

This document defines intended ownership for internal modules. It is a routing
map for future agents: locate the owner first, then read the smallest symbol
inside that owner.

## Dependency Direction

Allowed dependency flow:

```text
contracts, text_utils, source_paths
  <- analysis
  <- ingest
  <- server
  <- cli
  <- scripts
```

`capture` may depend on `server` only through public launcher behavior, not by
importing HTTP internals. Browser assets do not import Python modules.

Forbidden dependency patterns:

- package modules importing `scripts.*`;
- `server` importing `cli`;
- `analysis` importing `server` or `cli`;
- durable contract names being redefined outside `codex_trace_lens.contracts`;
- browser panel renderers owning canonical metrics or coordination inference
  when the same value can appear in exports or scorecards.

## Current Owners

| Area | Owner | Compatibility Surface |
| --- | --- | --- |
| schema constants | `codex_trace_lens.contracts` | JSON `schema_version` values |
| shared text/time helpers | `codex_trace_lens.text_utils` | pure normalization helpers |
| shared path expansion | `codex_trace_lens.source_paths` | glob-to-source expansion order |
| contract validation | `codex_trace_lens.contract_validation` | validator CLI and error semantics |
| performance analysis | `codex_trace_lens.analysis.performance` | `codex.trace.performance.v1` |
| comparison rows | `codex_trace_lens.analysis.compare` | `codex.trace.performance.compare.v1` |
| trends | `codex_trace_lens.analysis.trends` | `codex.trace.performance.trends.v1` |
| delegation scorecard | `codex_trace_lens.analysis.scorecard` | `codex.trace.delegation_scorecard.v1` |
| aggregate metrics bundle | `codex_trace_lens.analysis.metrics_bundle` | `codex.trace.metrics_bundle.v1` |
| rollout turn inference | `codex_trace_lens.server.rollout_turns` | server canonical turn summaries |
| planner artifacts | `codex_trace_lens.server.planner_artifacts` | `codex.trace.planner_artifact.v1` |
| live server state | `codex_trace_lens.server.live` plus `server.paths` and `server.utils` | live registry, caches, watch loop |
| live server HTTP | `codex_trace_lens.server.http` | `/health`, `/runs`, `/run/*`, viewer HTML |
| CLI facade | `codex_trace_lens.cli` | `ctlens` and `trace-lens` entry points |
| CLI commands | `codex_trace_lens.cli_core`, `cli_paths`, `cli_metrics`, `cli_doctor` | command behavior and diagnostics |
| browser viewer | `tools/codex-trace-viewer/*` | static HTML and live viewer behavior |

## Browser Viewer Script Owners

The viewer intentionally stays build-free: scripts are loaded in `index.html`
order and concatenated by `codex_trace_lens.viewer_render` for self-contained
HTML exports.

| Script | Owner |
| --- | --- |
| `viewer-config.js` | packaged defaults and role/config constants |
| `timeline-model.js` | pure timeline lane and span layout model |
| `viewer-state.js` | initial mutable UI state shape |
| `viewer-selectors.js` | pure view/preset/filter selectors |
| `viewer-render.js` | reusable HTML render helpers |
| `viewer-model.js` | pure comparison/filter/sort model helpers |
| `viewer-timeline.js` | pure timeline sizing and axis helpers |
| `viewer-live.js` | pure live URL, freshness, and pending-update helpers |
| `app.js` | controller, DOM binding, data loading, compatibility `window.TraceViewer` export |

Future `app.js` work should move pure model, selector, or reusable HTML helper
code into the smaller owner first, then keep `app.js` focused on orchestration
and DOM integration.

When adding a viewer script, update `index.html`, `viewer_render.py`, packaged
data in `pyproject.toml`, and the JS test bundle together. The module boundary
check verifies the package-data side of this asset contract.

## File Size Budget

These are not hard product limits, but they are AI readability budgets:

- Python library module: prefer under 500 lines;
- Python command wrapper: prefer under 80 lines;
- JS model or panel module: prefer under 700 lines;
- `app.js` bootstrap target: prefer under 800 lines;
- test module: prefer under 900 lines unless it is an intentional integration
  suite.

If a file exceeds its budget, future work should either split it or explain why
the file is intentionally aggregate.
