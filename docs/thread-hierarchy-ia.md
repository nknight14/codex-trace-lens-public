# Codex Thread Hierarchy IA

Trace Lens must separate the user's mental model from the raw telemetry files.
The sidebar should match Codex Desktop as closely as possible: it lists Codex
conversation threads, not rollout files, subagent threads, or captured JSONL
artifacts.

## Canonical Object Model

```text
Project
└─ Codex conversation thread
   └─ Turn
      └─ Execution / observation
         ├─ Main agent activity
         ├─ Subagent activity
         ├─ Tool, command, and file evidence
         └─ Trace sources
```

Definitions:

- **Project**: the Codex project/workspace grouping shown in the Desktop
  sidebar. The best available local signal is the thread `cwd`, normalized to
  its final path segment.
- **Codex conversation thread**: the user-visible Desktop sidebar thread. The
  canonical local sources are `~/.codex/state_5.sqlite.threads` and
  `~/.codex/session_index.jsonl`.
- **Turn**: one user/assistant exchange inside a Codex conversation thread.
  Turn titles come from user messages or rollout turn boundaries. They are not
  sidebar items.
- **Execution / observation**: a concrete model run, `codex exec` capture,
  wrapper JSONL, or Desktop rollout segment used as evidence for a turn.
- **Subagent thread**: a child execution linked by `thread_spawn_edges` or
  `source.subagent.thread_spawn.parent_thread_id`. It belongs under the parent
  turn/execution, never in the top-level sidebar.

## Data Sources And Their Roles

| Source | Role | Sidebar behavior |
|---|---|---|
| `state_5.sqlite.threads` | Canonical thread registry with title, cwd, source, rollout path, token totals, and recency | Primary source for thread identity |
| `session_index.jsonl` | User-facing thread name history | Preferred title override when available |
| `~/.codex/sessions/**/*.jsonl` | Rollout event source for a thread or subagent | Evidence source, not identity by itself |
| Trace Lens `codex-run-*.jsonl` | Controlled capture source | Evidence source; only top-level when no canonical thread exists |
| `thread_spawn_edges` / rollout `parent_thread_id` | Parent-child execution relationship | Used to nest subagents |

## Display Rules

1. The left sidebar is a **Thread Browser**. It lists only canonical Codex
   conversation threads grouped by project.
2. A rollout file is not a sidebar item unless no canonical thread registry is
   available.
3. A `source=exec` thread from `state_5.sqlite` is a controlled execution or
   probe, not a Codex Desktop conversation. It must not appear as a normal
   sidebar thread.
4. Subagent rollouts must be nested under their parent execution. They should
   contribute counts, tokens, lifecycle state, and evidence, but never become
   top-level cards.
5. Captured Trace Lens JSONL should attach to a canonical thread only when it
   has an explicit parent/canonical thread id. Future captures should write
   `parentThreadId=$CODEX_THREAD_ID` into `trace_lens.meta`.
6. Legacy captures without a parent id may be shown in an "Unlinked captures"
   diagnostic surface or hidden from the thread browser, but should not be
   guessed into a thread by title similarity.
7. Desktop turn token chips must use cumulative `token_count` snapshots as a
   delta: latest snapshot at or before turn end minus latest snapshot before
   turn start. Never display the full thread cumulative token total on a turn
   card.
8. Ordinary project show/hide belongs in the sidebar **Projects** selector.
   Screenshot-safe sessions can still be hard-limited with `--include-project`
   or `CODEX_TRACE_LENS_INCLUDE_PROJECTS`; this server-side filter applies to
   imported Desktop rollouts, not to explicit controlled captures.

## Required Metadata Contract

Future wrapper meta should include:

```json
{
  "type": "trace_lens.meta",
  "payload": {
    "schema_version": "codex.trace_lens.meta.v1",
    "parent_thread_id": "$CODEX_THREAD_ID",
    "parent_thread_title": "Codex sidebar title when available",
    "capture_kind": "controlled-run"
  }
}
```

This makes capture nesting deterministic and avoids relying on cwd, title
similarity, timestamp proximity, or the current dashboard process environment.

## UI Layout

Sidebar:

```text
Project
  Codex conversation thread
  Codex conversation thread
```

Thread detail:

```text
Thread summary
Turn list
Related captures / rollout sources
```

Turn detail:

```text
Main agent
Subagents
Tool and file evidence
Timeline / span view
```

## Known Limitation

Older `ctlens run` and `codex exec` captures did not record the parent Codex
Desktop thread. They can be recognized as controlled captures (`source=exec` or
`sourceKind=captured-trace`) and removed from the top-level thread browser, but
they cannot be safely reparented without an explicit id. The correct fix is to
record the parent id in all new captures.
