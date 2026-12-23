---
name: merge-green
description: Merge PRs safely once review is posted. Use on "merge when green", "get this merged", "rebase and merge", or after /ship finishes a PR. Handles consolidation, signed rebase, CI watch, ordered merges.
argument-hint: <PR number or branch> [more PRs, merged in the order given]
---

Merge each PR in `$ARGUMENTS` one at a time. Every merge forces a rebase on the others, so never run CI on a PR that will need a rebase before it can merge. Requires an approval that covers the head: `~/.claude/bin/merge-pr --review <owner/repo> <n>` exits 0. If not, run the `adversarial-review` skill first. A clean rebase keeps the approval.

## 1. Consolidate first
- List open PRs for the same initiative (`gh pr list --author @me`, or by branch prefix). Fold them into one branch and close the others with "superseded by ...". One initiative = one PR.
- Cancel in-flight CI runs on branches that will need a rebase anyway (`gh run cancel`).

## 2. Merge
- BEHIND main? Rebase LOCALLY in a temp detached worktree (keeps signatures; check `git log --format=%G?`). Use `gh pr update-branch` only for bot PRs. Never `git stash`.
- engram-app repos: check that CI is green and `merge-pr --review` exits 0, then `gh pr merge <n>` (`--squash --match-head-commit <sha>` where the repo has no merge queue).
- Every other repo: merge only with `~/.claude/bin/merge-pr <owner/repo> <n>`, run in the background. It waits for CI, then refuses on a red or missing check, a red main, a review that does not cover the head, or a weaker guard the review does not explain. A hook blocks the usual other ways when an agent runs them as a command (`gh pr merge`, the merge API through `gh api` or `curl`) and pushes to main, except in repos that work on main. It does not see merges inside script files, gh aliases or `ssh`, and lets a command through if it crashes; `merge-pr --audit <owner/repo>` finds those afterwards.
- `merge-pr --check <owner/repo> <n>` lists what is missing and changes nothing.
- Main is red and this PR fixes it: `--main-red-ok "<why>"`. The reason is posted on the PR. Never use it for anything else.
- Refused? Fix the cause. Never work around the script, never `--auto`, never `--admin`. A known flake gets ONE rerun and a named issue, never a silent retry loop.
- Next PR: rebase onto the new main, repeat.

## 3. Report
Use the `/checkin` shape. Name each PR by what it does. State which test proves the fix.
