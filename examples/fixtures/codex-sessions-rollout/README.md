# Codex Sessions Rollout Fixture

Sanitized samples of Codex Desktop rollout JSONL files from
`~/.codex/sessions`. These fixtures preserve only `session_meta` and
`token_count` event shapes. They intentionally omit prompts, messages, tool
payloads, and developer instructions.

The three files model one parent thread with two explorer subagents:

- `main.jsonl`
- `agent-explorer-herschel.jsonl`
- `agent-explorer-archimedes.jsonl`

Thread ids, paths, and timestamps are sanitized but internally consistent.
