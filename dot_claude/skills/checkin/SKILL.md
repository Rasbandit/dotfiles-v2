---
name: checkin
description: Fixed-shape status report for a user juggling many agents. Use on "/checkin", "check in", "report", "status", "where are we at", "what's next", "I'm managing a lot", "keep it simple", "what do you need from me", "what's left", "is this done", "is this work all done", "still looking good".
argument-hint: [optional scope, e.g. "v5" or "merges"]
---

The user runs many agents at once and reads this in a few seconds. Every report has the same shape so they never have to ask twice.

## Before writing

Check live state; don't report from memory. Run only what's needed:
- PRs you own: `gh pr view <n> --json state,mergeStateStatus,headRefOid` and `gh pr checks <n>`.
- Background tasks and agents you started: their latest output.
- Prod or staging, if you touched them: `/health`, plus the one metric that matters.

If `$ARGUMENTS` names a scope, report only that.

## Output (exactly this shape)

**Goal:** <one plain line> · <🟢 on track | 🟡 slow | 🔴 stuck | ✅ done>
**Need from you:** <one decision, why, your default | nothing>

| | Work | Where it is | Next step |
|---|---|---|---|
| 🔴 | Second performance fix (#2961) | blocked: <on what> | <who does what> |
| 🟡 | Web S3 upload client (#2963) | waiting on CI | I queue it |
| ✅ | <finished since last check-in> | merged, proven on CI | none |

**Later:** <steps not started, joined with →, mark the ones needing a yes with ✋>
**Risk:** <one line; omit if none>

Rules:
- One row per piece of work, each appearing once. This replaces separate Moved, Running and Left lists.
- Row order: 🔴 blocked or broken, ✋ needs the user, 🟡 in flight, ⚪ waiting its turn, ✅ done.
- Cells are at most 6 words, so rows don't wrap in a 97-column pane. Longer detail goes under the table, only if the user must know it.
- "Done" rows say how it was proven: CI, stage, prod, or not verified.
- Name work by what it does; the number follows in parentheses.
- No file lists, no history recap. Plain words. Define any metric the first time.
- This table is required even if the output style bans summary tables.
- If the user said "dumb brain", "tired", or "keep it simple": Goal, Need from you, and only the 🔴 and ✋ rows.
