---
name: independent-review
description: Independently verify a high-impact change or review a specific revision for correctness and regressions.
---

# Independent review

Read the original requirements, base and candidate revisions, and the changed paths. Verify patch identity before reviewing. Start with changes that can cause data loss, wrong-target actions, compatibility breaks, or silent failure. Use the change's normal entry points and look for missing invariants, partial failure, and retry behavior where relevant.

Read the author's executed-check list to avoid redundant setup. Independently run a targeted check when a failure would be consequential or the existing evidence misses an important path. Report findings in severity order with file and line, failure case, and the simplest discriminating test. Include tested scope, excluded scope, and remaining uncertainty.

A follow-up should focus on a material correction, a changed revision, or a concrete objection. A reviewer works read-only unless explicitly assigned a separate fix.
