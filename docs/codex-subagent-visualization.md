# Codex Subagent Visualization

Use this when you want an image-free view of what happened in a Codex run:
turns, tools, subagents, token usage, and failures. This is an observability
layer only; orchestration remains Codex-native.

## Capture

Open or foreground the installed live dashboard:

```powershell
ctlens open
```

Open `http://127.0.0.1:8765/` and leave it open. Through `ctlens`, the server
uses the platform-local Trace Lens store, imports recent Codex Desktop rollout
sessions read-only, and exposes run details lazily through `/api/runs` and
`/api/run/<source>`. This is the preferred UI entry.

For unattended runs, prefer the installed traced launcher. It starts the
observation layer automatically, captures JSONL, saves the final message,
renders the Markdown report, preserves the original Codex exit code, and prints
a local deep link for the captured run:

```powershell
ctlens run --prompt "YOUR TASK"
```

Lower-level scripts remain available from a source checkout when you need a
flag that `ctlens` does not expose yet, such as disabling Desktop session
import:

```powershell
python .\scripts\serve_codex_trace_ui.py --port 8765 --no-sessions
python .\scripts\invoke_codex_traced.py --prompt "YOUR TASK"
```

On Linux/macOS from a source checkout:

```bash
python scripts/invoke_codex_traced.py --prompt "YOUR TASK"
```

The repository-local `logs/codex-runs` directory is a source-checkout/static
rendering fallback, not the installed dashboard store. If you intentionally
rendered a static checkout snapshot and the localhost server is not running,
open this fallback file:

```powershell
.\logs\codex-runs\index.html
```

The cross-platform wrapper uses `--permission-profile inspect` by default. On
Linux/macOS, profiles map to native Codex sandbox modes: `inspect` uses
`read-only`, `edit` uses `workspace-write`, and `full` uses
`danger-full-access`. In the current Windows desktop/nested `codex exec`
environment, sandboxed modes such as `read-only` and `workspace-write` can fail
before shell commands start with `windows sandbox: spawn setup refresh`. For
this reason Windows profile defaults are advisory and fall back to
`danger-full-access`, with the safety boundary moved to explicit profile prompts
plus a permission report that compares git status before/after outside trace
outputs.

Use these profiles instead of raw sandbox flags for normal work:

```powershell
ctlens run --prompt "READ OR ANALYZE ONLY" --permission-profile inspect
ctlens run --prompt "MAKE A LOCAL CHANGE" --permission-profile edit
ctlens run --prompt "SYSTEM OR CROSS-DIR TASK" --permission-profile full
ctlens run --prompt "YOUR TASK" --live-refresh-seconds 2
ctlens run --prompt "YOUR TASK" --model gpt-5.4-mini --reasoning low
```

Raw `--sandbox read-only` remains available for strict experiments, but it can
block shell-based file inspection on Windows. `--sandbox workspace-write` can
hit the same issue in nested runs. `--sandbox-probe` performs a real Codex probe
before the main task and may consume a small amount of quota; use it when
validating a new machine or deciding whether Windows sandbox behavior has
changed. Probe results are cached by platform, Codex version, and sandbox mode;
use `--no-sandbox-probe-cache` to force a fresh probe. Prefer `inspect` for
ordinary read-only intent and rely on the permission report to catch accidental
repository changes. In WSL, first use should include `--sandbox-probe` because
Landlock availability depends on the WSL/kernel setup.

The legacy `scripts/invoke-codex-traced.ps1` entry is deprecated. It remains as
a short Windows transition path, prints a warning, and keeps the advisory
Windows sandbox behavior; prefer `ctlens run` for normal traces and
`invoke_codex_traced.py` only for source-checkout debugging.

For source-checkout manual capture without the wrapper:

```powershell
New-Item -ItemType Directory -Force -Path .\logs\codex-runs | Out-Null
codex exec --json "YOUR TASK" | Tee-Object -FilePath .\logs\codex-runs\run.jsonl
python .\scripts\visualize_codex_jsonl.py .\logs\codex-runs\run.jsonl -o .\logs\codex-runs\run-trace.md
python .\scripts\render_codex_trace_ui.py .\logs\codex-runs\run.jsonl -o .\logs\codex-runs\run-trace-ui.html
```

To package several source-checkout captures into one HTML page:

```powershell
python .\scripts\render_codex_trace_ui.py .\logs\codex-runs\codex-run-*.jsonl -o .\logs\codex-runs\index.html --live
```

For interactive CLI/App subagent work, use `/agent` for live inspection. If you
need a durable trace, rerun or design the task as a `codex exec --json` job.

Open `run-trace-ui.html` for the richer local interface. Open `run-trace.md`
in a Markdown viewer that supports Mermaid, or read the tables directly when
Mermaid rendering is unavailable.

## Read The Report

The HTML UI is the preferred view for interactive inspection:

- A `Session` is one main `codex exec --json` JSONL trace. Timeline lanes can be
  Codex agents (`main`, subagents) or tool lanes (`shell`, `files`, `web`).
  In plain language, lanes can be `main`, subagent, or tool lanes; `main only`
  means no subagents were spawned, and it does not mean there was no
  shell/tool/web/file activity.
- The preferred entry is `http://127.0.0.1:8765/`. The source-checkout static
  fallback is `logs/codex-runs/index.html`.
- In localhost live mode the page uses `EventSource` to receive server refresh
  events. In static `file://` fallback mode it uses periodic reload. Search,
  status, and session selection are preserved across reloads when possible.
- Use search and status filters to narrow the event stream.
- Select timeline nodes or table rows to inspect JSON and verification evidence.
- Use lanes to see which work stayed on the main thread and which work
  moved to `explorer`, `mech-executor`, or `reviewer`.
- `Agent Runtime` shows the model and reasoning effort detected for each main
  agent/subagent. Trace fields win; rendered HTML can also embed local
  `.codex/agents/*.toml` and `config.toml` settings when available.
- `Permission Report` is generated by the traced wrapper. In `inspect` mode,
  treat a `changed` guard result as a review stop before trusting the run.
  The guard covers the current git repository, not arbitrary files elsewhere on
  the machine; use `full` only for explicit cross-directory or system work.

- `Token Usage` shows summed usage objects reported by Codex events.
- `Event Counts` and `Item Counts` show the shape of the run.
- `Execution Timeline` groups work by main thread, shell/tool lanes, and detected
  subagent names such as `explorer`, `mech-executor`, or `reviewer`.
- `Timeline` uses captured timestamps when the trace has them. The traced
  wrapper adds `_captured_at` automatically. Older traces without timestamps
  fall back to event order and are labeled that way.
- `Mermaid Flow` is a fast visual map for human orientation, not an audit log.

Keep the original JSONL file whenever the report is used as evidence.

## DeepSeek Fallback Policy

Do not auto-route work to DeepSeek just because it exists. Treat DeepSeek as a
manual, explicit fallback until there is enough usage data to justify
automation.

Use this staged policy:

1. Default: stay on Codex ChatGPT-managed models and mini subagents.
2. Measure: review `/usage`, `/status`, and JSONL `usage` totals after real
   subagent runs.
3. Trigger: consider DeepSeek only when GPT quota pressure is visible or when a
   task is low-risk, text-heavy, and cheaper external API usage is acceptable.
4. Guardrail: never send private documents, secrets, live user data, or
   unreduced proprietary code to DeepSeek without explicit user approval.
5. Fallback shape: manual command or explicit prompt first; automatic provider
   routing only after a week of trace data shows a stable need.
