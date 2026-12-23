---
name: adversarial-review
description: The required review step for every PR, including the review step inside the built-in /ship. Use whenever a change is reviewed, "review this", "review the staged changes", "adversarial review", "get it merge worthy", or before merging. Posts an ADVERSARIAL REVIEW comment on the PR.
argument-hint: <PR number or branch>
---

One full review per PR. Skip only for release-please PRs.

1. **Already covered?** Run `~/.claude/bin/merge-pr --review <owner/repo> <n>`. Exit 0 means an approval still stands, also after a clean rebase or merge of main: stop.
2. **CI first.** Every required check must be green at the head. Fix red ones before you ask for a review.
3. **Review.** Spawn ONE background agent with `subagent_type: "reviewer"` (never the author). Check the changed files first: set `model: opus` if any touch crypto, auth, sync or data paths; otherwise pass no `model` (it runs on Sonnet). Give it the PR number or branch. Its rules live in `~/.claude/agents/reviewer.md`; do not restate them. With no PR (staged changes), it reports only.

4. **The author fixes, in one push.** The reviewer never pushes. Whoever owns the PR fixes every finding in one batch, each with a test that fails without the fix, and names those tests in a PR comment.
5. **Fix check, only after REQUEST_CHANGES.** Spawn a `reviewer` on the fix commits alone: give it the commit range and the review link, and set `model: opus` if they touch crypto, auth, sync or data paths. It posts the verdict for the new head. If it finds a real bug, go back to step 4. After an APPROVE with `FIX:` lines, change only the listed files and skip this step.
