# Quality Gates

`scripts/check.py` provides the canonical local and CI quality gates.

Gate levels:

- `quick`: JavaScript syntax plus focused viewer/model unit tests. Use while
  iterating on the UI.
- `core`: the default local and CI product-contract gate.
- `full`: `core` plus the Playwright browser smoke.

The default `core` gate currently verifies:

- JavaScript syntax for the embedded viewer.
- Python unit tests.
- Static HTML rendering from the sanitized demo trace.
- Markdown/Mermaid report generation from the sanitized demo trace.
- Performance summary JSON generation from the sanitized demo trace.
- Cross-run performance comparison JSON generation from sanitized inputs.
- Contract validation for `codex.trace.performance.v1` and
  `codex.trace.performance.compare.v1` and
  `codex.trace.performance.trends.v1` JSON.
- Contract validation for planner artifacts and delegation scorecards.
- Aggregate metrics bundle generation and contract validation.
- Trend summary generation from validated comparison JSON snapshots.
- Delegation scorecard generation from validated comparison JSON rows.
- Flagged-run totals and trend deltas checked for internal consistency.
- Per-code `flag_counts` totals and trend deltas checked when present.
- Optional `slow_path` attribution and `target_index` links checked when
  comparison rows include them.
- Render and comparison checks for sanitized malformed, partial, and
  in-progress fixture traces.
- Subagent span phase split (`run_ms` and `close_lag_ms`) plus lifecycle state
  (`completed_open`, `completed_closed`, `orphaned`, and `closed_unwaited`)
  checked in analyzer, comparison rows, scorecards, and browser smoke.
- Basic output content checks so generated artifacts are not empty shells.

Run it before pushing:

```powershell
python .\scripts\check.py
```

For fast viewer feedback while iterating:

```powershell
python .\scripts\check.py --level quick
```

For browser-level UI smoke after visible viewer changes:

```powershell
python .\scripts\check.py --level full
```

The optional browser smoke is intentionally outside the default CI gate until a
stable browser runtime is guaranteed everywhere. It checks the rendered HTML in
Playwright: dashboard load, metric/comparison panels, search filtering,
stale-threshold lifecycle refresh, flagged comparison filtering, view-preset
panel switching, comparison JSON download with performance flags, trends JSON
import, Run Diagnostics evidence in the Inspector, `Show Event` diagnostic
jumps back into the timeline, exported `flag_counts`, Top flag trend insight,
subagent run split in the performance panel, desktop/mobile reloads, and console
health. Use
`--skip-browser-if-unavailable` only for environments where the browser runtime
is known to be optional.

Generated artifacts should go into temporary directories or ignored `logs/`
paths. Real traces may contain local paths, prompts, and command output, so do
not commit raw `logs/codex-runs/*.jsonl` unless they have been sanitized into
`examples/`.
