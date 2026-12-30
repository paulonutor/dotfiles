---
name: usage-audit
description: Report local coding-agent usage, context growth, quota saturation and pilot outcomes over 7, 14, 30 or 90 days using deterministic local telemetry.
---

# Usage audit

Run [scripts/analyze.py](scripts/analyze.py) with a 7-, 14-, 30-, or 90-day window and a private output directory. Read [measurements](references/measurements.md) for flags, input schemas and evidence limits. Use the local T3 usage cache and projections for metered usage and lineage. Use only bounded summaries and CSV aggregates as model input. The parser may scan transcripts locally for compaction and tool metadata. Use `--skip-transcripts` for a faster aggregate and label those metrics unavailable.

Report usage by provider, observed model and policy-mapped tier. Separate cache reads, cache writes, uncached input and output. Distinguish initial context from cumulative processing, and session depth from proof a human created the task. Keep API-equivalent estimates, confirmed external charges, provider quota snapshots and inferred time windows separate.

When available, ingest an explicit content-free task ledger for acceptance, elapsed time, rework and escalation, and a deduplicated provider billing export for actual external spend. Treat missing values as unavailable. Keep original telemetry, settings, credentials and transcripts local. Use the same time window, evidence coverage and tier policy when comparing reports.
