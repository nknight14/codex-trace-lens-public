# Privacy

Codex Trace Lens is local-first. It is designed to help you inspect your own
Codex sessions without uploading them.

## What Stays Local

- Codex Desktop session metadata is read from your local Codex directory.
- `ctlens run` captures traces into the platform-local Trace Lens home by
  default.
- The live dashboard binds to `127.0.0.1`, not a public network interface.
- Trace Lens does not implement automatic telemetry.
- Trace Lens never writes into `~/.codex/sessions`.

## Sensitive Data You May See

The dashboard and raw traces may contain private material:

- prompts and final messages;
- thread titles and project labels;
- local file paths and usernames;
- command output and tool results;
- screenshots or exported reports you create manually;
- provider names and local config metadata.

Treat raw traces, screenshots, and row-level comparison exports as private unless
you have reviewed and sanitized them.

## What Is Safer To Share

Use aggregate metrics bundles for optional sharing or self-tuning:

```powershell
ctlens export-metrics -o trace-lens-metrics.json
python scripts/validate_codex_trace_contracts.py trace-lens-metrics.json
```

`codex.trace.metrics_bundle.v1` is designed to contain aggregate counts, rates,
percentiles, and generic recommendations. It must not contain raw traces,
prompts, tool output, paths, project names, thread ids, provider secrets, or
row-level records.

## Before Sharing Anything

1. Run `ctlens doctor` without `--show-paths` for redacted diagnostics.
2. Use project filters such as `ctlens open --include-project <name>` when
   preparing screenshots.
3. Inspect exported JSON before sending it anywhere.
4. Run `python scripts/check_public_hygiene.py` before public release work.
5. Do not commit local Trace Lens stores, raw rollout files, screenshots with
   private text, provider config, or API key files.

## Configuration Boundaries

The default local store can be overridden:

- `CODEX_TRACE_LENS_HOME`
- `CODEX_TRACE_LENS_RUNS_DIR`
- `CODEX_TRACE_LENS_SESSIONS_DIR`
- `CODEX_TRACE_LENS_CODEX_STATE_DB`
- `CODEX_TRACE_LENS_CODEX_SESSION_INDEX`

These variables point Trace Lens at local files. They do not enable upload or
telemetry.
