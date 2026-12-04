---
name: deck
description: Build or edit a slide presentation in Todd's house style using deck-kit (Slidev, Dracula Pro, Phosphor icons). Use when the user asks for slides, a deck, a presentation or a talk.
---

# Deck in the house style

1. Start from the kit (private repo Rasbandit/deck-kit, cloned at ~/Documents/code-projects/deck-kit), never from scratch: `~/Documents/code-projects/deck-kit/bin/new-deck <name> [dir]`. The theme, components and palette live in `deck-kit/theme`; the deck only holds content.
2. Read `deck-kit/STYLE.md` first and follow it exactly. The short version:
   - one click per slide, no reveals or animations;
   - about 30 words per slide outside charts, tables and diagrams; details and caveats go in presenter notes;
   - Dracula Pro palette through the kit's CSS variables; one accent per slide that differs from its neighbours; never let one color (especially green) dominate;
   - Phosphor bold icons, contrast at least 3:1;
   - charts over paragraphs; use the kit's `GroupedBarChart` (per-group-log scale and badges for big gaps);
   - example code uses descriptive names, never single letters; code and command output must be real and validated;
   - every number is labelled measured or estimated, with the method in the notes.
3. Before showing the user anything: run the dev server, screenshot every changed slide at 2560x1367 and 1920x1080, look at the screenshots, and fix crowding, overlap and clipping. Restart the dev server after any kit change.
4. Run `npx slidev build` before calling it done.
5. If a deck mentions Archipelago or other projects, follow that repo's wording rules and get a review by a different agent.
6. New reusable patterns go into deck-kit (component plus a STYLE.md recipe), not into one deck.
