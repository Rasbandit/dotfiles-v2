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

```
**Goal:** <the initiative in one plain line> | <done / on track / stuck>
**Moved:** <1-3 bullets since last check-in, outcome first, with how it was verified: CI, stage, prod, or not verified>
**Running:** <what is in flight, what it waits on, ETA. "Nothing">
**Left:** <every remaining step to finish the goal, short, in order. "Nothing">
**Broken / unsure:** <omit if none>
**Next:** <what you are doing now without me>
>> NEED: <one decision, why it matters, your default>   (omit if none)
```

Rules:
- Name PRs by what they do ("the folder-delete fix"), never by bare number. A number may follow in parentheses.
- No PR tables, no file lists, no history recap.
- Plain words. Define any metric the first time.
- If something is broken or you are unsure, state it plainly under Broken / unsure.
- If the user said "dumb brain", "tired", or "keep it simple": at most 5 lines total.
