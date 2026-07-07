# Adaptive Delegation Strategy

This document defines the coordination model Trace Lens should support and the
operating rules a Codex main thread can use when deciding whether to delegate.
It is intentionally broader than the current coding-oriented
`explorer -> mech-executor -> reviewer` pattern.

## Core Principle

The main thread is an adaptive coordinator, not a fixed pipeline runner.

Subagents are execution resources. They should be selected, sequenced, skipped,
or repeated according to the task's shape, risk, verification path, and token
economics. A complete exploration/execution/review loop is useful for many code
changes, but it is not the default shape for every problem.

Strategy matrix version: `2026-07`. The matrix in this document is advisory:
it records default tendencies and review prompts, not hard spawn rules. A main
thread may deviate from it when the task shape, risk, verification path, or user
intent makes another route cheaper or safer.

## Evidence Layers And Optional Planner Model

Trace Lens should distinguish the user's mental objects from the raw evidence
sources, and it should keep three evidence layers separate:

- **Declared**: a plan, work package, dependency wave, Definition of Done, or
  verification command stated by a main thread or planner agent.
- **Observed**: facts directly present in trace evidence, such as spawn/wait
  events, token usage, file changes, commands, timestamps, and review messages.
- **Inferred**: derived labels such as coordination mode, role family, or
  likely lifecycle when no explicit trace field exists.

These layers must never be silently merged. Future planner-mode views are most
valuable when they can compare declared intent with observed execution and make
inferred gaps visible.

The default Trace Lens object model remains compact:

```text
Project
  Thread
    Turn
      Agent execution / tool evidence
```

`Coordination round` and `Task / question` are optional planner-mode concepts,
not mandatory schema for every trace. They become first-class only when a main
thread or planner agent emits a plan artifact that declares them:

```text
Project
  Thread
    Turn
      Coordination round
        Task / question
          Agent execution
            Evidence
```

- **Project**: the workspace or user-visible project grouping.
- **Thread**: the Codex Desktop conversation, matching the user's sidebar
  mental model.
- **Turn**: one user request plus the assistant's response work.
- **Coordination round**: one declared planning/execution/review cycle inside a
  turn, present only in planner-mode evidence or explicitly declared metadata.
- **Task / question**: a declared scoped unit of work, such as "inspect files",
  "apply CSS polish", "review the diff", or "draft a reply".
- **Agent execution**: one main-thread, subagent, tool, or external-provider
  activity attached to a task.
- **Evidence**: files changed, commands run, validation output, model output,
  screenshots, or trace events.

Raw JSONL traces, rollout sessions, and captured `ctlens run` files are evidence
sources. They are not the same thing as a user-visible thread or turn.

Planner artifacts use `schema_version = codex.trace.planner_artifact.v1`.
Examples live in `examples/planner-artifacts/` and are validated by the core
quality gate. They are calibration fixtures for declared planning evidence, not
a requirement that ordinary turns include planner output.

## Delegation Decision Axes

Before spawning an agent, the main thread should classify the work along these
axes:

| Axis | Low-delegation signal | High-delegation signal |
| --- | --- | --- |
| Ambiguity | unclear goal, needs judgment | clear subtask with bounded output |
| Risk | secrets, live user data, durable architecture | local, reversible, non-sensitive |
| Verification | no clear check | command, diff, fixture, screenshot, or rubric available |
| Context volume | a few files or facts | broad file search, many sources, long logs |
| Parallelism | dependent steps | independent tasks can run concurrently |
| Token economics | tiny task, high spawn overhead | enough work to amortize spawn cost |
| Human impact | send/pay/submit/delete | draft, inspect, summarize, propose |

Delegation is strongest when the task is clear, local, reversible, verifiable,
context-heavy, and large enough to amortize spawn cost.

These axes should not become code-path preconditions. Do not block a spawn just
because a matrix row says "low delegation", and do not force a spawn just
because a row says "high delegation". Capture deviations and outcomes in the
future scorecard so the matrix can be corrected by dogfood data rather than
treated as permanent policy.

The one intentional exception is a declared dogfood `data_collection` profile.
When the user explicitly asks to accumulate scheduling data or to exercise
subagents more aggressively, the coordinator may force safe sidecars for
non-trivial, reversible, non-sensitive work even when the efficient default
would be main-only. Treat that as an experiment with start date, scope, budget,
and exit criteria, not as a new permanent matrix rule. Skipped sidecars should
record `not_delegated_reason`; forced sidecars should record
`delegation_reason`. It is not a delegation mode and should not become a
`coordinationMode` value; it is declared strategy evidence layered on top of
ordinary modes such as `scout-only`, `execute-review`, or `multi-round`.

## Delegation Modes

The coordinator can choose any of these modes. They are composable and may repeat
within one turn.

| Mode | Shape | Use when |
| --- | --- | --- |
| Main-only | main thread does all work | judgment-heavy, small, sensitive, or unclear |
| Scout-only | one read-only explorer/researcher | information gathering is the bottleneck |
| Batched scout | one agent inspects many related items | many small reads would be wasteful as separate spawns |
| Parallel scout | several agents inspect independent areas | context is broad and wall-clock matters |
| Executor-only | one executor applies a clear mechanical change | spec and verification command are explicit |
| Execute + review | executor changes, reviewer checks | user-visible or cross-file change needs an independent gate |
| Multi-round loop | explore -> decide -> execute -> review -> repair | task evolves or first review finds issues |
| Critic-only | reviewer/critic evaluates an existing result | no new implementation is needed |
| Draft + edit | drafter creates, editor polishes or audits | writing, email, application, or document work |
| Human-gated | agent prepares; user confirms before action | sending, paying, submitting, deleting, or publishing |
| External-provider probe | direct API call outside Codex subagents | API-only model/modalities or quota fallback experiments |

No mode is mandatory. A turn may stop after scouting, after a critique, or after
one executor if the Definition of Done is already satisfied.

## Planner Agent Mode

Codex currently uses `agents.max_depth = 1`: a spawned subagent cannot spawn
more subagents. That means a standalone scheduling agent is a planner, not an
autonomous dispatcher.

Planner mode should be used only when all of these are true:

- the turn has at least four or five independent work packages, or dependency
  ordering is complex enough that the main thread is likely to miss something;
- the plan artifact will be reviewed, reused, or later compared in Trace Lens;
- the task is large enough to amortize the planner's fixed spawn cost.

Planner permissions are intentionally narrow:

- planner agent: read-only; produces a plan artifact with work packages,
  dependency waves, DoD, verification commands, and stop conditions;
- main thread: reviews the plan, dispatches any workers within max-depth
  limits, owns authorization, and remains the only durable decision point.

Trace Lens should attach planner artifacts as declared evidence on the turn and
compare them with observed execution when enough evidence exists. It should not
pretend that a planner directly dispatched workers when the platform did not
allow that action.

## Scheduler Profiles

The coordinator should choose a scheduling profile before spawning work. The
profile is a policy for concurrency, not a promise to use every available
agent.

For operational templates, see `docs/DELEGATION_PLAYBOOK.md`. The playbook
explains how to use sidecar agents during orientation, planning, execution,
verification, repair, and closeout, including non-code work such as research,
writing, data analysis, visible artifacts, and life admin.

| Profile | Use when | Default shape |
| --- | --- | --- |
| `serial` | ambiguity, durable decisions, sensitive actions, or shared edit surface dominate | main thread works directly; optionally use one critic after the result |
| `packed` | many small same-kind subtasks would not amortize spawn overhead individually | one agent receives a batched brief and returns a compact summary |
| `balanced` | two to four independent subtasks have clear DoD and low merge conflict risk | limited parallel scouts/executors, then main-thread integration and optional review |
| `burst` | wall-clock speed matters and work is mostly read-only or independent probes | several read-only agents fan out, with at most one active writer and a review/integration gate |

The default profile should be `balanced` only when the task has enough
independent work to justify it. For ordinary small turns, `serial` or `packed`
is usually cheaper and clearer.

### Local Resource Budget

Model reasoning happens remotely, but local commands still compete for laptop
CPU, disk, browser, and filesystem state. A safe default budget is:

| Budget | Default | Rationale |
| --- | --- | --- |
| concurrent agents | 4 | keeps UI, shell, and file IO responsive |
| write agents | 1 | avoids overlapping edits and merge confusion |
| heavy local commands | 1 | tests, browser smoke, renderers, and package installs can saturate the laptop |
| browser sessions | 1 | visual verification should be serial and fresh |
| reviewers | start after writers finish | review should inspect a stable diff and evidence set |

Read-only scouts can be more parallel than writers. Writers should have
disjoint allowed paths, explicit stop conditions, and a verification command.
If the task needs several writers, split by non-overlapping ownership boundaries
and add a final integration review.

### Adaptive Concurrency Override

The defaults above are conservative starting points, not hard ceilings. The
coordinator may temporarily raise read-only concurrency when all of these are
true:

- the work is independent, mostly read-only, and safe to discard or rerun;
- local CPU, disk, browser, and test runners are not already saturated;
- agent outputs are capped to compact summaries and paths;
- the main thread has useful integration or acceptance work to do while agents
  run;
- the turn is explicitly optimizing wall-clock speed rather than minimum token
  spend.

A practical laptop policy is:

| Resource shape | Suggested profile |
| --- | --- |
| one writer or shared edit surface | `serial` or `packed` |
| two to four independent reads or bounded writes | `balanced` |
| five to eight read-only scouts, no heavy local commands | `burst` |
| more than one heavy browser/test/render task | keep heavy commands serial |

If the viewer later reports high `main_wait_blocked_ms`, low
`parallel_efficiency`, high reviewer rejection rate, or noisy agent result
payloads, step back toward `balanced` or `packed` for the next comparable turn.

### Agent Lifecycle Hygiene

Agent lifecycle is separate from task outcome. A subagent can be done with its
assigned work but still open in Codex until the coordinator closes or releases
it. Track these states explicitly:

| State | Meaning | Coordinator action |
| --- | --- | --- |
| `running` | agent is actively working | avoid duplicate work; do main-thread integration work |
| `completed-open` | final message arrived but agent/thread remains open | inspect diff/evidence, then close when no follow-up is needed |
| `completed-closed` | result accepted or discarded and the agent is closed | count as finished capacity |
| `waiting` | agent is blocked on approval, input, or environment | unblock or stop; do not treat as useful concurrency |
| `stale` | no progress beyond the chosen threshold | inspect source thread before spawning replacements |
| `failed` | agent failed or exceeded stop conditions | salvage useful evidence, then close or reroute |

Close completed agents promptly once their output has been integrated or
rejected. Completed-but-open agents should count against coordination capacity
until closed, even if they no longer use much local compute.

### Dispatch Heuristic

Before spawning, the main thread should build a small task graph:

```text
unknowns -> independent reads -> decisions -> independent writes -> validation -> review
```

Then choose the lightest profile that satisfies the user's time and quality
needs:

1. If the next step changes live user data, spends quota, sends messages,
   publishes, deletes, or commits a durable architecture direction, use
   `serial` or `human-gated`.
2. If several subtasks are similar and small, use `packed`.
3. If subtasks are independent and have clear evidence/DoD, use `balanced`.
4. If the work is urgent, broad, mostly read-only, and safe to discard, use
   `burst`.
5. If a profile causes high `main_wait_blocked_ms` or low
   `parallel_efficiency`, reduce concurrency or batch more aggressively on the
   next comparable turn.

Do useful main-thread work before waiting: refine acceptance criteria, prepare
the review rubric, inspect decisive code slices, or plan the integration step.
Spawning and immediately waiting is usually just serial work with extra token
overhead.

### Result Shape Under Concurrency

High concurrency only works if results are compact. Delegated outputs should
default to:

```text
status:
changed_or_read_paths:
verification:
blockers:
next_recommendation:
```

Large evidence belongs in files or trace artifacts. The main thread should
consume paths and short summaries, not multi-page subagent narratives.

### Dynamic Model Routing

Model choice should follow task risk and difficulty rather than role names
alone:

| Work shape | Default model tier | Escalate when |
| --- | --- | --- |
| read-only search, inventory, call-site mapping | mini / low | source is ambiguous, huge, or policy/security-sensitive |
| mechanical edits with strong tests | mini / medium | edits cross ownership boundaries or tests are weak |
| difficult implementation or architecture-sensitive code | stronger model / high | failure would be costly or hard to detect |
| independent review of non-trivial diffs | stronger model / high | release, security, public docs, or user-visible UI are involved |
| durable product/architecture decisions | main coordinator | only delegate critique, not final judgment |

The main coordinator may also name a short-lived `deputy coordinator` when a
turn has many independent subtasks. The deputy can monitor agent progress,
summarize results, and propose reroutes, but final acceptance, secret handling,
publishing, and destructive actions remain with the main thread.

## Role Families

Roles should be treated as reusable capabilities, not as a fixed process.

### Code And Local Engineering

- `explorer`: read-heavy codebase/file/log reconnaissance.
- `mech-executor`: mechanical edits with explicit allowed paths and checks.
- `reviewer`: independent diff, scope, evidence, and verification review.
- `browser-smoke-checker`: visible UI verification and console/error checks.

### Product And Design

- `design-reviewer`: evaluates hierarchy, interaction, and visual clarity.
- `visual-polisher`: applies scoped UI/CSS improvements after a design brief.
- `a11y-checker`: contrast, keyboard, semantic, and readability checks.

### Writing And Research

- `researcher`: gathers sources or context with citations/links.
- `drafter`: creates the first prose artifact.
- `editor`: improves structure, tone, and clarity without changing claims.
- `fact-checker`: verifies claims and flags unsupported statements.

### Data And Analysis

- `extractor`: turns raw files/messages/tables into structured records.
- `analyst`: computes summaries, comparisons, and hypotheses.
- `validator`: checks formulas, joins, totals, and methodology.

### Life Admin And Communications

- `triager`: prioritizes messages, documents, or tasks.
- `reply-drafter`: drafts but does not send.
- `risk-checker`: checks commitments, deadlines, privacy, and irreversible
  actions.

## Routing Rules

Use these rules as coordinator defaults:

1. Keep final decisions, architecture direction, security judgment, and live
   user-data mutations in the main thread.
2. Delegate broad reading before broad editing.
3. Batch small same-kind subtasks into one agent.
4. Use parallel agents only when tasks are independent and large enough to
   amortize spawn overhead.
5. Put a verification command, rubric, or acceptance condition in every executor
   brief.
6. Review cheaper-agent output with diff plus evidence, not with self-report.
7. Do useful main-thread work before waiting when possible.
8. Limit returned agent messages. Large findings should be written to files or
   compact structured summaries.
9. Treat external providers such as DeepSeek or API-only OpenAI models as
   explicit tools with privacy and quota gates, not automatic hidden fallbacks.
10. Stop after a partial mode when it satisfies the user's request. Do not force
    a full loop for its own sake.
11. Pick a scheduler profile before spawning. Prefer `serial` or `packed` for
    small turns, `balanced` for ordinary independent work, and `burst` only for
    urgent read-heavy fan-out.
12. Respect the local resource budget: many read-only scouts are acceptable;
    concurrent writers, heavy local commands, and browser checks should remain
    scarce.

## Delegation Brief Contract

Every delegated task should include:

- goal;
- allowed paths or data sources;
- forbidden actions;
- expected output shape;
- Definition of Done;
- verification command or review rubric;
- stop conditions;
- privacy or secret-handling constraints.

For non-code work, the verification command may be replaced with a rubric such
as "produce three options with tradeoffs", "cite source lines", "do not send",
or "flag uncertain claims".

## Multi-Round Behavior

A turn can contain several coordination passes. They should become explicit
`Coordination round` objects only when a planner artifact or metadata declares
them. Without that declared layer, Trace Lens may infer a high-level
`multi-round` coordination mode, but it should not invent detailed task/round
schema as if it were observed.

```text
Round 1: scout unknowns
Round 2: choose plan
Round 3: execute a scoped change
Round 4: review
Round 5: repair only the review findings
```

The main thread should start a new round only when there is a concrete reason:

- the previous result uncovered new uncertainty;
- the review found actionable defects;
- the user changed the target;
- verification failed;
- new evidence suggests a cheaper or safer route.

Do not start a new round merely because more agents are available.

## Trace Lens UI Implications

Trace Lens should visualize dynamic coordination rather than a fixed
subagent pipeline.

### Sidebar

The sidebar should stay thread-centric:

```text
Project -> Thread
```

Subagents, captured traces, and rollout files should not become sidebar peers
when they belong under a parent thread.

### Thread Detail

Thread detail should prioritize turns:

```text
Thread -> Turn cards -> selected turn detail
```

Each turn can show:

- task title;
- active model/token cost;
- coordination mode;
- roles involved;
- review state;
- evidence count;
- whether details are loaded or indexed only.

### Turn Detail

Turn detail should show the coordination structure that the evidence supports.
Without planner evidence, this means mode, roles, runtime activity, costs, and
supporting evidence. With planner evidence, Trace Lens can show the declared
structure:

```text
Coordination rounds
  Tasks/questions
    Agent executions
      Evidence
```

The timeline should answer:

- which roles were active;
- which model or provider each role used;
- where time/token cost concentrated;
- which evidence supports completion or review;
- when planner evidence exists, where declared intent drifted from observed
  execution.

### Timeline Lanes

For selected-turn views, lanes should be role/model oriented, not task oriented:

- `Main`;
- `Explorer`;
- `Mech Executor`;
- `Reviewer`;
- other named role lanes;
- non-model evidence lanes such as `Tool calls` and `File changes`.

Lanes should be colored by role. Within a lane, shade can encode model or
reasoning effort. External providers may use a small marker while preserving
the role color family.

### Partial Flows

Trace Lens should make incomplete flows explicit without treating them as
failures:

- "scout only";
- "review only";
- "executor without reviewer";
- "human-gated draft";
- "external-provider probe";
- "unattributed evidence".

This avoids implying that every useful turn must pass through a full
explore/execute/review cycle.

## Metrics For Adaptive Coordination

The goal is not maximum subagent count. Useful metrics should be emitted first
as a server-side `delegation_scorecard.v1` JSON contract, then rendered in the
UI after the contract and validator are stable. If a metric can appear in an
export, comparison, trend, or scorecard, it should be born from canonical
server signals rather than browser-only layout state.

Useful metric groups are:

### Delegation Economics

- measured spawn marginal cost vs `estimated_spawn_overhead_tokens`;
- small-task batching rate;
- net token savings or cost by workload family when enough comparable rows
  exist.

### Parallel Effectiveness

- `parallel_efficiency` distribution;
- `main_wait_blocked_ms`;
- batch-wait waste when any-of waits finish while other workers still run.

### Quality Gates

- reviewer `fix-required` / rejection rate;
- repair rounds after review;
- delegated-output verification pass rate.

### Calibration And Drift

- decision vs matrix recommendation deviation, with outcome attached;
- declared planner artifact vs observed execution drift when planner mode is
  used.

Existing supporting metrics include:

- tokens per useful turn;
- tokens per changed file or validated command;
- spawn overhead trend;
- main wait blocked time;
- parallel efficiency;
- reviewer rejection/fix-required rate;
- cost by role and model;
- completion evidence coverage;
- human-gated action count.

Scheduler profile quality should be reviewed with:

- `main_wait_blocked_ms`: high values mean the main thread mostly waited;
- `parallel_efficiency`: low values mean fan-out did not buy wall-clock time;
- tokens per useful turn: rising values suggest too many tiny spawns;
- reviewer rejection rate: high values suggest executor briefs were underspecified;
- local command overlap failures: timeouts or flaky browser/tests suggest the
  laptop budget is too high.

These metrics should be interpreted by workload type. Desktop conversation
sessions, captured `ctlens run` traces, and external-provider probes should not
be blindly ranked together.

Deviation is not a KPI by itself. A deviation with a good outcome is evidence
that the matrix may need updating; a deviation with a bad outcome is a warning
signal. The scorecard should make that feedback loop visible without punishing
the coordinator for justified flexibility.

## Open Design Questions

These are intentionally left open for later product decisions:

1. Should the main UI default to a turn map rather than a Gantt/timeline for
   long Desktop threads?
2. Which role families deserve first-class lane colors, and which should fold
   into "Other agent"?
3. How should Trace Lens show human-gated work without making it look
   incomplete or failed?
4. When external providers are used, should cost and privacy warnings be shown
   inline on the turn or only in a provider panel?
5. Which planner artifact shape is stable enough to mark coordination rounds
   and tasks as declared evidence?

## Recommended Next Steps

1. Keep `coordinationMode` and other exportable coordination signals canonical
   in server output, with browser fallback limited to raw static traces.
2. Define a small planner artifact shape for declared evidence before turning
   coordination rounds or tasks into schema.
3. Add dogfood examples for one code task, one UI task, one urgent read-heavy
   task, and one non-code writing or life-admin task to calibrate the matrix.
4. Emit `delegation_scorecard.v1` as a server-side JSON contract before adding
   a UI scorecard panel.
5. Promote only stable profile thresholds into user-level `AGENTS.md`; keep
   experimental thresholds in this document until real workload data supports
   them.
