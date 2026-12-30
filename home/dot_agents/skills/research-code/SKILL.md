---
name: research-code
description: Answer a bounded codebase or test-failure question with a reproducible evidence packet. Applies to scoped exploration, code analysis, documentation evidence, and routine failure triage.
---

# Focused code analysis

Anchor the question to a revision and entry point. Use read-only inspection unless the task also authorizes edits. Start with a file map or definitions and trace only relevant callers, tests, and config. Reuse earlier facts with a revision or path reference. Read targeted line ranges and report findings with locations.

Use repository-owned checks to gather evidence. For noisy checks, keep the full log local and return the exit status, failing names, first causal error, and a path to additional evidence. Run independent checks together only when their outputs and side effects can be kept distinct. Preserve flags for targeted reproduction.

For documentation, derive examples from source, tests, or verified local commands. Mark behavior as observed, source-derived, or unverified. For implementation handoff, include affected entry points, invariants, acceptance checks, and any uncertainty that could change the decision.
