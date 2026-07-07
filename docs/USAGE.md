# Usage Guide

This guide keeps detailed commands out of the README while preserving the
operational reference for local development and dogfooding.

## Command Surfaces

`ctlens` is the installed-user surface. It works from any working directory and
uses the platform-local Trace Lens home by default. Commands under `scripts/`
are source-checkout developer tools; use them when you need static rendering,
contract generation, focused tests, or a lower-level server flag that is not yet
exposed on `ctlens`.

## Live Dashboard

Open or foreground the global dashboard:

```powershell
ctlens open
```

Disable Desktop rollout import with the lower-level source-checkout server:

```powershell
python scripts/serve_codex_trace_ui.py --no-sessions
```

Limit imported Desktop sessions to selected project labels:

```powershell
ctlens open --include-project "my-project"
```

`CODEX_TRACE_LENS_INCLUDE_PROJECTS` may hold a comma-separated project list.
This is a server-side filter: hidden Desktop sessions are not loaded until the
server restarts without the filter. Controlled `ctlens run` traces remain
available.

The live server exposes:

- `http://127.0.0.1:8765/`
- `http://127.0.0.1:8765/health`
- `http://127.0.0.1:8765/api/health`
- `http://127.0.0.1:8765/api/runs`
- `http://127.0.0.1:8765/api/run/<source>`

## Capture A Codex Run

Use the packaged launcher from any working directory:

```powershell
ctlens run --permission-profile inspect --prompt "Inspect this repo and summarize the Trace Lens commands."
```

Run the lower-level wrapper directly from a source checkout:

```powershell
python scripts/invoke_codex_traced.py --prompt "Inspect this repo." --permission-profile inspect
```

On Linux/macOS:

```bash
python scripts/invoke_codex_traced.py --prompt "Inspect this repo." --permission-profile inspect
```

Permission profiles:

- `inspect`: native `read-only` on Linux/macOS, advisory on Windows nested runs
- `edit`: native `workspace-write` on Linux/macOS, advisory on Windows nested runs
- `full`: `danger-full-access`

Use `--sandbox-probe` when validating a new machine. Probe results are cached by
platform, Codex version, and sandbox mode; add `--no-sandbox-probe-cache` to
force a fresh probe.

The older PowerShell wrapper remains only as a deprecated transition path:

```powershell
.\scripts\invoke-codex-traced.ps1 -Prompt "Inspect this repo." -PermissionProfile inspect
```

## Static Rendering

Static rendering is a source-checkout workflow. Installed `ctlens` users should
prefer the live dashboard unless they are intentionally producing a portable
HTML snapshot from repository scripts.

Render the included demo trace:

```powershell
python scripts/render_codex_trace_ui.py examples/demo-subagent-run.jsonl -o logs/codex-runs/index.html
```

Open the generated file:

```powershell
start logs/codex-runs/index.html
```

Run the lower-level source-checkout live server:

```powershell
python scripts/serve_codex_trace_ui.py --port 8765 --poll-seconds 0.5
```

Static rendering and the live server embed the newest 20 runs by default. Use
`--max-runs 0` for unlimited or `--max-runs N` for a larger historical page.

## Performance Analysis

The analysis and validation scripts are source-checkout tools. Their JSON
contracts are stable, but they are not exposed as separate installed console
scripts yet.

Generate a performance summary:

```powershell
python scripts/analyze_codex_trace_performance.py examples/demo-subagent-run.jsonl -o logs/codex-runs/demo-performance.json
```

Compare multiple runs or prior comparison exports:

```powershell
python scripts/compare_codex_trace_performance.py logs/codex-runs/codex-run-*.jsonl -o logs/codex-runs/performance-comparison.json
python scripts/compare_codex_trace_performance.py logs/codex-runs/codex-run-*.jsonl --format table
```

Summarize trends across comparison snapshots:

```powershell
python scripts/summarize_codex_trace_trends.py logs/codex-runs/*-comparison.json -o logs/codex-runs/performance-trends.json
python scripts/summarize_codex_trace_trends.py logs/codex-runs/*-comparison.json --format table
```

Build a delegation scorecard from comparison rows:

```powershell
python scripts/build_delegation_scorecard.py logs/codex-runs/performance-comparison.json -o logs/codex-runs/delegation-scorecard.json
```

The same command also accepts performance JSON or trace JSONL inputs, including
read-only Desktop rollout sessions exported under `~/.codex/sessions`.

Export an aggregate metrics bundle for local tuning or manual sharing:

```powershell
ctlens export-metrics -o trace-lens-metrics.json
python scripts/build_metrics_bundle.py logs/codex-runs/performance-comparison.json -o logs/codex-runs/metrics-bundle.json
```

The bundle uses `codex.trace.metrics_bundle.v1` and contains aggregate counts,
rates, percentiles, and recommendation codes only. It does not contain raw
events or row-level comparison data.

Validate generated contracts:

```powershell
python scripts/validate_codex_trace_contracts.py logs/codex-runs/demo-performance.json logs/codex-runs/performance-comparison.json logs/codex-runs/performance-trends.json logs/codex-runs/delegation-scorecard.json logs/codex-runs/metrics-bundle.json
```

## External Model Providers

Trace Lens can store local provider key-file paths for controlled probes and
small direct model calls. The keys stay outside the repository; the local config
only stores paths under the platform-local Trace Lens home.

Configure local key-file paths:

```powershell
ctlens providers configure-local `
  --deepseek-key-file C:\path\to\deepseek-key.txt `
  --openai-key-file C:\path\to\openai-key.txt
```

Generic provider entries can be configured the same way without changing the
CLI parser:

```powershell
ctlens providers configure-local --provider localai --api-key-file C:\path\to\localai-key.txt
```

Probe without printing secrets:

```powershell
ctlens providers probe
```

Run a small provider call:

```powershell
ctlens providers call --provider deepseek --prompt "Reply OK." --max-output-tokens 16
ctlens providers call --provider openai --prompt "Reply OK." --max-output-tokens 16
```

Provider boundaries:

- `openai` uses the OpenAI Responses API and is suitable for API-only GPT models
  or future API-only modalities.
- `deepseek` uses OpenAI-compatible `chat/completions`; keep it on
  `ctlens providers call --provider deepseek` unless Codex exposes a compatible
  custom-provider wire path.
- Additional providers should define `base_url`, `wire_api`, and
  `default_model` in the local provider config; key files stay outside the repo.

## Quality Gates

Default core gate:

```powershell
python scripts/check.py
```

Fast local feedback:

```powershell
python scripts/check.py --level quick
```

Full browser smoke:

```powershell
python scripts/check.py --level full
```

Narrow checks:

```powershell
node --check tools/codex-trace-viewer/app.js
python -m unittest discover -s tests
```

Set `CODEX_TRACE_NODE`, `CODEX_TRACE_NODE_MODULES`, or
`PLAYWRIGHT_NODE_MODULES` when Node or Playwright are outside `PATH`.
