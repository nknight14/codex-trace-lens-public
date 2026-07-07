# Delegation Playbook

This playbook turns the adaptive delegation strategy into operating templates.
Its goal is to make subagents useful throughout a task, not only during opening
exploration or final review.

## Core Pattern

The main thread remains the coordinator. It owns durable judgment, integration,
authorization, commits, public release, and final acceptance. Subagents operate
as sidecar lanes: bounded, observable workstreams that reduce main-thread
context load or wall-clock delay.

For each phase, ask three questions before spawning:

1. Can this work package be described with a clear owner, allowed scope, DoD,
   and stop condition?
2. Can the main thread do useful non-overlapping work while the agent runs?
3. Can the result be accepted from evidence, diff, artifact, or rubric rather
   than self-report?

If any answer is no, keep the work in the main thread or batch it into a later
sidecar.

## Phase Cadence

| Phase | Main thread | Sidecar opportunity | Acceptance evidence |
| --- | --- | --- | --- |
| orientation | define goal, constraints, risk, and first critical path | `explorer` maps independent areas; `researcher` gathers context | concise findings with file/line, source, or artifact references |
| planning | choose scheduler profile and work packages | planner only when packages/dependencies are complex enough | plan artifact with work packages, dependency waves, DoD, verification |
| execution | implement or integrate the critical path | `mech-executor`, `extractor`, `drafter`, or `analyst` handles disjoint work | diff, structured records, draft artifact, calculation, or command output |
| verification | run focused checks and inspect risk | `reviewer`, `validator`, `fact-checker`, or `risk-checker` audits a stable result | findings ordered by severity, reproduction, rubric, or pass/fail evidence |
| repair | decide which feedback matters and patch | executor handles mechanical repair if scope is narrow | focused diff plus rerun of failed check |
| closeout | final gate, lifecycle cleanup, commit/push or delivery | optional reviewer for release-sensitive diffs | green gate, clean worktree/runtime state, closed agents |

The coordinator should not wait by reflex. After spawning, do integration,
prepare tests, write the next narrow patch, or inspect unrelated risk.

## Work Packages And Write Leases

Large refactors and other multi-file tasks should start with a declared work
package plan before the execution phase. Store the plan at:

```text
.artifacts/work-packages/<task-id>.json
```

The directory is intentionally gitignored. The plan is a local coordination
artifact, not a product contract or release artifact. It should be small enough
to inspect quickly and should include:

- `task_id`, `summary`, and `scheduler_profile`;
- one `work_packages[]` entry per package, with `id`, `title`, `owner`,
  `allowed_paths`, `forbidden_paths`, `depends_on`, `dod`, `verification`, and
  stop conditions;
- one `write_leases[]` entry per writer, mapping a package to the paths it may
  edit;
- declared parallel-write expectations such as
  `parallel_write_package_count`, expected `write_conflict_count`, and whether
  an independent review is required.

Write leases are the practical guardrail for mid-task multi-writer execution.
They are not locks enforced by the filesystem; they are coordination promises
that make conflicts visible before agents start editing. Use these rules:

- the same file should have at most one active writer in a wave;
- independent docs, tests, data-contract, and viewer-module packages may run in
  parallel when their leases do not overlap;
- shared bootstrap files such as `app.js`, `cli_core.py`, package manifests, or
  public facades should either have a single writer or be split first;
- an agent must not edit outside its lease without stopping and reporting the
  required lease change;
- the main thread may integrate results, but unplanned edits outside its own
  lease should be recorded as `main_unplanned_edit_count` evidence.

If a task reaches the execution phase without disjoint write packages, choose
`serial` or `main-only` and record why: `shared_edit_surface`,
`unclear_boundary`, `judgment_heavy`, `sensitive_or_human_gated`, or
`no_parallel_work`. The goal is not maximum concurrency; it is making the
reason for not using safe concurrency explicit.

## Default Delegation Flips

Starting 2026-07-07, protocolized handoffs move the break-even point for a few
narrow task classes. These classes default to sidecar use; skipping delegation
should be explained in the progress note or closeout:

1. recipe-covered chain tasks such as module splits, doc/test sync, and
   spec-driven test additions;
2. scout tasks where the main thread would need to read more than about three
   files before making a decision;
3. non-trivial diffs that are cross-file, user-visible, contract-affecting, or
   otherwise uncertain enough to benefit from independent review.

This is an economic default, not a posture. Do not broaden it to judgment-heavy
design, vague requirements, sensitive decisions, live user-data mutation, or
irreversible external actions. If a task needs more than the
`explorer -> executor -> reviewer` chain, use planner mode: a planner artifact
plus main-thread dispatch, not an improvised longer relay.

## Delegation-Heavy Dogfood Mode

Use `delegation-heavy-dogfood` when the user explicitly wants stronger
subagent use, Trace Lens dogfood, scheduling probes, or delegation data
accumulation. The scheduler profile name in scorecards is `data_collection`;
`delegation-heavy-dogfood` is the human-facing experiment name. This is a
temporary sampling profile. Its purpose is to make enough safe delegation
events for scorecards to judge the strategy later; it is not the permanent
efficient default.

In this mode, every non-trivial, reversible, non-sensitive task should spawn at
least one sidecar when a bounded sidecar exists. If the coordinator keeps the
task main-only, the progress note or closeout should include a
`not_delegated_reason` such as `too_small`, `judgment_heavy`,
`shared_edit_surface`, `sensitive_or_human_gated`, `unclear_boundary`, or
`no_parallel_work`.

Force these safe defaults before falling back to main-only:

1. At session start, launch one non-conflicting backlog wave package when a
   ready package exists and a write lease can keep it away from the current
   interactive edit surface.
2. If the main thread would read more than about two files, logs, artifacts, or
   sources before deciding, spawn one `explorer` or equivalent scout.
3. If execution can be split into disjoint docs, tests, data-contract,
   viewer-module, packaging, or fixture work packages, spawn `mech-executor` for
   one package while the main thread handles a different package or integration.
4. If a diff is cross-file, user-visible, contract-affecting, release-facing, or
   otherwise uncertain, spawn `reviewer` after the diff is stable.
5. If more than three sidecars would be needed, create a planner artifact and
   dispatch mechanically instead of improvising a longer relay.

When the task shape is still unclear, use a scout-drafted delegation brief
instead of hand-writing the full package in the main thread. The scout receives
only the user intent and bounded read scope, then returns a draft using
`docs/delegation/scout-brief-template.md`. The main thread remains the approval
point: edit the draft, choose the sidecar, and dispatch only packages whose
boundary and verification are clear.

Safety and budget limits still apply:

- keep final judgment, public release, secrets, live user data, irreversible
  actions, and vague requirements in the main thread;
- default to one to three sidecars per turn;
- allow at most one writer unless a work-package plan declares disjoint write
  leases;
- avoid concurrent heavy local commands and browser smokes;
- do useful main-thread work while sidecars run, then accept results only from
  evidence, diff, artifact, or rubric;
- close sidecars only after their result has been received or the missing result
  has been explicitly recorded as residual risk.

Exit this mode after at least 20 relevant turns or two weekly scorecards, unless
the user asks to continue sampling. The decision to relax should look at
`parallel_efficiency`, `main_wait_blocked_ms`, `small_task_delegated_count`,
`reviewer_fix_required_rate`, `premature_close_count`, `write_conflict_count`,
`main_unplanned_edit_count`, and `delegation_fit`. Relax earlier if lifecycle
failures, write conflicts, main-thread unplanned edits, or small-task
overdelegation rise.

## Delegation Fit Taxonomy

Trace Lens should help answer "what could the main thread have delegated next
time?" without pretending every candidate is a mistake. Treat these as
delegation-fit diagnostics:

- `delegation_reason`: why a sidecar was used. Initial values are
  `scout_needed`, `recipe_chain`, `review_gate`, `mechanical_sync`,
  `validation_matrix`, `release_readiness`, and `lifecycle_retro`.
- `not_delegated_reason`: why the main thread kept the work. Initial values are
  `too_small`, `judgment_heavy`, `shared_edit_surface`,
  `sensitive_or_human_gated`, `unclear_boundary`, and `no_parallel_work`.
- `delegation_policy`: the active intervention policy. Initial values are
  `adaptive` and `delegation-heavy-dogfood`; scorecards may expose
  `data_collection` as the scheduler profile for the latter.
- `work_package_source`: how a package entered the dispatch queue. Initial
  values are `scout_drafted`, `backlog_wave`, `end_session_batch`, and
  `direct_main`.
- `scout_draft_count` and `scout_draft_accepted_count`: the number of scout
  delegation brief drafts observed and the number accepted for dispatch. These
  remain nullable until traces expose explicit draft/accept decision records.
- `small-task-delegated`: a delegated run had at most one completed command and
  one turn. This is an overdelegation candidate, not an automatic fault.
- `review-gate-missing-candidate`: a `main-only` run was slow or token-heavy
  and had no reviewer outcome. This is the first machine-detectable proxy for
  "a similar heavy main-only run may benefit from an independent review
  sidecar."
- `scout-missing-candidate`: the main thread had to inspect enough files,
  artifacts, or external records that a scout sidecar may have preserved
  context. This needs file-touch/read-breadth evidence before it can become
  canonical in scorecards.
- `recipe-chain-candidate`: the task matched a known recipe shape such as
  module split or doc/test sync, but no sidecar chain was used. This needs
  explicit recipe labels or decision records before it can become canonical.

Current scorecards emit a nullable `delegation_fit` group. It counts
`small-task-delegated` and `review-gate-missing-candidate` from existing
comparison rows; `scout_missing_candidate_count`,
`recipe_chain_candidate_count`, and `reasonable_delegation_count` remain null
until comparison rows expose the required evidence. The viewer may show
trace-local `scout-missing-candidate` flags when loaded events contain enough
file-touch evidence, but shareable bundles must keep only aggregate counts.
Scorecards also emit a nullable `delegation_protocol` group for the dogfood
intervention itself. It records the policy, work-package source, and
scout-draft counters when comparison rows expose that evidence; otherwise it
keeps those fields null with a missing reason.

## Main Thread Protocolization

Subagents cannot self-organize or spawn each other in the current Codex model.
The main thread remains the hub, but repeated coordination should be protocol
execution rather than hand-written orchestration. The goal is to reduce
packaging, relay, and ad-hoc scheduling tax without increasing delegation rate
for work that is too small to amortize a spawn.

Use this repository handoff convention when a sidecar output would exceed 15
lines, when a later sidecar needs the result, or when the task spans multiple
phases:

```text
.artifacts/handoff/<task-id>-explorer.md
.artifacts/handoff/<task-id>-mech.md
.artifacts/handoff/<task-id>-review.md
```

The directory is intentionally gitignored. The producing sidecar writes the
detailed artifact there and returns only the path, a three-line summary, and
its role-specific result marker. The next sidecar receives the path instead of
a main-thread paraphrase. The main thread still inspects evidence, dispatches
the next lane, and owns integration.

Result channels stay separate:

- `explorer`: `FINDINGS: COMPLETE - <summary>` or
  `FINDINGS: PARTIAL - <missing evidence>`;
- `mech-executor`: `VERIFICATION: PASS - <command or evidence>` or
  `VERIFICATION: FAIL - <reason>`;
- `reviewer`: first line remains `accept`, `fix-required`, or `reject`.

### Virtual Role Lineage

The installed Codex sidecar set may be smaller than the roles in this playbook.
When a task uses a virtual role such as `researcher`, `extractor`, `analyst`,
`validator`, `drafter`, `editor`, `fact-checker`, `risk-checker`, `triager`,
`state-scout`, or `evidence-mapper`, preserve both layers:

- `observed agent type`: the actual spawned sidecar type available to the
  platform, such as `explorer`, `mech-executor`, or `reviewer`;
- `declared virtual role`: the role written in the delegation brief as
  `role: <virtual-role>`.

During `data_collection`, prefer sampling these virtual roles when the task
shape fits, but do not invent new TOML agents merely to vary labels. Put the
virtual role in the first lines of the brief, keep the high-impact action gates
unchanged, and use evidence/marker formats that match the task family. Current
Trace Lens role inference may use an explicit `role: <virtual-role>` line as a
display-label fallback in views and reports. It does not yet expose separate
declared-role and observed-spawn-type fields; future contracts should add those
two fields before treating virtual-role lineage as canonical row data.

If a delegation brief starts with `PLAYBOOK: <section name>`, the sidecar should
read that section and treat it as the reusable operating contract. The brief
only needs task-specific scope, DoD, forbidden actions, and handoff paths.

When a task has a work-package plan, sidecar briefs should reference the package
id and write lease instead of restating the whole plan. A minimal execution
brief can say:

```text
PLAYBOOK: Work Packages And Write Leases
Package: wp-app-live-split
Plan: .artifacts/work-packages/2026-07-07-parallel-write-protocol.json
Allowed paths: <copy package allowed_paths>
DoD: <copy package dod>
Verification: <copy package verification>
```

Do not use lifecycle cleanup as a substitute for waiting. Closing an agent is a
shutdown/release action, not a poll. If a wait primitive is unavailable, either
continue with non-blocking main-thread work until a completion notification
arrives, or explicitly proceed without that sidecar result and record the
missing independent review as residual risk.

### Premature Close Failure Mode

Before spawning a sidecar, the coordinator must know how the result will be
observed: wait/read primitive, completion notification, artifact path, or an
explicit decision to treat the sidecar as non-blocking. If no result-collection
path exists, do not use that sidecar as a required quality gate.

Close a sidecar only after one of these states is true:

1. its output was received, inspected, and accepted;
2. its output was received, inspected, and rejected or superseded;
3. it is intentionally canceled, and the missing result is recorded as residual
   risk.

Closing a running reviewer before reading its result is an `agent_process_failure`.
It removes the independent review while leaving a misleading lifecycle trace.
If a cleanup call reports the previous state as `running`, `pending`, or
`pending_init`, treat that call as a premature close, restore or rerun the
missing review path, and record the incident instead of treating cleanup as
successful collection.

## Scheduler Profiles In Practice

Use `serial` when one shared edit surface or high-stakes judgment dominates.
Example: a sensitive email, a payment decision, a security triage, or one
fragile `app.js` patch.

Use `packed` when there are many small same-kind subtasks. Example: inspect ten
fixtures, summarize five documents, normalize a group of test imports, or draft
three email variants.

Use `balanced` when two to four independent work packages have clear ownership.
Example: one agent updates docs, one agent migrates tests, and the main thread
handles implementation.

Use `burst` only for urgent, mostly read-only fan-out. Example: search several
source areas, audit many artifacts, or compare independent evidence sets. Keep
writers, browser checks, and heavy local commands scarce.

Use `data_collection` only during declared dogfood sampling. This is the
scorecard-facing scheduler profile for `delegation-heavy-dogfood`. It is more
aggressive than `balanced`: spawn at least one safe sidecar for most
non-trivial turns, but keep the same writer and lifecycle limits.

## Code And Local Engineering Template

Use when the task changes a repository, CLI, server, UI, test suite, or
packaging behavior.

| Lane | Good work package | Keep in main thread |
| --- | --- | --- |
| `explorer` | map call sites, module boundaries, fixtures, test risks | architecture decision and chosen boundary |
| `mech-executor` | move files, adjust imports, update tests/docs in allowed paths | cross-cutting integration and conflict resolution |
| `reviewer` | inspect stable diff and verification evidence | final acceptance, commit, push, release decision |

Minimum evidence: changed files, focused tests, diff summary, remaining risk.
Executor outputs should end with a standalone machine-readable verification
line: `VERIFICATION: PASS - <command or evidence>` or
`VERIFICATION: FAIL - <reason>`.

### Code Repair Chain Recipe

Use this recipe for repeated code tasks such as module splits, contract/test
sync, packaging fixes, and small UI/server refactors.

1. `explorer` maps the existing boundary, likely tests, and risky call sites.
   Output: `.artifacts/handoff/<task-id>-explorer.md` plus `FINDINGS`.
2. The main thread chooses the boundary and either implements the critical path
   or dispatches one disjoint `mech-executor` patch with the explorer handoff
   path as input.
3. `mech-executor` edits only allowed paths, runs the requested focused
   verification, and writes `.artifacts/handoff/<task-id>-mech.md` when the
   change summary exceeds 15 lines.
4. The main thread reviews the diff and verification evidence, then dispatches
   `reviewer` only when the change is cross-file, user-visible, or uncertain.
5. `reviewer` audits the stable diff and writes
   `.artifacts/handoff/<task-id>-review.md` only for long findings.
6. The main thread accepts or repairs, runs the final gate, closes completed
   agents, and records residual risk.

## Research And Evidence Template

Use for literature, market/context research, claim support, source triage, or
current factual lookup.

| Lane | Good work package | Keep in main thread |
| --- | --- | --- |
| `researcher` | gather source-backed notes for a narrow question | decide which claims the final answer will make |
| `extractor` | turn papers/pages/messages into structured evidence rows | evidence boundary and wording strength |
| `fact-checker` | verify claims against sources and flag unsupported jumps | final synthesis and uncertainty framing |

Minimum evidence: source id/link, claim surface, directness tier, uncertainty,
and any source limits. Do not let source collection substitute for synthesis.

## Writing, Email, And Application Template

Use for prose, email drafts, statements, applications, reviewer responses, and
life-admin communication.

| Lane | Good work package | Keep in main thread |
| --- | --- | --- |
| `drafter` | produce first draft from confirmed facts and tone | decide commitments, promises, amounts, dates, recipients |
| `editor` | improve clarity, structure, tone, and fit | approve final wording and factual changes |
| `risk-checker` | identify missing facts, privacy issues, deadlines, irreversible actions | sending, submitting, signing, paying |

Minimum evidence: draft-only status, facts preserved, uncertain fields, and
explicit user-action gates. Never send or submit without user confirmation.

## Data And Analysis Template

Use for spreadsheets, JSON/CSV, scorecards, metrics, dashboards, or statistical
diagnostics.

| Lane | Good work package | Keep in main thread |
| --- | --- | --- |
| `extractor` | load data, profile schema, produce compact records | decide metric definitions and exclusions |
| `analyst` | compute summaries, comparisons, hypotheses | decide interpretation and recommendation |
| `validator` | check joins, totals, denominators, formulas, outliers | accept caveats and residual risk |

Minimum evidence: row counts, truncation status, metric formulas,
denominators, validation checks, and missing data notes.

## Artifact, Document, And GUI Template

Use for Word/PDF/PPT, browser pages, generated media, dashboards, Office,
Origin, or other visible artifacts.

| Lane | Good work package | Keep in main thread |
| --- | --- | --- |
| `scout` | inventory files, windows, pages, or artifact variants | choose target artifact and mutation permission |
| `executor` | perform a scoped edit or export after preflight | operate live user data without permission |
| `validator` | inspect rendered output, page count, visual state, field integrity | final delivery claim |

Minimum evidence: input/output paths, tool preflight, artifact contract,
post-change visual/structured verification, and cleanup status.

## Artifact Governance And Cleanup Template

Use for storage cleanup, artifact registries, candidate triage, archive
planning, migration packages, or deciding what can be deleted.

| Lane | Good work package | Keep in main thread |
| --- | --- | --- |
| `scout` | inventory files, sizes, versions, caches, and candidate outputs | decide retention policy and deletion authority |
| `classifier` | assign lifecycle states such as hot, warm, archive, cache, quarantine | irreversible delete or external move approval |
| `risk-checker` | check references, regeneration paths, privacy, and rollback value | final cleanup action and user-facing claim |

Minimum evidence: cleanup manifest, lifecycle state, proposed action,
source/regenerator, approval requirement, and post-cleanup verification.

## Long-Project Coordination Template

Use for multi-thread projects, long research/build cycles, recurring weekly
reviews, migration work, or projects where chat history alone is no longer a
safe state store.

| Lane | Good work package | Keep in main thread |
| --- | --- | --- |
| `state-scout` | refresh current state, artifact registry, open risks, and stale claims | choose next phase and what to freeze or resume |
| `evidence-mapper` | build claim/evidence, task/evidence, or file/owner matrices | decide which claims or tasks are accepted |
| `progress-editor` | update checkpoint, progress log, and handoff packet | final handoff and priority order |
| `reviewer` | audit whether state files match actual repo/artifact state | approve phase transition |

Minimum evidence: current-state file, progress log entry, artifact or claim
registry, known blockers, next action, and explicit stale-state risks.

## Life Admin And Human-Gated Template

Use for rental, university, Outlook/Teams, scheduling, account, payment,
submission, or other external-life tasks.

| Lane | Good work package | Keep in main thread |
| --- | --- | --- |
| `triager` | sort messages, deadlines, documents, and missing fields | priority decision when consequences are personal |
| `reply-drafter` | draft replies or follow-ups | sending messages |
| `risk-checker` | check amounts, dates, recipients, privacy, irreversible actions | payment, signing, submission, account changes |

Minimum evidence: draft-only label, user action required, do-not-do list,
deadlines, and confirmation questions.

## Delegation Brief Skeleton

Use this compact shape for any sidecar:

```text
goal:
role:
task_id:
allowed_scope:
forbidden_actions:
definition_of_done:
verification_or_rubric:
handoff_path:
expected_output:
stop_conditions:
privacy_or_secret_constraints:
```

For code, `allowed_scope` should name paths. For non-code, it should name data
sources, artifact paths, windows, accounts, or documents. For human-gated work,
`forbidden_actions` must explicitly include the irreversible external action.

## Trace Lens Evidence

To make these templates measurable later, Trace Lens should keep these layers
separate:

- `declared`: selected scheduler profile, work packages, DoD, verification or
  rubric, human gates, and matrix version;
- `observed`: spawn/wait/close timing, role, output status, verification text,
  artifact paths, command results, and reviewer outcomes;
- `inferred`: coordination mode, lifecycle hygiene, parallel efficiency,
  likely role family, and matrix deviation.

Future scorecards should measure both outcome and discipline: sidecar use rate,
main-wait blocked time, reviewer fix-required rate, verification pass/unknown
rate, human-gated action count, cleanup-risk interception, stale-state repair,
and whether sidecars reduced main-thread context load without increasing repair
churn.
