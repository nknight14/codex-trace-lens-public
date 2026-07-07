# Codex Sessions Importer Spike

## Finding

Codex Desktop writes rollout JSONL files under the read-only source directory
`~/.codex/sessions/<year>/<month>/<day>/`. The observed line shape is a JSON
envelope:

```json
{"timestamp":"...","type":"...","payload":{...}}
```

This means Trace Lens can support two complementary data sources:

- captured `codex exec --json` traces from `scripts/invoke_codex_traced.py`;
- read-only imported Codex Desktop rollout sessions from `~/.codex/sessions`.

The importer must never write, prune, or normalize in place inside
`~/.codex/sessions`; that directory belongs to Codex.

## Observed Metadata

`session_meta` events include stable enough metadata for a first importer:

- `cwd`
- `originator`
- `cli_version`
- `id`
- `source`
- `thread_source`

Main Desktop or wrapper-launched threads can have `source: "vscode"` or
`source: "exec"` and `thread_source: "user"`.

Subagent rollout files can expose structured parentage in
`payload.source.subagent.thread_spawn`:

- `parent_thread_id`
- `depth`
- `agent_path`
- `agent_nickname`
- `agent_role`

This is stronger than the current `codex exec --json` stream, where role and
model information often need inference.

## Token Semantics

Rollout sessions emit `event_msg` payloads with `type: "token_count"`.
Observed token data contains both:

- `info.total_token_usage`
- `info.last_token_usage`

Each subagent rollout can have its own token-count events. If this shape remains
stable, a read-only sessions importer can provide per-thread or per-agent token
accounting that the captured JSONL stream does not expose today.

The importer should treat `total_token_usage` as cumulative within a rollout
file and `last_token_usage` as the latest increment reported by Codex. It should
not reuse the captured-trace `sum_usage_objects` contract for rollout files.

## Fixture

`examples/fixtures/codex-sessions-rollout/` contains sanitized, content-free
rollout samples extracted from one real parent thread with two explorer
subagents. The fixtures preserve:

- envelope shape;
- `session_meta` source/thread fields;
- parent thread linkage;
- subagent nickname and role;
- token-count cumulative and last-usage fields.

They intentionally omit message, prompt, tool, and developer-instruction
payloads.

## Importer Design Notes

- Lazy-load by date directory; do not recursively parse the whole sessions tree
  on startup.
- Use `cli_version` and unknown-field preservation as format guards because the
  rollout format is internal and undocumented.
- Build the delegation tree by matching `session_meta.id` to
  `source.subagent.thread_spawn.parent_thread_id`.
- Prefer rollout `timestamp` over synthetic `_captured_at`.
- Add redaction coverage for `session_meta.cwd`, thread ids, `source.subagent`, and
  any future metadata fields before sharing fixtures.
- Keep sessions importer as a v2 feature behind explicit read-only import paths;
  wrapper traces remain the controlled source for permission reports and
  sandbox/profile evidence.

## Implemented V2 Behavior

The live server now indexes recent rollout files read-only alongside captured
`codex-run-*.jsonl` traces:

- `/api/runs` can return `session:<relative-rollout-path>` sources.
- `/api/run/<source>` lazy-loads rollout details and converts metadata plus the
  latest cumulative `total_token_usage` snapshot into synthetic normalized
  events.
- Parent sessions synthesize subagent start/stop spans from child rollout files
  with matching `parent_thread_id`, giving the UI per-agent token visibility
  without embedding raw conversation content.
- Discovery is bounded to recent date directories, with `--session-days` and
  `--no-sessions` available for operational control.
- Run cards are grouped by project derived from `cwd`, and captured traces keep
  their permission/sandbox metadata separate from rollout-only sessions.
