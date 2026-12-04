---
name: merge-green
description: Merge PRs safely once review is posted. Use on "merge when green", "get this merged", "rebase and merge", or after /ship finishes a PR. Handles consolidation, signed rebase, CI watch, ordered merges.
argument-hint: <PR number or branch> [more PRs, merged in the order given]
---

Merge each PR in `$ARGUMENTS` one at a time. Every merge forces a rebase on the others, so never run CI on a PR that will need a rebase before it can merge. Requires an `ADVERSARIAL REVIEW:` comment at the head SHA; if missing, run the `adversarial-review` skill first.

## 1. Consolidate first
- List open PRs for the same initiative (`gh pr list --author @me`, or by branch prefix). Fold them into one branch and close the others with "superseded by ...". One initiative = one PR.
- Cancel in-flight CI runs on branches that will need a rebase anyway (`gh run cancel`).

## 2. Merge
- BEHIND main? Rebase LOCALLY in a temp detached worktree (keeps signatures; check `git log --format=%G?`). Use `gh pr update-branch` only for bot PRs. Never `git stash`.
- Watch CI with one background command that merges only if every check passes AND the head SHA is unchanged:
  `gh pr merge <n> --squash --match-head-commit <sha>`
- Never `--auto`, never `--admin`, never merge on red. A known flake gets ONE rerun and a named issue, never a silent retry loop.
- Next PR: rebase onto the new main, repeat.

## 3. Report
Use the `/checkin` shape. Name each PR by what it does. State which test proves the fix.
