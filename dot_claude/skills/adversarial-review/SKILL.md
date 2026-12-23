---
name: adversarial-review
description: The required review step for every PR, including the review step inside the built-in /ship. Use whenever a change is reviewed, "review this", "review the staged changes", "adversarial review", "get it merge worthy", or before merging. Posts an ADVERSARIAL REVIEW comment on the PR.
argument-hint: <PR number or branch>
---

One full review per PR. Skip only for release-please PRs.

1. **What does this PR need?** Run `~/.claude/bin/merge-pr --review <owner/repo> <n>`.
   - Exit 0: the approval covers the head, also after a clean rebase or merge of main. Stop.
   - Exit 2: it could not find out. Try again later; do not start a review.
   - "listed fixes are not made", or REQUEST_CHANGES at the head: the author fixes (step 4).
   - A weaker guard with no reason: ask the reviewer for a fix check of that file.
   - An older verdict that no longer covers the head, or a changed base branch: fix check (step 5), never a second full review.
   - No review yet: go on.
2. **CI first.** Every required check must be green at the head. Fix red ones before you ask for a review.
3. **Review.** Spawn ONE background agent with `subagent_type: "reviewer"` (never the author). Check the changed files first: set `model: opus` if any touch crypto, auth, sync or data paths; otherwise pass no `model` (it runs on Sonnet). Give it the PR number or branch. Its rules live in `~/.claude/agents/reviewer.md`; do not restate them. With no PR (staged changes), it reports only.
4. **The author fixes, in one push.** The reviewer never pushes. Whoever owns the PR fixes every finding in one batch, each with a test that fails without the fix, and names those tests in a PR comment.
5. **Fix check.** Spawn a `reviewer` on what changed since the last verdict: give it the review link and the reviewed SHA, and set `model: opus` if the change touches crypto, auth, sync or data paths. After a rebase it reads `git range-diff`, so main's commits stay out. It posts the verdict for the new head. If it finds a real bug, go back to step 4. After an APPROVE with `FIX:` lines, change only the listed files, all of them, and skip this step.
