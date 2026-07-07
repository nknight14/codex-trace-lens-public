# Agent Lifecycle Retrospective: Premature Reviewer Close

```text
task_name: delegation playbook templates
task_id: 2026-07-07-agent-lifecycle-retro
date: 2026-07-07
actor: Codex main thread
task_type: 架构设计 / 能力迁移
target_project: codex-trace-lens
status: corrective_action_recorded
```

## What Happened

During the delegation playbook task, the main thread spawned reviewer sidecars
for independent review. The active tool surface exposed spawn and close actions,
but no wait/read primitive was available in that moment. The main thread then
called close on reviewers that were still running, which shut them down before
their review output was collected.

The task was still validated by local `quick` gate and remote CI, but the
intended independent reviewer gate did not actually run to completion.

## Classification

Failure mode: `agent_process_failure`.

This was not a repository implementation failure, a reviewer failure, or an
environment failure. It was a coordinator error: lifecycle cleanup was confused
with result collection.

## Root Cause

1. The delegation brief did not include a pre-spawn lifecycle plan: how to wait,
   how to read output, and when to close.
2. The coordinator treated `close_agent` as if it could be used to poll or
   harvest a result. It cannot; it is a shutdown/release action.
3. The task had a hidden gate mismatch: "reviewer checks diff" was treated as a
   required quality gate, but the available tools did not provide a safe way to
   collect that result synchronously.
4. The final acceptance correctly relied on local and remote gates, but should
   also have named the missing independent review as residual risk.

## Corrective Actions

1. `docs/DELEGATION_PLAYBOOK.md` now separates result collection from lifecycle
   cleanup and defines a `Premature Close Failure Mode`.
2. Before spawning a sidecar, the coordinator must know the result-collection
   path: wait/read primitive, completion notification, artifact path, or
   explicitly non-blocking sidecar.
3. A running reviewer must not be closed to "see what happened." Close only
   after output is accepted/rejected, or when intentionally canceling and
   recording residual risk.
4. Final closeout should include an agent lifecycle audit: active agents,
   consumed results, canceled agents, and any missing independent review.

## Trace Lens Follow-Up

Future lifecycle diagnostics should consider flagging:

- reviewer closed without observed output;
- close event before wait/result event;
- required reviewer gate declared but reviewer outcome missing;
- sidecar spawned without any observed result-collection event.

These are coordination hygiene signals, not necessarily task failures. They
should help distinguish "review skipped intentionally" from "review accidentally
terminated."

## Verification

The immediate task was still covered by:

- local `python scripts\check.py --level quick`;
- remote GitHub Actions CI on Ubuntu and Windows;
- clean synced worktree after push.

Residual risk: independent reviewer feedback for that commit was not collected.
