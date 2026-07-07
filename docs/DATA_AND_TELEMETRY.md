# Data And Telemetry

Trace Lens is local-first. It may read local Codex traces and Desktop rollout
metadata, but it must not upload raw traces, prompts, tool output, screenshots,
file paths, project names, thread ids, provider config, or secrets by default.

## Data Tiers

| Tier | Examples | Sharing rule |
| --- | --- | --- |
| `raw_private` | JSONL traces, Desktop sessions, prompts, tool output, screenshots, provider config | Never upload automatically. Do not commit. |
| `derived_local` | performance JSON, comparison rows, trends, scorecards | Keep local by default; may still contain source labels or row-level metadata. |
| `aggregate_shareable` | `codex.trace.metrics_bundle.v1` | Manual opt-in sharing only; contains aggregate counts, rates, percentiles, and recommendations. |
| `public_evidence` | sanitized fixtures and checked-in release scorecards | Commit only after privacy review and provenance notes. |

## Allowed Aggregate Fields

`metrics_bundle.v1` may include:

- Trace Lens version, schema version, generated timestamp, and privacy level.
- Coarse environment metadata: OS family, Python major/minor version, install
  kind when known.
- Run sample size and aggregate counts.
- Counts, rates, percentiles, and totals for delegation, parallel efficiency,
  token usage, reviewer outcomes, verification outcomes, lifecycle hygiene,
  usage states, lifecycle states, coordination modes, and flag codes.
- Nullable coordination-load fields such as `main_thread_token_share` when the
  source can expose main/subagent token split; aggregate-only sources should
  keep the value null with an explicit missing reason.
- Aggregate `delegation_fit` counts, such as small delegated runs and heavy
  `main-only` runs that had no reviewer outcome. The shareable bundle must not
  include the row ids, labels, paths, or prompts behind those candidates.
- Recommendation codes and short generic summaries derived from aggregate
  metrics.

## Forbidden Fields

Aggregate bundles must not include:

- raw event objects, prompts, final messages, tool output, command text, or
  stack traces;
- raw file paths, usernames, project names, thread ids, email addresses, or
  screenshots;
- row-level comparison records, run ids, source names, labels, or timestamps;
- provider names tied to local secrets, API keys, key-file paths, or local
  provider config.

The validator enforces the aggregate bundle shape with
`source.contains_raw_trace = false` and `source.contains_row_level_data = false`.

## Local Self-Tuning

Users should be able to optimize Trace Lens locally without sharing data:

```powershell
ctlens export-metrics -o trace-lens-metrics.json
```

For an external weekly report runner, use the same aggregate interface with a
time window and explicit Desktop-session inclusion:

```powershell
ctlens export-metrics --include-codex-sessions --since-days 7 -o trace-lens-weekly-metrics.json
```

This command still emits only `codex.trace.metrics_bundle.v1`; it does not
archive scorecards or trends inside the project. Wrapper captures under the
Trace Lens `runs/` directory and Codex Desktop rollout sessions are counted as
separate local data sources, so weekly tooling should include both when it wants
ordinary Desktop work represented.

The exported bundle includes aggregate recommendations such as:

- add stable delegated-worker `VERIFICATION: PASS - <command>` or
  `VERIFICATION: FAIL - <reason>` markers when outcomes are mostly unknown;
- close consumed agents when lifecycle hygiene issues appear;
- reduce serial waiting or batch small tasks when delegation is common but
  median parallel efficiency is low.
- consider defaulting similar heavy `main-only` runs to reviewer sidecars when
  aggregate `review_gate_missing_candidate_count` is non-zero.

Future `ctlens tune` work should consume the same aggregate bundle and write
local-only tuning suggestions or config patches.

## Manual Sharing

External users may manually share an aggregate bundle after inspecting it:

```powershell
ctlens export-metrics -o trace-lens-metrics.json
python scripts/validate_codex_trace_contracts.py trace-lens-metrics.json
```

Shared bundles are useful for tuning default thresholds and delegation matrix
wording across machines. They are not a substitute for a privacy review when a
user wants to share richer artifacts.

## Automatic Telemetry

Automatic telemetry is not implemented. If it is added later, it must be:

- disabled by default;
- explicit opt-in with a preview of the next upload payload;
- limited to the aggregate schema or a stricter successor;
- revocable with a local disable command;
- documented in README, this file, and release notes before shipping.
