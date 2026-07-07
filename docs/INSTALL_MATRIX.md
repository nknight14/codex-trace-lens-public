# Install And Runtime Matrix

This matrix defines what a new machine should be able to do after installing a
deployable Trace Lens package.

## Supported Runtime Paths

| Scenario | Expected result | Covered by |
| --- | --- | --- |
| Non-editable install on Windows | `ctlens doctor`, packaged `serve`, and `run --dry-run` work without `CODEX_TRACE_LENS_REPO` | CI packaged smoke |
| Non-editable install on Ubuntu/Linux | `ctlens doctor`, packaged `serve`, and `run --dry-run` work without `CODEX_TRACE_LENS_REPO` | CI packaged smoke |
| macOS install | Same contract as Linux, using `~/.local/share/codex-trace-lens` unless overridden | release checklist/manual until CI covers it |
| Source checkout | `python -m pip install -e .`, `python scripts/check.py --level core`, and script-level tools work | CI core gate |
| No Codex CLI on `PATH` | `ctlens doctor` warns; dashboard and Desktop-session viewing can still work | CLI unit tests |
| No Node/browser runtime | `ctlens doctor` warns about Node; core runtime can still work, browser smoke may be skipped explicitly | doctor output and full-gate skip flag |
| Codex Desktop rollout format drifts | `ctlens doctor` warns from the latest-session format canary before panels silently go empty | CLI unit tests |

## First-Run Preflight

Run this on a new machine before tracing real work:

```powershell
ctlens doctor
ctlens open
ctlens run --dry-run --no-open --prompt "Install smoke."
```

`ctlens doctor` treats missing packaged resources and unwritable Trace Lens
stores as hard failures. Missing optional developer/runtime tools such as
`codex` or `node` are warnings so a machine can still use the dashboard for
read-only Desktop-session inspection. It also reports wrapper-run counts,
Desktop-session counts, and a latest-session rollout format canary so data-source
gaps are visible before weekly aggregation.

## Release Acceptance

Before advertising a tag for `pipx install`, the release commit must pass:

```powershell
python scripts/check.py --level core
python scripts/smoke_packaged_install.py
```

The packaged smoke intentionally runs installed commands from a temporary
directory rather than from the source checkout. It starts a packaged live server,
checks `/api/health`, terminates the process tree, and then runs `ctlens run
--dry-run` without `CODEX_TRACE_LENS_REPO`.
