---
name: orchestrate
description: Coordinate coding or design work with independent deliverables, a required independent review, several long-running parts, or a context handoff. Use for explicit orchestration requests and multi-option design reviews.
---

# Orchestrate

Read applicable repository instructions and the project memory index where required. Use the smallest relevant part of DECISIONS.md, PROGRESS.md or the existing tracker. Proceed with authorized work. Resolve material ambiguity before spending a child run.

1. Choose the shortest route to a verified result. Use existing shell and repo checks for deterministic work. Keep tightly coupled tasks in one session and skip orchestration for small edits. Delegate when a separate work product, independent judgment, or meaningful parallel work justifies the startup cost.
2. Select a route using [model selection](references/model-selection.md). Verify the available mechanism before dispatch. In T3, read [T3 Code specifics](references/t3-code.md) and follow the active harness. Keep one or two active children per root when quota is unclear. Add another delegation level only for a documented need and with existing authorization.
3. Give each child one objective, intended effort, what is decided, the exact base and scope, and evidence it can reuse. State file ownership, allowed tools and data, approval boundaries, relevant checks, deliverables and stopping condition. Keep the return packet short with findings, paths, checks, flaws and unknowns. Obtain a single comparison sheet when visual decisions need one. Preserve worktree isolation and parallel write ownership.
4. Use completion events. Do independent work while waiting, or follow the harness's wait or yield instruction. Cancel obsolete children and preserve usable evidence when requirements change. Check pending and auto-resume state before retrying after a quota limit. Report the reset if known. Schedule only when asked.
5. Give an independent reviewer the accepted requirements, exact diff and executed checks. Let them reach their own conclusions. Keep one review and one bounded fix round by default. Fix small findings locally and commission a re-check only for an unresolved material risk or meaningful revision. For design decisions, compare finalists, explain tradeoffs, recommend one and ask only when the user has a choice to make.

Record durable decisions and next actions in the existing tracker or repo files. Make focused commits where repo rules require them. Respect the user's approval boundaries for sending data, publishing, pushing, merging, deploying, hosting and tunnels.

## Manage context

Use reliable current prompt/context telemetry when available, rather than cumulative processed usage. Treat these experimental thresholds as guidance.

| Context | Decision |
| --- | --- |
| 100k tokens | Monitor growth. Trim the next result or read to the necessary evidence. |
| 200k tokens | Check whether earlier tasks, logs and tool results are still relevant to the active problem. |
| 300k tokens | Actively consider compaction or a checkpoint at the next natural task boundary. |

Keep coupled implementation and diagnosis together while earlier evidence remains useful. If telemetry is absent, use visible signals such as repeated investigation, oversized results, a completed milestone, or an objective change. Save the revision and branch, requirements, decisions, changed files, acceptance checks and their results, evidence pointers, unresolved issues, and next action before compaction or handoff. Use this packet as the starter, pointing to applicable instructions and existing records. In T3, launch a new top-level thread only when requested.

Filter noisy command results at source. Keep full logs locally, preserve the command's exit status, and return a bounded failure excerpt or structured summary with a path. Retrieve targeted excerpts on demand. Share relevant outcomes and evidence pointers with children.
