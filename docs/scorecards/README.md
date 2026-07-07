# Scorecard Baselines

This directory stores checked-in delegation scorecard baselines used as release
and dogfood anchors.

## 2026-07-07 v0.2.0 Baseline

The JSON metadata records the scorecard generator commit used to produce the
numbers. The `v0.2.0` tag is the release/archive anchor for this baseline; it may
point at a later documentation commit than the generator commit. Treat the pair
as provenance, not as a contradiction.

- `2026-07-07-wrapper-baseline.json`: repository wrapper captures from
  `logs/codex-runs/*.jsonl`. These rows are suitable for future wrapper-capture
  trend comparisons.
- `2026-07-07-desktop-multi-agent-baseline.json`: latest local Codex Desktop
  rollout sessions selected for `multi_agent_v1` evidence. This selection is
  intentionally biased toward delegated sessions, so its `delegation_rate`
  should not be trended.
- `2026-07-07-baseline-summary.json`: compact comparison of the two baselines.

Initial readings:

- wrapper captures show `average_parallel_efficiency = 1.2119`, the first
  positive measured signal that scripted delegation can buy wall-clock overlap;
- Desktop multi-agent sessions show `reviewer_fix_required_rate = 0.5` across
  8 reviewer outcomes, a first baseline for reviewer gate value;
- delegated verification remains mostly unknown until workers emit stable
  machine-readable `VERIFICATION: PASS - <command>` or
  `VERIFICATION: FAIL - <reason>` markers;
- `premature_close_count = 0` in the archived baseline files because no
  closed-without-wait evidence was present in those inputs;
- `main_thread_token_share = null` because comparison rows do not yet expose a
  source-specific main/subagent token split. Desktop rollout sources can support
  this later; wrapper captures may remain aggregate-only.
- `quota_economics` is subscription-quota analysis, not a cash-savings claim.
  It stays nullable unless comparison rows expose role/model token split; an
  optional local weight file can estimate quota burn. See
  `docs/delegation-economics.md`.

## Dogfood Intervention Log

- 2026-07-07: delegation protocolization landed, including handoff files,
  result markers, and the nullable `main_thread_token_share` proxy.
- 2026-07-07: default delegation flipped only for recipe-covered chain tasks,
  scout tasks that would require the main thread to read more than about three
  files, and non-trivial independent review tasks. Trend interpretation should
  watch `main_wait_blocked_ms`, `parallel_efficiency`,
  `reviewer_fix_required_rate`, and `premature_close_count` before broadening
  the default.
- 2026-07-07: `delegation_fit` started as scorecard and viewer diagnostics.
  The first computable signals are `small_task_delegated_count` and
  `review_gate_missing_candidate_count`. Scout, recipe-chain, and reasonable
  delegation counts remain nullable until comparison rows expose read-breadth,
  decision-record, or recipe-label evidence.
- 2026-07-07: work-package and write-lease protocol started. Scorecards expose
  a nullable `parallel_write` group so future runs can track declared packages,
  write leases, conflicts, main-thread unplanned edits, and review coverage for
  parallel writes without adding row-level data to shareable bundles.
- 2026-07-07: `data_collection` scheduler profile started for dogfood sampling.
  During this intervention, non-trivial safe tasks should spawn at least one
  sidecar unless a `not_delegated_reason` is recorded. Trend interpretation
  should treat delegation rate as intentionally inflated and focus instead on
  `parallel_efficiency`, `main_wait_blocked_ms`, `small_task_delegated_count`,
  `reviewer_fix_required_rate`, `premature_close_count`,
  `write_conflict_count`, `main_unplanned_edit_count`, and `delegation_fit`.
- 2026-07-07: `delegation-heavy-dogfood` became the human-facing name for the
  `data_collection` intervention. Scorecards expose a nullable
  `delegation_protocol` group for policy, work-package source, and scout-draft
  counters. Keep these fields nullable until comparison rows carry explicit
  decision records; do not infer accepted scout drafts from subagent presence
  alone.
  Weekly reports can tag the intervention with
  `python scripts/build_delegation_scorecard.py ... --delegation-policy delegation-heavy-dogfood`.
