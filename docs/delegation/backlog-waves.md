# Delegation Backlog Waves

This file keeps ready-to-dispatch packages for `delegation-heavy-dogfood`.
Pick at most one background writer at session start unless a plan declares
disjoint write leases. Refresh packages as they are completed; stale packages
are worse than no package because they create false confidence.

## Package Shape

```text
id: <ascii-task-id>
work_package_source: backlog_wave
role: <mech-executor | explorer | reviewer | virtual-role>
lease:
- <allowed write/read path>
forbidden:
- <paths or state that must not be touched>
dod:
- <observable completion criterion>
verify:
- <focused command>
delegation_reason: <recipe_chain | mechanical_sync | validation_matrix | review_gate>
status: ready | blocked | done | retired
```

## Ready Candidates

### viewer-app-split-render-01

```text
id: viewer-app-split-render-01
work_package_source: backlog_wave
role: mech-executor
lease:
- tools/codex-trace-viewer/app.js
- tools/codex-trace-viewer/viewer-render.js
- tests/test_trace_viewer_app_js.py
forbidden:
- codex_trace_lens/server/
- docs/scorecards/
dod:
- Move one cohesive render helper cluster from app.js into viewer-render.js.
- Keep exported helper names stable for existing tests.
verify:
- python -m unittest tests.test_trace_viewer_app_js
delegation_reason: recipe_chain
status: ready
```

### docs-scorecard-protocol-sync-01

```text
id: docs-scorecard-protocol-sync-01
work_package_source: backlog_wave
role: mech-executor
lease:
- docs/DELEGATION_PLAYBOOK.md
- docs/scorecards/README.md
- docs/ARCHITECTURE.md
forbidden:
- codex_trace_lens/
- tests/
dod:
- Keep delegation protocol, scorecard, and architecture docs aligned.
- Do not introduce new mandatory metrics without contract support.
verify:
- rg -n "delegation_protocol|delegation-heavy-dogfood|data_collection" docs
delegation_reason: mechanical_sync
status: ready
```

### scorecard-protocol-contract-01

```text
id: scorecard-protocol-contract-01
work_package_source: backlog_wave
role: mech-executor
lease:
- codex_trace_lens/analysis/scorecard.py
- codex_trace_lens/analysis/metrics_bundle.py
- codex_trace_lens/contract_validation.py
- tests/test_validate_codex_trace_contracts.py
- tests/test_build_metrics_bundle.py
forbidden:
- tools/codex-trace-viewer/
- codex_trace_lens/server/
dod:
- Add nullable protocol fields without requiring row-level evidence that traces
  do not yet expose.
- Lock validator and metrics-bundle behavior with focused tests.
verify:
- python -m unittest tests.test_validate_codex_trace_contracts tests.test_build_metrics_bundle
delegation_reason: validation_matrix
status: ready
```

## Completion Notes

When a package completes, record the final status in the task closeout, not in
this file during ordinary execution. This file is a dispatch shelf, not a log.
Completed package evidence belongs in the trace, scorecard archive, commit
message, or retrospective.
