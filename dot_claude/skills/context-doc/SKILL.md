---
name: context-doc
description: Save and look up repo-local context docs in docs/context/ (gotchas, integrations, dead ends) with a trigger line in INDEX.md. Repo-only; cross-project knowledge goes to /engram-save. Use on "/context-doc", "document how we did X", or after non-obvious fixes.
argument-hint: [<system or topic> | list]
---

# Context Doc

Repo-local knowledge so nobody rediscovers the same system twice, dead ends included. Outside a git repo, or for cross-project knowledge, use `/engram-save`.

## CHECK (silent, before any non-trivial discovery)
1. Grep `docs/context/INDEX.md` (prefer `git show origin/main:docs/context/INDEX.md`) for the system or symptom.
2. If a doc matches, read it, and read its Gotchas and Failed Approaches before debugging. Flag `Last verified` older than 90 days.
3. If nothing matches, proceed, then SAVE once done. No permission needed.

## SAVE
Triggers: non-obvious bug fixed, gotcha found, integration done, approach abandoned, unexpected error, effortful discovery. When in doubt, save. Auto events: spawn a background Agent with a summary and do not ask.

1. Update `docs/context/<slug>.md` if it exists (Edit), else create it from the template.
2. ALWAYS add exactly one trigger line to `docs/context/INDEX.md` under the matching category (create the file with header `# Context doc index` if missing; skip only if a line for that doc already exists, then refine it):
   `- <situation in the words an agent would search for> → `<slug>.md``
   Write the symptom or task ("folder delete 500s"), not the doc title: a prompt hook matches these lines against the user's words.
3. Never add index lines to CLAUDE.md/AGENTS.md, and never use `@` imports.
4. Report the paths changed.

Template sections: `# Context Doc: <name>`, `_Last verified: YYYY-MM-DD_`, Status, What This Is, Environment, Connection, Auth (where creds live, never the secret), Key Commands, Failed Approaches, Gotchas, References.

## LIST
List `docs/context/`, show title, Status and Last verified per file, flag docs older than 90 days.
