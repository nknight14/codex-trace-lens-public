# Scout-Drafted Delegation Brief Template

Use this template when the main thread has an intent but not yet a cheap,
bounded work package. The scout fills it in from read-only evidence. The main
thread edits and approves before dispatch; the scout draft is never an
automatic execution order.

```text
INTENT:
<one sentence describing the user's goal>

FILES TO INSPECT:
- <path or glob>
- <path or glob>

RECOMMENDED WORK PACKAGES:
1. id: <ascii-task-id>
   role: <explorer | mech-executor | reviewer | virtual-role>
   work_package_source: scout_drafted
   allowed_paths:
   - <path>
   forbidden_paths:
   - <path>
   dod:
   - <observable completion criterion>
   verify:
   - <command or artifact check>
   delegation_reason: <scout_needed | recipe_chain | review_gate | mechanical_sync | validation_matrix | release_readiness | lifecycle_retro>

DO NOT TOUCH:
- <paths, state, secrets, live data, releases, or irreversible actions>

DOD:
- <main-thread acceptance criteria for the whole task>

VERIFY:
- <focused command(s) or UI checks the main thread should run>

RISKS:
- <risk, uncertainty, or why a package should stay main-only>

DELEGATION_FIT:
policy: delegation-heavy-dogfood
not_delegated_reason: <only if a package should stay main-only>
scout_draft: accepted | partial | rejected
```

Good scout drafts are narrow enough that a `mech-executor` or `reviewer` can
act without receiving the whole conversation. Bad drafts are broad, judgment
heavy, or depend on unstated user intent; mark those as `scout_draft: partial`
and explain what evidence is missing.
