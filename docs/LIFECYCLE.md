# Lifecycle Management

Trace Lens treats lifecycle state as product data, not cleanup folklore. The
project has four lifecycle layers.

## 1. Process Lifecycle

Runtime processes are local-only and belong to the platform-local Trace Lens
home.

| State | Meaning | Owner |
| --- | --- | --- |
| `absent` | No saved state and no healthy server on the preferred port. | `ctlens open` may start one. |
| `starting` | A launcher has spawned the live server and is waiting for health. | launcher |
| `healthy` | `/api/health` reports `server = codex-trace-lens` and the expected store/filter. | live server |
| `stale` | `server-state.json` points at an unreachable URL. | `doctor` reports; future repair may clear it. |
| `incompatible` | A Trace Lens server is alive but serving another store or project filter. | `open` starts another port. |
| `stopped` | A known server was intentionally terminated. | future `ctlens stop` |

Current commands:

- `ctlens status` reports the healthy server payload when one is reachable.
- `ctlens doctor` reports resource checks, writability, state health, and port
  compatibility.
- `ctlens open` reuses a compatible server or starts a new localhost server.
- `ctlens prune` deletes old captured run artifacts only after `--yes`.

Process cleanup rule: test and smoke commands must terminate any server process
tree they start before deleting temp directories.

## 2. Artifact Lifecycle

Artifacts are classified by retention intent.

| Class | Examples | Rule |
| --- | --- | --- |
| `hot_runtime` | platform-local `runs/`, `server-state.json`, `server.log`, turn index cache | Local and mutable; never commit raw contents. |
| `evidence` | sanitized fixtures, baseline scorecards, release summaries | Commit only after privacy review and provenance notes. |
| `export` | user-downloaded comparison, trends, scorecard JSON | Keep outside repo unless promoted to sanitized evidence. |
| `regenerable_cache` | `build/`, `dist/`, `*.egg-info/`, `.pytest_cache/`, static fallback HTML | Safe to delete after verification. |
| `forbidden_private` | raw Desktop sessions, raw traces, provider local config, screenshots with private text | Do not commit; sanitize before promotion. |

`check_public_hygiene.py` and `.gitignore` enforce the repository boundary.
`docs/scorecards/` is evidence, not a live store: checked-in scorecards must
record source selection and version provenance.

## 3. Delegation Lifecycle

Delegated agents move through an observable lifecycle:

| State | Evidence |
| --- | --- |
| `orphaned` | `spawn_agent` observed, but no completed `wait` or `close_agent`. |
| `completed_open` | completed `wait` observed, but no `close_agent`. |
| `completed_closed` | completed `wait` and `close_agent` observed. |
| `closed_unwaited` | `close_agent` observed without a completed `wait`. |
| `unknown` | Insufficient timestamps or receiver identity. |

The analyzer writes this state to each `subagents[]` entry and comparison rows
aggregate lifecycle counts. The scorecard reports `lifecycle_hygiene` so
completed-but-open, orphaned, closed-without-wait, and slow-close agents become
measurable dogfood signals.

Runtime accounting is stricter than lifecycle accounting. `run_ms` and
`parallel_efficiency` require completed `wait` evidence, because a `close_agent`
event proves only shutdown/release, not that the sidecar result was produced or
consumed. `closed_unwaited` agents are counted as lifecycle hygiene issues and
critical comparison flags, and scorecard `premature_close_count`, but they do
not contribute parallel runtime.

Operational rule: once an agent result has been consumed, close the agent. A
completed-but-open agent still occupies coordination capacity until it is
closed.

## 4. Task Completion Lifecycle

Before finishing a Trace Lens task, run a completion-state triad:

1. Process state: no smoke/test server is still running; any global live server
   left alive is healthy and intentionally retained.
2. Artifact state: working tree is clean or intentionally dirty; temp dirs,
   build caches, and ignored generated files are cleaned or explicitly retained.
3. Delegation state: every spawned agent has either been closed or is explicitly
   documented as intentionally left open.

For release work, add the package-state check:

```powershell
python scripts/check.py --level core
python scripts/smoke_packaged_install.py
```

For dogfood review, inspect lifecycle hygiene in the generated delegation
scorecard before interpreting token or parallel-efficiency trends.
