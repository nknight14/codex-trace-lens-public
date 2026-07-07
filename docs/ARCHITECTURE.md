# Architecture

Codex Trace Lens is intentionally local-first and dependency-light. The current
codebase has four boundaries.

## Capture

`ctlens` is the preferred launcher for day-to-day use. It owns the global Trace
Lens store, singleton live-server discovery, browser opening, and retention
commands. The platform-local store defaults to `%LOCALAPPDATA%\codex-trace-lens`
on Windows and `~/.local/share/codex-trace-lens` on Linux/macOS, with
`CODEX_TRACE_LENS_HOME` and `CODEX_TRACE_LENS_RUNS_DIR` as overrides.
When installed as a package, `ctlens` resolves bundled runtime scripts and
viewer assets from `codex_trace_lens_data`; `CODEX_TRACE_LENS_REPO` is only an
override for source-checkout debugging or custom local deployments.

`scripts/invoke_codex_traced.py` wraps `codex exec --json`, writes JSONL traces,
and regenerates viewer artifacts across Windows, Linux, and macOS.
`scripts/invoke-codex-traced.ps1` is deprecated and remains only as a short
Windows transition path. Capture wrappers should stay thin integration layers.
Policy, sandbox/profile selection, permission reports, and trace capture belong
here; parsing and UI behavior do not. When the singleton live server is running,
launchers must pass `--no-live-index` to avoid racing the server for
`index.html` writes.

Captured traces start with a namespaced `trace_lens.meta` event containing the
workdir, Codex CLI version, permission profile, sandbox choice, and launcher
source. This keeps a single JSONL trace portable while avoiding prompt or
message duplication in metadata.

The live server also has a read-only importer for recent Codex rollout sessions
under `~/.codex/sessions`. That importer is intentionally separate from
capture: rollout files provide broad visibility into ordinary Codex Desktop
threads, parent/child subagent metadata, and cumulative token snapshots, but
they do not carry Trace Lens permission reports or sandbox evidence.

Permission profiles are intent contracts. On Linux/macOS, the Python wrapper
maps them to native Codex sandbox modes (`inspect` -> `read-only`, `edit` ->
`workspace-write`, `full` -> `danger-full-access`). On Windows nested Codex
runs, profile defaults are advisory and fall back to `danger-full-access`
because strict sandbox setup can fail before shell startup. `--sandbox-probe`
is explicit because a real probe runs Codex and can consume quota.

## Trace Parsing And Reports

`codex_trace_lens.analysis.trace_report` parses JSONL into a compact
Markdown/Mermaid report. `scripts/visualize_codex_jsonl.py` is a compatibility
wrapper. The parser is schema-tolerant: unknown event shapes should stay
visible in counts and timelines instead of crashing the report.

Current Codex subagent delegation may appear as `collab_tool_call` events:

- `spawn_agent`
- `wait`
- `close_agent`

Desktop rollout sessions can also encode the same delegation through
`multi_agent_v1` function calls. The analyzer normalizes those read-only
Desktop events into canonical `collab_tool_call` records before computing
subagent spans, roles, reviewer outcomes, and delegated verification signals.

The parser maps receiver thread ids to inferred roles such as `explorer`,
`mech-executor`, and `reviewer`. Durable coordination inference belongs in the
server/Python path. The browser may keep a fallback inference path only for
static raw-file usage where no server-produced turn summary exists, and that
fallback must stay covered by parity tests.

## Coordination Signal Ownership

Signals that can appear in exports, comparisons, trends, or the future
delegation scorecard must be canonical in server output. Browser-only state is
reserved for layout and interaction.

Server-canonical signals include:

- turn boundaries, summaries, roles, and `coordinationMode`;
- per-turn and per-agent token usage;
- spans, wait scope, parallel metrics, lifecycle, and diagnostics flags;
- capture attribution such as `parent_thread_id` and trace/source identity.

Browser-only projections include:

- lane geometry, color, clustering, level-of-detail, and density;
- sorting, filtering, selection, and hover state;
- wall-clock age labels that depend on `Date.now()` after the server has
  supplied timestamps.

Coordination evidence has three source layers:

- **declared**: planner or main-thread plan artifacts, work packages, DoD, and
  verification commands;
- **observed**: trace facts such as events, timestamps, usage, commands,
  changed files, and review messages;
- **inferred**: derived roles, modes, flags, or lifecycle labels.

These layers should not be silently merged. Planner-mode views should compare
declared plans with observed execution and label any inferred bridge explicitly.
Work-package plans and write leases are declared evidence: they say what the
coordinator intended agents or the main thread to edit. Observed trace data
should later be able to compare those leases with actual file edits, waits, and
review outcomes without folding the two layers together.

## Browser Viewer

`tools/codex-trace-viewer/` is a self-contained browser app embedded into a
single HTML file by `codex_trace_lens.viewer_render`.
`scripts/render_codex_trace_ui.py` is a compatibility wrapper.

Rendered HTML carries viewer version, parser version, generation time, and a
compact asset hash in `window.__TRACE_VIEWER_META__`. The top status pill uses
that metadata as a freshness signal so stale generated pages are easier to spot.
Static renders and the live server default to embedding the newest 20 runs.
`totalRunCount`, `runLimit`, and `truncatedRunCount` in viewer metadata make
that window explicit so old sessions are not silently dropped by the browser.

`viewer-config.js` owns viewer constants, thresholds, schema names, and
role-inference defaults. `app.js` still owns parsing, run summaries, state, and
rendering, but future refactors should continue splitting it into:

- event normalization;
- run and performance summaries;
- timeline layout;
- UI rendering and interaction state.

The browser viewer also computes lightweight comparison and performance panels
from the same normalized events. Session comparison filters and sorts loaded
runs by duration, token use, delegation, command count, and lifecycle state so
the app can supervise multiple Codex main sessions from one page. The visible
comparison can be exported as `codex.trace.performance.compare.v1` JSON. The
per-run performance panel intentionally mirrors the CLI analyzer's durable
metrics: subagent spans, subagent run/close-lag split, command durations, idle
gaps, and trace duration.
Comparison rows add lightweight performance flags derived from lifecycle,
usage, duration, and token thresholds. These flags are presentation and
analysis hints; the underlying `lifecycle_state`, `usage_state`, and numeric
metrics remain the durable facts. The viewer can filter comparison rows to
flagged runs without changing the exported row contract. Each flag can carry a
human-readable `evidence` string, which the Inspector renders as Run
Diagnostics and the exported comparison JSON preserves for later review. Flags
may carry `target_index` when the evidence maps to a concrete timeline event;
the Inspector exposes that link as a `Show Event` jump so diagnostics and the
chronological trace stay connected. Slow flags may also carry a `slow_path`
object so automation can distinguish whether the main contributor was a
subagent span, command duration, or idle gap, with `target_index` for the
largest segment endpoint when available. Comparison totals include optional
`flag_counts`, a per-code count of flag occurrences used by trend rollups and
the viewer's Top flag insights.
The delegation map sits between runtime metadata and performance metrics. It
uses the same normalized events to show main-thread subagent routes separately
from the chronological timeline, including a clear empty state for main-only
traces.
Delegation is modeled as adaptive coordination rather than a fixed pipeline.
The code-oriented `explorer -> mech-executor -> reviewer` pattern is one useful
profile, but Trace Lens should also represent scout-only, critic-only,
multi-round, human-gated, and non-code workflows. The product rules for this
model live in `docs/adaptive-delegation-strategy.md`.
The dogfood `data_collection` mode is a declared scheduler profile, not a
separate inferred `coordinationMode`. During a sampling intervention, a run can
still be `scout-only`, `execute-review`, or `multi-round`; the
`data_collection` label belongs in declared strategy evidence such as a
decision note, planner artifact, scorecard intervention log, or future
decision-record field.
For server-backed Desktop thread views, the viewer consumes server-produced
`coordinationMode` and should not upgrade or override it from browser-side
detail events. Browser inference is a fallback for raw static traces or older
payloads without canonical mode fields.
View presets are presentation-only state. `Live` keeps timeline supervision
visible and hides slower analysis panels, `Review` shows the full run detail,
and `Performance` suppresses event-noise panels while keeping performance and
comparison surfaces visible.
The trend panel imports `codex.trace.performance.compare.v1` or
`codex.trace.performance.trends.v1` JSON and renders snapshot totals and deltas.
These panels are readable supervision surfaces, while the versioned JSON exports
are the automation and historical-comparison contracts.

Run summaries keep two status concepts separate. `status` is trace quality
(`ok`, `warning`, or `failed`). `lifecycle` is live supervision state
(`Completed`, `Running`, `Stale`, `Failed`, or `Waiting`) derived from terminal
events, captured timestamps, and a toolbar-controlled stale-update threshold.
Changing the threshold refreshes run cards, metric cards, comparison rows, and
usage telemetry state from the same normalized events.

Token usage is also treated as reported telemetry, not as a live counter. The
viewer classifies usage as `reported`, `partial`, `pending`, or `missing` so
running traces do not look broken before Codex emits a usage object, and
completed traces without usage are clearly marked as unreported.
The current aggregation contract is `sum_usage_objects`: every numeric field in
each `usage` object is treated as an event-delta report and summed. Existing
dogfood `codex-run-*` traces only carry one terminal usage object, while the
demo subagent trace intentionally carries per-agent plus terminal usage objects
that are additive. If a future Codex JSONL shape proves that multi-turn usage
objects are cumulative snapshots, producers should switch this contract to an
explicit latest-value mode instead of silently changing totals.

## Live Server

`codex_trace_lens.server.live` watches the configured trace directory plus the
embedded viewer assets, regenerates `index.html`, and exposes `/events` for
server-sent refresh signals. `scripts/serve_codex_trace_ui.py` is a
compatibility wrapper. Path defaults and shared normalization helpers live in
`codex_trace_lens.server.paths` and `codex_trace_lens.server.utils`. The live
server should stay stateless except for the current file signature, render
metadata, and health state. Rollout turn parsing and planner-artifact evidence
helpers live under `codex_trace_lens.server` so the HTTP entry script does not
own those contracts directly. The live server tracks all matching file
signatures for freshness, but parses and embeds only the newest `max_runs`
files unless unlimited mode is requested.
When used through `ctlens`, the watched directory is the global Trace Lens store
rather than a repository-local `logs/codex-runs` directory. The server binds to
localhost by default and rejects non-local Host headers because the live viewer
can expose sensitive local trace content.

The live UI now separates run indexes from run details. The served HTML embeds
only viewer shell metadata, then the browser loads `/api/runs` for lightweight
run cards and `/api/run/<source>` for the selected run's full events. Static
HTML renders still embed full events so snapshots remain portable. This v2
split keeps the global dashboard usable as the trace store grows. The index can
mix captured `codex-run-*.jsonl` traces with `thread:<codex-thread-id>` sources
from the read-only Codex Desktop registry. The registry in
`~/.codex/state_5.sqlite.threads` is the primary source for sidebar identity,
project grouping, title, recency, and rollout path. Rollout JSONL files under
`~/.codex/sessions` are treated as lazy-loaded evidence/detail for those
threads, not as sidebar identity when a canonical thread exists. The server caps
rollout discovery to recent date directories and never writes to
`~/.codex/sessions`.

Rollout detail loading converts `session_meta` and the latest
`token_count.info.total_token_usage` snapshot into synthetic normalized events.
For a parent thread, child rollout files with matching
`source.subagent.thread_spawn.parent_thread_id` are rendered as synthetic
subagent start/stop spans so the dashboard can show per-agent tokens without
loading raw conversation content. This importer uses a latest cumulative
token-snapshot contract, not the captured-trace `sum_usage_objects` contract.

## Performance Analysis

`codex_trace_lens.analysis.performance` produces machine-readable JSON for
later dashboards and benchmark reviews. The current export uses
`schema_version = codex.trace.performance.v1`, with a stable `run` block,
aggregate `metrics`, and usage telemetry state while retaining legacy top-level
arrays for compatibility. It should prefer stable metrics that can survive
partial traces:

- total trace duration;
- static lifecycle state (`completed`, `failed`, `running`, or `waiting`);
- actor windows;
- subagent spans, including `run_ms` only when completed `wait` evidence exists
  and `close_lag_ms` when both completed `wait` and `close_agent` timestamps
  exist, plus subagent lifecycle states such as `completed_open`,
  `completed_closed`, and `closed_unwaited`;
- command durations;
- idle gaps;
- token usage when Codex reports it.

`codex_trace_lens.analysis.compare` consumes JSONL traces or existing
performance JSON and emits `schema_version = codex.trace.performance.compare.v1`.
It provides compact per-run rows, aggregate totals, and leader records for slow
or expensive runs so future UI and weekly review workflows have one comparison
contract to consume. The comparison CLI also accepts prior comparison JSON
exports, including viewer-downloaded snapshots, so historical rollups can be
composed without requiring every original trace file to remain available.
Lifecycle hygiene counts also become row flags (`completed-open`,
`orphaned-agent`, `closed-unwaited`, and `close-lagged`) so premature close or
unconsumed sidecar results are visible before weekly scorecard aggregation.

`codex_trace_lens.analysis.trends` consumes comparison snapshots and emits
`schema_version = codex.trace.performance.trends.v1`. It is intentionally a thin
rollup layer: comparison JSON remains the row-level contract, while trends JSON
tracks snapshot totals and deltas for weekly review or future dashboard panels,
including flagged-run counts and per-code flag counts derived from the
comparison rows. Comparison rows also carry run-level `coordination_mode`,
reviewer outcome counters, and delegated-verification counters so downstream
scorecards can stay row-contract driven.

`codex_trace_lens.analysis.scorecard` consumes comparison rows and emits
`schema_version = codex.trace.delegation_scorecard.v1`. It reports only metrics
already supported by canonical comparison rows. Reviewer outcomes and delegated
verification counts are populated when wait results expose machine-readable
agent status text. `quality_gates.premature_close_count` mirrors closed-without-
wait evidence because that state can silently invalidate a declared review or
verification gate. Lifecycle hygiene is populated from canonical subagent
wait/close evidence. `parallel_effectiveness.main_thread_token_share` is a
nullable coordination-load proxy: Desktop rollout sources can eventually expose
main/subagent token split, while wrapper exec traces may remain aggregate-only.
`delegation_fit` records conservative overdelegation and underdelegation
candidates. In v1 it computes `small_task_delegated_count` and
`review_gate_missing_candidate_count` from comparison rows. Scout and
recipe-chain opportunity counts, plus `reasonable_delegation_count`, stay null
until file-touch evidence, recipe labels, or explicit decision records are
available.
Dogfood sampling periods should be recorded as scorecard interventions so high
delegation rates are interpreted as experimental input, not automatic evidence
that the efficient default should become more aggressive.
`parallel_write` records whether work-package and write-lease discipline is
available for a run. It is nullable until comparison rows expose declared
package counts, write leases, observed write conflicts, main-thread unplanned
edits, and review-after-parallel-write evidence.
Matrix deviations and planner drift remain explicit null fields until decision
records, matrix recommendation snapshots, and declared planner artifacts exist.

`codex_trace_lens.analysis.metrics_bundle` emits
`schema_version = codex.trace.metrics_bundle.v1` for local self-tuning and
manual opt-in sharing. It is aggregate-only: no raw traces, row-level comparison
records, prompts, tool output, paths, project names, or thread ids are allowed
inside the contract.

`estimated_spawn_overhead_tokens` is a trend estimator, not a measured pure
spawn fee. It is computed as the ordinary least-squares slope of total tokens
against subagent count across comparison rows. That slope is best read as an
upper-bound marginal token signal: it can include real work performed by
subagents and workload-mix confounding, because larger tasks may both spawn more
agents and consume more tokens. Use it to watch direction and magnitude over
similar workloads, not as an absolute billing or context-cost truth. Controlled
0/1/2-spawn probe runs should be used as the clean calibration source after
Codex version changes.

## Quality Contract

`scripts/check.py` is split into `quick`, `core`, and `full` levels. `core` is
the shared local and CI product-contract gate; `quick` is for short viewer/model
feedback while iterating; `full` adds browser smoke. New product behavior should
add a fixture or assertion at the smallest level that protects the contract: use
`quick` for pure viewer semantics such as Execution Timeline lane grouping,
`core` for parser/export/performance contracts, and `full` for browser-only
interaction or rendering regressions.

`codex_trace_lens.contract_validation` validates the durable JSON contracts
for performance, comparison, trends, planner artifacts, delegation scorecards,
and metrics bundles. It checks required fields, numeric invariants, totals,
deltas, privacy guard fields, and leader records so analysis exports fail loudly
when producers drift.
