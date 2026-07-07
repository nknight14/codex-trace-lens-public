# Five Minute Tutorial

This path gets from install to a useful local dashboard without sharing data.

## 1. Check The Install

```powershell
ctlens doctor
```

Expected shape:

- packaged runtime assets are present;
- the Trace Lens home and runs directory are writable;
- the live server state is either healthy or absent;
- `codex` is found if you want to run `ctlens run`;
- Codex Desktop sessions are found, or the warning explains how to generate data.

Run `ctlens doctor --show-paths` only when you need full local paths for your
own troubleshooting.

## 2. Open The Demo Dashboard

From a source checkout:

```powershell
python scripts/render_codex_trace_ui.py examples/demo-subagent-run.jsonl -o logs/codex-runs/demo.html
```

Open the generated HTML file in your browser. In an installed package, prefer
the live dashboard:

```powershell
ctlens open
```

The live dashboard reads the platform-local Trace Lens store and recent Codex
Desktop sessions.

## 3. Capture One Traced Run

In a repository you are comfortable inspecting:

```powershell
ctlens run --permission-profile inspect --prompt "Summarize this repo and list the Trace Lens commands."
```

When the run finishes, `ctlens` prints a local dashboard link. The captured JSONL
stays in your local Trace Lens store.

## 4. Build A First Scorecard

If you have comparison rows:

```powershell
python scripts/build_delegation_scorecard.py logs/codex-runs/performance-comparison.json -o logs/codex-runs/delegation-scorecard.json
```

For shareable aggregate tuning data:

```powershell
ctlens export-metrics -o trace-lens-metrics.json
python scripts/validate_codex_trace_contracts.py trace-lens-metrics.json
```

Read the scorecard first as a local mirror: delegation rate, parallel
efficiency, reviewer outcomes, verification outcomes, and lifecycle hygiene.
Treat `closed-unwaited` or `premature_close_count` as a process failure signal,
not as a normal cleanup detail.
