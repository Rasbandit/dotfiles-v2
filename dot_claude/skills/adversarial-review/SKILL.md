---
name: adversarial-review
description: The required review step for every PR, including the review step inside the built-in /ship. Use whenever a change is reviewed, "review this", "review the staged changes", "adversarial review", "get it merge worthy", or before merging. Posts an ADVERSARIAL REVIEW comment on the PR.
argument-hint: <PR number or branch>
---

Skip only for release-please PRs. If the PR already has an `ADVERSARIAL REVIEW:` comment at its current head, stop.

Spawn ONE background agent with `subagent_type: "reviewer"` (never the author). Check the changed files first: set `model: opus` if any touch crypto, auth, sync or data paths; otherwise pass no `model` (it runs on Sonnet). Give it the PR number or branch. Its rules live in `~/.claude/agents/reviewer.md`; do not restate them. With no PR (staged changes), it reports only.

If a fix touches crypto, auth, sync or data paths, spawn a fresh `reviewer` agent with `model: opus` on just those commits.
