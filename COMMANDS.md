# Command Catalog

Use this as the command entry point for the standalone `codex-trace-lens`
repository. Keep detailed examples in `docs/USAGE.md`; keep release procedure in
`docs/PUBLIC_RELEASE_PLAN.md`.

## Installed CLI

```powershell
ctlens doctor
ctlens open
ctlens run --permission-profile inspect --prompt "YOUR TASK"
ctlens export-metrics -o trace-lens-metrics.json
ctlens export-metrics --include-codex-sessions --since-days 7 -o trace-lens-weekly-metrics.json
ctlens providers probe
```

`ctlens` uses the platform-local Trace Lens home by default and resolves bundled
runtime assets when installed from a deployable package.

External weekly report jobs should call `ctlens export-metrics` rather than an
in-repo report generator. Use `--include-codex-sessions` when the week includes
ordinary Codex Desktop work, because wrapper `runs/` and Desktop rollout
sessions are separate data sources.

## Source-Checkout Development

```powershell
python -m pip install -e .
python scripts/render_codex_trace_ui.py examples/demo-subagent-run.jsonl -o logs/codex-runs/index.html
python scripts/build_delegation_scorecard.py logs/codex-runs/performance-comparison.json -o logs/codex-runs/delegation-scorecard.json
python scripts/build_metrics_bundle.py logs/codex-runs/performance-comparison.json -o logs/codex-runs/metrics-bundle.json
```

Commands under `scripts/` assume a source checkout. Prefer `ctlens` for ordinary
dashboard and capture workflows.

## Quality Gates

```powershell
python scripts/check.py --level quick
python scripts/check.py --level core
python scripts/check.py --level full --skip-browser-if-unavailable
python scripts/check_public_hygiene.py
```

Use `quick` while iterating, `core` before pushing ordinary changes, and `full`
after visible viewer changes or before release candidates.

## Packaging Smoke

```powershell
python scripts/smoke_packaged_install.py
```

Run this before advertising a tag for `pipx install`; it verifies a non-editable
install can find bundled scripts and viewer assets without `CODEX_TRACE_LENS_REPO`.
