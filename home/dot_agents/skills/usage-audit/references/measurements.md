# Local measurements

Run from any directory with Python 3.11 or later. These scripts use the standard library. The installed `zstd` executable is needed to read compressed Codex transcripts.

```sh
python3 -B ~/.agents/skills/usage-audit/scripts/analyze.py --days 7 --out ./local-usage-7d
python3 -B ~/.agents/skills/usage-audit/scripts/analyze.py --days 14 --until 2026-12-19T08:30:00Z \
  --skip-transcripts --out ./local-usage-14d
```

Choose 7, 14, 30 or 90 elapsed days. End defaults to run time in UTC. Daily and ISO-week buckets use `--zone` (Europe/Berlin by default). Output includes report.md, usage-summary.json and sessions.csv. Use a private destination and a fresh output directory for each run. `--home` points to a different local telemetry home and `--cache` accepts a saved v17/v18 snapshot. Unrecognized cache versions require checking the installed serializer.

## Evidence

- T3 `~/.t3/userdata/usage-scan-cache-v17.json` or `v18.json` for timestamped, reconciled usage. Claude copies merge by ID and component-wise maximum. Codex ledger keys deduplicate after the scanner's reconciliation, with an exact time/session/model/vector fallback for no-ID rows. Supplemental Codex candidates remain separate. Combined v18 model-call rows count toward tokens and model calls, but are excluded from per-request context samples.
- T3 `statev2.sqlite`, opened read-only, for recorded app lineage and child status. A native ID can be unattributed. Task type keywords and retry windows are proxies, distinct from explicit outcomes.
- The installed usage rate snapshot provides API-equivalent estimates, excluding unpriced rows. It is not a bill. Reasoning tokens are already part of output. Prompt context is uncached plus cache reads and writes. First means first observed eligible record in the selected window. Compaction markers and nearby usage come from local transcript scans when enabled.
- CodexBar history contributes quota samples and observed saturation by reset value. Token windows are trailing activity, not quota predictions. Histories have separate retention limits.
- Tier mapping describes a routing policy inferred from model IDs and does not infer a task's selected effort. `codex-auto-review` and unfamiliar labels stay unclassified. Pass `--tier-map` with a JSON object such as `{"opencode/openrouter/z-ai/glm-5.3:free":"economy_external"}` using the exact observed provider/model key, or a standalone model key. The five values are `deterministic`, `economy_external`, `economy_subscription`, `standard` and `premium`. Deterministic work does not generate provider usage rows.

## Optional input ledgers

Use content-free identifiers and timezone-aware timestamps. Keep per-account exports and raw logs local. The analyzer exports aggregate metrics without echoing charge IDs or task IDs.

`--outcome-ledger path.jsonl` expects one final outcome per task and arm, including all attempts and any escalated follow-up that belongs to that workflow. Score acceptance against checks. Use null for missing or unscored values. Exact duplicates collapse and conflicting outcomes fail validation.

```json
{"task_id":"fixture-01","arm":"native","finished_at":"2026-12-19T08:30:00Z","tier":"economy_subscription","accepted":true,"rework_count":0,"escalated":false,"seconds":41.2,"processed_tokens":14000,"initial_context_tokens":6100,"peak_context_tokens":6700,"premium_quota_delta_pp":null}
```

Record elapsed wall time across attempts. Count rework as the number of submitted revisions after the initial result. Premium quota delta is percentage points from the same stable quota window with unrelated use excluded; use null when the provider cannot attribute it. A cumulative token count is never a substitute. `tier` is the starting arm, and `escalated` records route escalation. Matched task counts reflect scored arms in the same time window.

`--external-billing path.jsonl` expects one provider-reported USD charge per record. Include documented zero-cost free calls only when the export explicitly says zero. Use `arm` only with an exact linkage. Same provider/charge ID duplicates collapse and conflicting copies are rejected. This export measures the provided scope, not the completeness of your provider balance. An absent export gives unknown spend.

```json
{"provider":"openrouter","charge_id":"fixture-billing-01","billed_at":"2026-12-19T08:30:00Z","usd":0,"arm":"external"}
```

Provider or arm labels outside the built-in public list are pseudonymized. An export with no matching records is unavailable for that window, even if the file exists. Combined call usage with a potential long-context rate threshold remains unpriced unless a source reported a cost.
