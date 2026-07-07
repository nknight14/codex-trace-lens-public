# Concurrent Trace Phase 0 Observations

Captured on Windows with `scripts/invoke_codex_traced.py` after switching the wrapper to stdin prompt transport. The goal was to observe real Codex subagent JSONL shapes before changing parser/UI contracts.

## Samples

| Fixture | Source run | Shape |
| --- | --- | --- |
| `examples/fixtures/concurrent-dual-explorer.jsonl` | `logs/codex-runs/codex-run-20260703-031127-626.jsonl` | Two `explorer`-style subagents spawned before wait |
| `examples/fixtures/concurrent-mixed-review.jsonl` | `logs/codex-runs/codex-run-20260703-031251-054.jsonl` | Two concurrent subagents, then a reviewer-style follow-up |

Fixtures are sanitized copies of real traces: local absolute paths are replaced with `<repo>`/`<home>`, and raw thread ids are mapped to `thread-main`, `thread-agent-1`, etc. Event order, event types, `receiver_thread_ids`, `agents_states`, timestamps, and usage objects are preserved.

## Answers

1. `agents_states` values are dictionaries keyed by receiver thread id. Observed values are:
   - Spawn completion: `{"status": "pending_init", "message": null}`.
   - Wait completion: `{"status": "completed", "message": "<agent final text>"}`.
   - In-progress wait events: `{}`.

   The value does not include model, reasoning effort, role, or per-thread finish timestamps. The timestamp of the wait completion event remains the only observed completion timestamp.

2. `spawn_agent` items do not expose structured agent name/model fields in these traces. Observed fields include `type`, `id`, `tool`, `status`, `prompt`, `sender_thread_id`, and `receiver_thread_ids`. Role/model must still be inferred from prompt/config/event context unless a future Codex version adds structured fields.

3. Concurrent subagent runs produced one aggregate `usage` object on `turn.completed` only. Observed fields were `input_tokens`, `cached_input_tokens`, `output_tokens`, and `reasoning_output_tokens`. There is no per-agent token breakdown and no live token update during the run. Because these samples contain only one usage object each, the multi-turn cumulative-vs-delta question remains unresolved; keep the current `sum_usage_objects` contract until a trace with multiple usage objects proves otherwise.

4. Multi-element `receiver_thread_ids` appeared on `wait` `item.started` when the main thread requested a batch wait. The matching `wait` `item.completed` returned only the first completed agent, with a single receiver thread id. A second wait was then needed for the remaining agent. Parser/UI code should treat multi-target wait starts as `wait_scope: batch`; do not use the first batch wait return as the finish time for every receiver.

5. The model-visible tool result appears richer than the JSONL event stream. In the dual-explorer sample, the main agent's final message mentioned fields such as `agent_id`, `nickname`, `status.completed`, and `timed_out`, but the captured `--json` events only exposed `receiver_thread_ids` plus `agents_states.status/message`. Recheck this boundary after Codex upgrades; if nickname or model metadata enters the JSONL stream, role inference can move away from prompt keywords.

6. The tiny dual-explorer sample still reported 188K input tokens with 160K cached. That is an early product signal: parallel spawn has a meaningful fixed context cost, so small read-only subtasks may be cheaper when bundled into one agent brief instead of split into multiple concurrent agents.

7. `estimated_spawn_overhead_tokens` is an observational trend metric, not a
   direct measurement of pure spawn cost. It is an OLS slope over real runs, so
   it can mix fixed spawn overhead, actual subagent work, and task-size
   confounding. Treat the value as an upper-bound directional signal; do not
   use the absolute number as a quota forecast without a controlled probe.

## Parser Implications

- Timeline lanes should be keyed by `thread_id`, not role. The dual-explorer sample has two concurrent subagents of the same role; role-keyed lanes collapse them.
- Batch waits need honest precision. If a completed wait event reports one receiver id, assign that completion timestamp only to that thread. For receiver ids present only on the batch wait start, keep the relationship but mark the scope as batch/partial.
- Current role inference is insufficient. In the dual-explorer fixture the analyzer reports a single `subagent` actor for both agents; in the mixed fixture, the reviewer-style follow-up can be inferred incorrectly from prompt text. Phase 1 should prefer structured fields if they appear, otherwise mark inferred roles explicitly.
- Orphaned `item.started` `collab_tool_call` events can occur when an attempted spawn is superseded or rejected. They should remain visible as evidence but must not create false completed spans.
- Token metrics should be described as run-level aggregate usage, not per-agent usage, until Codex emits per-thread usage data.

## Implemented Follow-up

- The capture wrapper now resolves `codex.cmd`/`codex.exe` explicitly on Windows and sends prompts through stdin via `codex exec -`.
- Analyzer spans now record `wait_scope: "batch"` when a wait started with multiple receivers, but only set `last_wait_ms` for receiver ids that completed.
- Performance JSON and comparison JSON now include additive concurrency metrics: `max_concurrent_agents`, `parallel_efficiency`, and `main_wait_blocked_ms`.
- The viewer timeline expands collaboration events onto thread lanes when `receiver_thread_ids` are present, so same-role concurrent agents no longer collapse into one lane.
- The viewer Performance panel exposes a lightweight `Parallelism` column using the same metrics.
- The viewer Delegation cards show a `Batch wait` chip when a route participated in a multi-agent wait.
- Prompt stdin writing is done on a background thread, so long prompts do not block the stdout reader before Codex starts emitting events.
- Comparison rows now expose `tokens_per_command`, and trends expose `estimated_spawn_overhead_tokens` so delegation rules can be recalibrated from real workload data instead of one-off intuition.

## Controlled Spawn-Cost Probe

After a Codex version change, run a small fixed task three ways and record the
results here:

1. Main thread only, no subagent.
2. One subagent doing the same small read-only task.
3. Two subagents doing two copies of the same small read-only task.

Compare total tokens, cached input, uncached input, wall time, and
`main_wait_blocked_ms`. These probe deltas are the clean calibration anchor for
fixed spawn cost; the trend slope remains the noisy workload-level signal.

## Wrapper Finding

The first probes did not trigger subagents because the Python wrapper launched the Windows `codex.cmd` shim with a multi-line prompt as a command-line argument. After switching to `codex exec -` and writing the prompt through stdin, real `collab_tool_call` events appeared. This is now part of the wrapper contract: prompts use stdin transport.
