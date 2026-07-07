# Codex Trace Lens

Codex Trace Lens is a local-first dashboard for understanding Codex Desktop
threads, `codex exec --json` traces, subagent delegation, token use, and
execution evidence.

It is built for one practical question: **what happened in this Codex session,
where did time and tokens go, and did delegation actually help?**

![Codex Trace Lens desktop thread dashboard](docs/assets/trace-lens-hero.png)

## What It Shows

- Codex Desktop threads grouped by project, read from local Codex metadata.
- Thread turns, selected-turn evidence, and execution timelines.
- Main, explorer, mech-executor, reviewer, tool, and file-change activity lanes.
- Per-agent model, reasoning effort, and token summaries when Codex records them.
- Captured `ctlens run` traces with permission-profile and sandbox evidence.
- Performance comparison, trend snapshots, diagnostics, and Markdown export.
- Project visibility filters for screenshot-safe local browsing.

Trace Lens never writes into `~/.codex/sessions`; Desktop rollout import is
read-only. Captured Trace Lens runs are stored in the platform-local Trace Lens
home unless you override it.

## Quick Start

Install from a deployable release tag with `pipx`:

```powershell
pipx install "git+https://github.com/nknight14/codex-trace-lens.git@<tag>"
```

Use a tag whose release notes include the packaged-runtime smoke. The
`v0.2.0` tag is the first scorecard baseline anchor; the runtime-asset packaging
work landed after that tag on the `0.2.1` development line.

For local development from this checkout:

```powershell
python -m pip install -e .
```

If your Python user Scripts directory is not on `PATH`, or if you installed
without `pipx`, replace `ctlens` with `python -m codex_trace_lens.cli`.

Check the install:

```powershell
ctlens doctor
```

`ctlens doctor` verifies packaged runtime assets, Trace Lens store writability,
wrapper-run counts, Codex Desktop session counts, a latest-session format
canary, server state, preferred-port status, and optional `codex`/`node`
availability.
See [Install And Runtime Matrix](docs/INSTALL_MATRIX.md) for the cross-machine
preflight contract.
For a short path from install to first scorecard, see the
[Five Minute Tutorial](docs/FIVE_MINUTE_TUTORIAL.md).

Open the live dashboard:

```powershell
ctlens open
```

Capture a traced Codex task:

```powershell
ctlens run --permission-profile inspect --prompt "Inspect this repo and summarize the Trace Lens commands."
```

The launcher prints a local deep link such as
`http://127.0.0.1:8765/?run=codex-run-...jsonl` when a captured run finishes.

External weekly summaries can use the aggregate local interface without adding a
project-owned report generator:

```powershell
ctlens export-metrics --include-codex-sessions --since-days 7 -o trace-lens-weekly-metrics.json
```

Default run stores:

- Windows: `%LOCALAPPDATA%\codex-trace-lens\runs`
- Linux/macOS: `~/.local/share/codex-trace-lens/runs`

Override with `CODEX_TRACE_LENS_HOME` or `CODEX_TRACE_LENS_RUNS_DIR`.

## Recommended Codex Delegation Setup

Trace Lens is most useful when Codex delegates work in a consistent, observable
way. This starter setup keeps the main thread responsible for judgment while
offloading bounded exploration, mechanical implementation, and review.

Put agent profiles in `$CODEX_HOME/agents/` or a repository-local
`.codex/agents/` directory.

```toml
# explorer.toml
name = "explorer"
description = "Read-only codebase or trace exploration with file:line evidence."
model = "gpt-5.4-mini"
model_reasoning_effort = "low"
sandbox_mode = "read-only"
```

```toml
# mech-executor.toml
name = "mech-executor"
description = "Mechanical, clearly scoped implementation with verification."
model = "gpt-5.4-mini"
model_reasoning_effort = "medium"
developer_instructions = """
End the final message with one standalone line:
VERIFICATION: PASS - <command or evidence>
or:
VERIFICATION: FAIL - <reason>
"""
```

```toml
# reviewer.toml
name = "reviewer"
description = "Independent read-only review of diffs and verification evidence."
model = "gpt-5.4"
model_reasoning_effort = "high"
sandbox_mode = "read-only"
```

Adjust model names to whatever your Codex account supports. The important
routing rule is stable: cheap agents may execute and explore; stronger agents or
the main thread make design, release, security, and acceptance decisions.

Add a short global rule to `$CODEX_HOME/AGENTS.md` so delegation is easy to
trigger:

```markdown
## Subagent Delegation Strategy

- Treat explicit phrases such as "use subagents", "spawn agent",
  "dogfood Trace Lens", "parallelize this", or "ask reviewer/explorer" as
  permission to use a bounded delegated workflow when useful.
- Use `explorer` for read-heavy discovery, `mech-executor` for scoped
  mechanical changes with verification, and `reviewer` for independent review.
- Require delegated workers to end with `VERIFICATION: PASS - <command>` or
  `VERIFICATION: FAIL - <reason>` so Trace Lens can count verification
  outcomes.
- Keep design judgment, public release decisions, security-sensitive work, and
  secret handling in the main thread.
- Accept delegated work based on diff plus verification evidence, not on the
  subagent's self-report.
- Batch small same-kind subtasks into one delegation by default.
- Treat completed-but-open agents as still occupying coordination capacity;
  close them after their diff/evidence is accepted or rejected.
- When the work is independent and mostly read-only, local resources are idle,
  and wall-clock speed matters, use a bounded burst of extra explorers. Keep
  writers and heavy browser/test commands limited.
```

Model routing should be difficulty-aware: use mini agents for read-only
discovery and strongly tested mechanical edits, stronger models for difficult
implementation or independent review, and the main thread for durable product,
release, security, and secret-handling decisions.

For the broader routing model, see
[Adaptive Delegation Strategy](docs/adaptive-delegation-strategy.md). For
phase-by-phase operating templates, including non-code tasks, see
[Delegation Playbook](docs/DELEGATION_PLAYBOOK.md).

## Common Commands

Installed `ctlens` commands:

| Goal | Command |
| --- | --- |
| Open dashboard | `ctlens open` |
| Check install | `ctlens doctor` |
| Capture a run | `ctlens run --permission-profile inspect --prompt "..."` |
| Export aggregate metrics | `ctlens export-metrics -o trace-lens-metrics.json` |
| Configure provider keys | `ctlens providers configure-local --provider <name> --api-key-file <path>` |
| Probe providers | `ctlens providers probe` |

Source-checkout developer commands:

| Goal | Command |
| --- | --- |
| Render demo HTML | `python scripts/render_codex_trace_ui.py examples/demo-subagent-run.jsonl -o logs/codex-runs/index.html` |
| Build delegation scorecard | `python scripts/build_delegation_scorecard.py logs/codex-runs/performance-comparison.json -o logs/codex-runs/delegation-scorecard.json` |
| Core quality gate | `python scripts/check.py` |
| Fast local gate | `python scripts/check.py --level quick` |
| Browser smoke gate | `python scripts/check.py --level full` |
| Public hygiene gate | `python scripts/check_public_hygiene.py` |

More detailed command examples are in [Usage Guide](docs/USAGE.md).

## Privacy

Trace Lens is local-first, but it can surface sensitive Desktop thread titles,
paths, prompts, screenshots, and token summaries. Before sharing output:

- use project filters in the sidebar or `ctlens open --include-project <name>`;
- run `ctlens doctor` without `--show-paths` for redacted diagnostics;
- sanitize screenshots and generated reports;
- keep API key files outside the repository;
- do not commit local Trace Lens stores, rollout files, or provider config.
- share only aggregate metrics bundles unless richer artifacts have been
  explicitly sanitized.
- run `python scripts/check_public_hygiene.py` before public release work.

See [PRIVACY.md](PRIVACY.md) for the user-facing privacy commitment and
[Public Release Plan](docs/PUBLIC_RELEASE_PLAN.md) for the release privacy
checklist.

## Documentation

| Topic | Document |
| --- | --- |
| Command catalog | [COMMANDS.md](COMMANDS.md) |
| Five minute tutorial | [docs/FIVE_MINUTE_TUTORIAL.md](docs/FIVE_MINUTE_TUTORIAL.md) |
| Detailed usage and command reference | [docs/USAGE.md](docs/USAGE.md) |
| Privacy commitment | [PRIVACY.md](PRIVACY.md) |
| Architecture and data flow | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| Quality gates and CI expectations | [docs/QUALITY.md](docs/QUALITY.md) |
| Install/runtime matrix | [docs/INSTALL_MATRIX.md](docs/INSTALL_MATRIX.md) |
| Lifecycle management | [docs/LIFECYCLE.md](docs/LIFECYCLE.md) |
| Data and telemetry boundaries | [docs/DATA_AND_TELEMETRY.md](docs/DATA_AND_TELEMETRY.md) |
| Product roadmap | [docs/ROADMAP.md](docs/ROADMAP.md) |
| Adaptive delegation | [docs/adaptive-delegation-strategy.md](docs/adaptive-delegation-strategy.md) |
| Subagent visualization notes | [docs/codex-subagent-visualization.md](docs/codex-subagent-visualization.md) |
| Public release checklist | [docs/PUBLIC_RELEASE_PLAN.md](docs/PUBLIC_RELEASE_PLAN.md) |

## Repository Layout

```text
codex_trace_lens/            packaged CLI entry point
COMMANDS.md                  repo command catalog
scripts/                     capture, render, serve, analyze, compare, validate
tools/codex-trace-viewer/    embedded browser dashboard assets
tests/                       parser, contract, CLI, and viewer regression tests
examples/                    sanitized demo traces and fixtures
docs/                        architecture, usage, quality, roadmap, release notes
```

## Development

Run the default product-contract gate:

```powershell
python scripts/check.py
```

Use `--level quick` for fast UI/model feedback and `--level full` when browser
smoke coverage is needed. CI runs the core gate on Windows and Ubuntu.
