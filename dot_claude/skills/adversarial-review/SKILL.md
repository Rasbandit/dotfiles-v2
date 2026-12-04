---
name: adversarial-review
description: The required review step for every PR, including the review step inside the built-in /ship. Use whenever a change is reviewed, "adversarial review", "get it merge worthy", or before merging. Posts an ADVERSARIAL REVIEW comment on the PR.
argument-hint: <PR number or branch>
---

Skip only for release-please PRs. If the PR already has an `ADVERSARIAL REVIEW:` comment at its current head, stop.

Spawn ONE background reviewer agent (never the author). The reviewer must:
- hunt for real defects, not style
- hunt for duplication: for each new function, constant or component in the diff, grep the repo for an existing one that does the same job. A copy of existing logic is always a finding (severity Important), never an accepted risk; the fix is to rewrite it into one shared module and point every caller at it
- scale at 1M users: per-op cost that grows with note, vault or user count (every edit/search path must be constant time); unbounded queries or loops; N+1; missing index or unindexed Qdrant filter key; request-path work that belongs in Oban
- performance: hot-path allocations, repeated work, extra round trips. State the cost (CPU, queries, money) per op
- structure: one module, one job. Logic placed in an unrelated module, or a fix applied per call site instead of once in the shared function. Cover SOLID only through this, never as a label
- every scale, performance or structure finding must name a concrete failure and a number (e.g. "scans all notes, O(vault)", "500 queries on a 500-note folder"). No number and no scenario = not a finding
- in Engram repos, flag new CPU-bound pure code (parsing, tokenizing, hashing, regex, encoding) written in Elixir or TS where a Rust NIF/WASM home exists; see the repo's NIF/WASM rules
- for each defect: write a failing test, fix it, commit signed, push once
- post `gh pr comment` starting `ADVERSARIAL REVIEW: <APPROVE|REQUEST_CHANGES> @ <sha>`, with each finding's severity, file:line, scenario, and fix SHA or accepted risk
- run only targeted tests locally, under `systemd-run --user --scope -p MemoryMax=4G`

If a fix touches crypto, auth, sync or data paths, spawn a fresh delta-check agent on just those commits.
