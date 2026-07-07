# Public Release Plan

Codex Trace Lens is local-first observability for Codex sessions. A public
release must preserve that boundary: the app may read local Codex data, but the
repository must not publish personal sessions, raw prompts, local paths, tokens,
or private project metadata.

## Release Scope

- Ship the viewer, CLI, importer, tests, and sanitized example fixtures.
- Keep the default runtime store outside the repository.
- Keep Codex Desktop rollout import read-only.
- Do not publish raw user traces, local screenshots, generated live stores, or
  machine-specific cache files.

## Version And Tag Rules

- `pyproject.toml` and `codex_trace_lens.__version__` must match the intended
  release version before tagging.
- A tag advertised for `pipx install` must point at a commit that passed the
  non-editable packaged-install smoke, so bundled scripts and viewer assets can
  be found without `CODEX_TRACE_LENS_REPO`.
- Historical scorecard anchors may have a different generator commit and archive
  commit. Document both when they differ instead of moving the tag or rewriting
  scorecard metadata.
- Do not advertise an older scorecard-baseline tag as a deployable runtime tag
  if the packaging work landed later.

## Privacy Rules

- Treat Codex rollout JSONL, captured traces, screenshots, and markdown exports
  as private by default.
- Commit only sanitized fixtures under `examples/fixtures/`.
- Replace usernames, home directories, project-private names, emails, addresses,
  thread IDs, and command outputs that reveal local state.
- Do not include API keys, provider tokens, token file contents, or personal
  token-file paths. Documentation should refer to environment variables or
  placeholder paths only.
- If a secret is ever committed, rotate the secret and rewrite history before a
  public release. Deleting the file in a later commit is not enough.

## Pre-Release Audit

Run the audit against tracked files, not the whole working directory:

```powershell
python scripts/check_public_hygiene.py
git grep -n -I -E "C:\\\\Users\\\\[^<]|C:/Users/[^<]|%USERPROFILE%\\\\Desktop\\\\.*token|sk-[A-Za-z0-9_-]{20,}" -- ":!docs/PUBLIC_RELEASE_PLAN.md"
git ls-files examples fixtures logs screenshots .codex 2>$null
```

Then review secret-related vocabulary for real values rather than identifiers:

```powershell
git grep -n -I -E "api[_-]?key|secret|password" -- ":!docs/PUBLIC_RELEASE_PLAN.md"
```

Expected result:

- No personal Windows home paths in committed app code, docs, fixtures, or tests.
- No token-looking values or provider credentials.
- No unsanitized rollout JSONL or raw trace exports.
- No screenshots containing private thread names, email subjects, addresses, or
  personal project data.
- `.gitignore` excludes runtime stores, logs, caches, local screenshots, and
  generated reports.

## Public Mirror Export

Keep the private repository as the development source of truth. Publish by
exporting a fresh, squashed file tree into a separate public mirror repository:

```powershell
python scripts/export_public_release.py `
  --output $env:TEMP\codex-trace-lens-public `
  --force `
  --init-git `
  --run-audit `
  --commit `
  --commit-message "Public release 0.2.1"
```

The export uses `git archive`, so it contains only tracked files from the chosen
ref and no private `.git` history. `PUBLIC_RELEASE_SOURCE.json` records the
source commit, tree, version, export time, and `squashed-export` history mode,
without recording local paths or private remotes.

## Fixture And Screenshot Policy

- Use deterministic, synthetic, or sanitized fixtures for README screenshots.
- Keep browser-smoke screenshots outside the repo unless explicitly curated.
- If a screenshot is committed, verify it contains no private project names,
  living situation, email/workflow details, local paths, or user account labels.
- Prefer replacing sensitive UI text with demo project/thread names before
  capture.
- README screenshots must be generated from `examples/` or another sanitized
  fixture, not from the live Desktop importer.

## Deployment Smoke

After checkout, the editable public quickstart should work without any private
runtime state:

```powershell
python -m pip install -e .
ctlens doctor
ctlens open
```

Also smoke a non-editable install so packaged `ctlens` can find its bundled
scripts and viewer assets without `CODEX_TRACE_LENS_REPO`. The smoke must run
installed commands from outside the source checkout, start a packaged live
server, and verify `/api/health`:

```powershell
python scripts/smoke_packaged_install.py
```

`ctlens doctor` must not print API keys or full local key-file paths. Provider
calls may be tested with environment variables such as `DEEPSEEK_API_KEY_FILE`,
but those paths must not be committed, written into screenshots, or pasted into
release notes.
Do not use `ctlens doctor --show-paths` in public screenshots or issue reports
unless paths have been manually redacted.

## Release Checklist

1. Run `python scripts/check_public_hygiene.py` plus the tracked-file privacy
   audit above and resolve every hit.
2. Run `git status --short` and confirm only intended source/docs/test files are
   staged.
3. Run `python scripts/check.py --level quick`.
4. Run `python scripts/check.py`.
5. Run `python scripts/check.py --level full --skip-browser-if-unavailable`.
6. Run `python -m pip install -e .` and `ctlens doctor`.
7. Run a non-editable install smoke in a temporary virtual environment.
8. Confirm package version, intended tag name, README install command, and
   packaged smoke evidence all describe the same release commit.
9. Rebuild README screenshots from sanitized fixtures, or omit screenshots.
10. Confirm `README.md` explains local data boundaries and raw-trace privacy.
11. Confirm `docs/DATA_AND_TELEMETRY.md` documents that automatic telemetry is
    disabled and aggregate metrics bundles are manual opt-in only.
12. Keep the GitHub repository private until the audit and full gate pass.
13. Tag a release only after CI passes on the pushed commit.

## Future Hardening

- Optionally wrap `scripts/check_public_hygiene.py` as a `ctlens privacy-audit`
  command.
- Add a fixture sanitizer command for rollout JSONL.
- Add a `SECURITY.md` and a short privacy note before inviting external users.
- Keep CI checks that fail on obvious local paths, token-looking strings, and raw
  unsanitized trace files.
