# Roadmap

## Product Goal

Make Codex Trace Lens a product-grade local observability layer for Codex runs:
clear enough for live supervision, reliable enough for post-run review, and
structured enough to support delegation, performance, and cost analysis.

## Current Baseline

- Static and live HTML viewer for captured JSONL traces and recent Codex
  Desktop rollout sessions.
- Thread-first Desktop import with turn summaries, lazy turn detail loading,
  run cards, runtime cards, delegation map, performance panel, timeline,
  raw-event evidence table, and Inspector.
- `Activity`/`Execution` information architecture has converged on Execution
  Timeline plus Raw events as evidence, rather than exposing raw events as a
  primary timeline mode.
- Server-produced Desktop turn summaries include canonical `coordinationMode`;
  browser-side coordination inference is limited to raw/static fallback paths
  and has Python/JavaScript parity coverage.
- Delegation strategy is documented as an adaptive matrix, not a hard router.
  Planner-mode `Coordination round` and `Task / question` concepts are optional
  declared evidence, not mandatory schema for every trace.
- `docs/DELEGATION_PLAYBOOK.md` defines phase-by-phase sidecar delegation
  templates for code, research, writing, data, visible artifacts, and
  human-gated life-admin tasks, plus artifact governance and long-project
  coordination.
- `codex.trace.planner_artifact.v1` examples cover code, UI, urgent read-heavy,
  and non-code human-gated tasks.
- Planner artifacts captured in rollout JSONL can be attached to turn summaries
  and turn detail as declared evidence.
- Versioned JSON exports exist for performance, comparison, trends, planner
  artifacts, and delegation scorecards.
- Quality gates are split into `quick`, `core`, and `full`; `core` validates
  the durable JSON contracts and public hygiene.
- Non-editable package installs can run `ctlens` without a source checkout; the
  CLI resolves bundled scripts and viewer assets from package data unless
  `CODEX_TRACE_LENS_REPO` intentionally points at a checkout.

## Active Priorities

### P1. Coordination Contract

Done for the current phase:

- signal ownership rule: exportable metrics are server canonical; browser state
  is presentation-only unless explicitly a raw/static fallback;
- source layers: `declared`, `observed`, and `inferred` must not be silently
  merged;
- planner agent mode: planner produces a read-only plan artifact, while the
  main thread remains dispatcher and authorization point under
  `agents.max_depth = 1`;
- matrix versioning and dogfood examples for later calibration;
- rollout turn summaries attach matching planner artifacts as declared
  evidence when the trace contains `codex.trace.planner_artifact.v1`.

Waiting on real trace evidence:

- record matrix decisions/deviations only after there is real evidence to
  compare.

### P2. Render Performance

Current phase:

- `render()` supports panel-scoped dirty rendering for high-frequency event and
  turn selection paths while preserving full render as the safe default;
- active run selection renders only the panels affected by the selected run,
  while API index refresh still uses a full render because the run list itself
  is replaced.

Next work:

- expand dirty-panel coverage only when a measured path still forces full
  redraw;
- keep the file:// fallback reload path, but prefer local run/index updates for
  server-backed live sessions.

### P3. Maintainability

Current phase:

- contract names live in `codex_trace_lens.contracts` so scripts do not invent
  schema strings independently;
- analysis producers and contract validation live in package modules, with
  `scripts/*.py` kept as compatibility wrappers;
- planner-artifact ingestion lives under `codex_trace_lens.server`;
- rollout turn parsing lives under `codex_trace_lens.server.rollout_turns`;
- live serving lives under `codex_trace_lens.server.live`, while
  `scripts/serve_codex_trace_ui.py` keeps the stable compatibility entry point;
- `codex_trace_lens.cli` is a public facade over `codex_trace_lens.cli_core`;
- viewer constants and thresholds live in `viewer-config.js`.

Next work:

- continue splitting `codex_trace_lens.server.live` into registry and HTTP
  modules only when touching those areas;
- continue splitting `app.js` along parser/model/render/controller boundaries
  after one more dirty-render dogfood cycle;
- move duplicated Python/JavaScript inference into shared contract fixtures or
  generated parity cases before adding more inferred signals.

### P4. Delegation Scorecard

Current phase:

- `codex_trace_lens.analysis.scorecard` emits
  `codex.trace.delegation_scorecard.v1` from comparison rows;
- metrics with enough canonical data are populated;
- comparison rows expose run-level `coordination_mode` plus reviewer and
  delegated-verification counters for scorecard inputs;
- Desktop `multi_agent_v1` rollout calls are normalized into canonical
  delegation events, so real sessions can populate reviewer outcome counts;
- delegated verification counts are populated when agent results contain
  machine-readable pass/fail language, otherwise they remain `unknown`.
- subagent lifecycle hygiene is canonicalized from wait/close evidence and
  reported in scorecards.

Next work:

- tighten delegated-worker result briefs so verification outcomes are stated in
  stable pass/fail language;
- add decision records and matrix recommendation snapshots before computing
  matrix deviation;
- link planner artifacts to observed execution before computing planner drift
  after real declared-plan traces exist;
- add a UI panel only after the JSON contract and validator prove stable.

## Deferred

These are useful but intentionally not on the current path:

- cross-thread search;
- turn-level permanent links;
- saved comparison presets;
- broader accessible color-system work;
- TypeScript/JSDoc typing pass.

They should be reconsidered after P2/P3 stability work and after the scorecard
contract has at least one real dogfood cycle.
