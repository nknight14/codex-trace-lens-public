# Delegation Economics

Trace Lens treats delegation economics as subscription-quota analysis, not as a
cash billing calculator.

## Scope

- Token totals are observed telemetry when Codex reports them.
- Token mix by role or model is observed only when comparison rows expose that
  split. Aggregate-only wrapper traces should leave these fields null.
- Quota burn is an estimate based on user-provided local weights. The weights
  are assumptions, not official OpenAI or Codex billing data.
- Cash impact is not estimated. It depends on whether the subscription quota is
  a real bottleneck for the user.

## Scorecard Contract

`delegation_scorecard.v1` exposes `groups.quota_economics`:

- `token_mix`: factual token totals and shares when role/model split is present.
- `quota_estimate`: nullable weighted quota-burn estimate from
  `model_token_totals` plus an optional local weight file.
- `cost_risks`: conservative flags such as reviewer cost-center candidates.

When the source cannot provide role or model split, fields stay `null` and carry
`missing_reason`. This is intentional; do not infer role-level token shares from
aggregate run usage.

## Optional Local Weights

Use the example file as a starting point:

```powershell
python scripts\build_delegation_scorecard.py comparison.json `
  --quota-weights config\model-quota-weights.example.json `
  -o scorecard.json
```

The example values are placeholders for local experiments. If no weight file is
provided, `estimated_quota_burn` remains `null`.

## Interpretation

Useful signals:

- `expensive_model_token_share`: how much observed token usage is on expensive
  model classes, when model split is available.
- `main_thread_token_share`: how much observed token usage stays in the main
  thread, when role split is available.
- `reviewer_token_ratio`: reviewer tokens divided by executor tokens; values
  above `1.0` may indicate review context is too broad.

Do not optimize for delegation rate alone. A healthier run should reduce
expensive-model load or reviewer overhead while preserving quality gates such as
`reviewer_fix_required_rate`, verification pass rate, and zero premature closes.
