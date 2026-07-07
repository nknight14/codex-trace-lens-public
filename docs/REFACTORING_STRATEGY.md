# Refactoring Strategy

This project is being refactored for AI maintainability first. The main goal is
to make each future change discoverable through a small module, a stable
contract, and a narrow verification command.

## Operating Rules

Refactors should move code before changing behavior. A commit may either move
logic or alter behavior, but should not do both unless the behavior change is
the test that proves the move.

Public command names, JSON schema names, and packaged install behavior are
compatibility surfaces. They should remain stable while internal modules move.

Every stage must keep these gates green:

```powershell
python scripts\check.py --level core
python scripts\smoke_packaged_install.py
```

Use focused tests for each touched boundary before running the full gate.

## Target Shape

The long-term code layout is:

```text
codex_trace_lens/
  analysis/         # performance, comparison, trends, scorecard, metrics
  capture/          # traced Codex invocation and process lifecycle
  cli/              # command parser and thin command adapters
  cli_*.py          # current no-package split for path, doctor, metrics helpers
  contracts/        # schema names, validators, payload invariants
  ingest/           # trace files, rollout sessions, state db records
  server/           # registry, turn cache, live index, HTTP handler
  viewer_assets/    # packaged frontend asset lookup

scripts/
  *.py              # backward-compatible command wrappers

tools/codex-trace-viewer/
  app.js            # bootstrap and controller only
  state.js          # shared mutable state and defaults
  model/            # pure data transforms
  panels/           # panel renderers
  timeline/         # layout and timeline interaction
  live/             # live refresh and reading-mode behavior
```

## Stages

### P0. Boundary Contract

Status: complete.

Write down module ownership and enforce the lowest-risk dependency rules.
`scripts/check_module_boundaries.py` is the first guard. It starts permissive
and should become stricter as modules move.

### P1. Python Script-To-Library

Status: complete for current analysis, contract validation, render, and live
server wrappers.

Move pure logic from analysis scripts into `codex_trace_lens.analysis`. Keep the
old `scripts/*.py` files as import-and-exit wrappers so direct script usage and
packaged data-file execution continue to work.

Preferred migration order:

1. metrics bundle and scorecard builders;
2. trends and comparison;
3. performance analysis;
4. visual report generation.

### P2. Live Server Split

Status: complete for package ownership and HTTP extraction. The live server now
lives in `codex_trace_lens.server.live`; HTTP handling lives in
`codex_trace_lens.server.http`; path defaults, rollout turns, planner artifacts,
and shared normalization helpers live in separate modules. Registry and cache
logic can continue splitting behind the same wrapper.

Split `scripts/serve_codex_trace_ui.py` by responsibility:

- source discovery and path identity;
- state-thread and rollout registry;
- turn summaries and detail cache;
- live index rendering;
- HTTP handler and watch loop.

The script remains a compatibility entry point while `ctlens serve/open/status`
continues to execute packaged script wrappers.

### P3. CLI Command Split

Status: complete for the current pass. `codex_trace_lens.cli` is now a facade
over `codex_trace_lens.cli_core`, with path/server-state helpers in
`cli_paths`, metrics export helpers in `cli_metrics`, and environment
diagnostics in `cli_doctor`. The `codex_trace_lens.cli:main` entry point stays
stable.

Move command bodies from `codex_trace_lens/cli.py` into command modules. The
top-level CLI should only assemble parsers, dispatch commands, and preserve
exit-code behavior.

### P4. Browser Viewer Split

Status: model/timeline split in progress. `viewer-config.js` owns thresholds,
schema names, role inference defaults, and tuning constants. `viewer-model.js`
owns comparison/filter/sort helpers, and `viewer-timeline.js` owns timeline
sizing/axis helpers. `viewer-live.js` owns pure live URL, freshness, and
pending-update helpers. `app.js` remains the controller/rendering monolith but
no longer owns those pure helpers.

Keep the no-build classic-script deployment model. Extract pure model and panel
modules first, then live-refresh and controller code. `app.js` should end as a
bootstrap file that wires state, panel registry, and event handlers.

### P5. Test Boundary Split

Status: complete for analysis and contract tests.

Tests should mirror the new modules. Large compatibility tests remain, but most
new tests should target one module and one contract.

### P6. Cleanup And Locks

Status: complete for the current refactor pass.

Remove duplicate helpers, shrink test-only exports, update architecture docs,
and tighten `scripts/check_module_boundaries.py` so single-file growth cannot
quietly return.

Current locks include dependency-direction checks and a viewer asset packaging
check: scripts declared by `viewer_render.py` must also be present in
`pyproject.toml` package data.
