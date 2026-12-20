---
name: section-fit
description: Check and fix that every section of a page fits every screen size, section by section. Use when building or changing any web page or app screen's layout, when text is cut off, overlaps an image or other content, or runs off a small screen, or before showing or shipping a site. Triggers on "does this fit on mobile", "it flows off", "covering the image", "check all screen sizes".
---

# Section fit

A section fits when, at every size in the matrix, its content box is inside the viewport, clear of the header and clear of
the section's artwork.

Fitting is not enough: the space must be used well. Each box should sit evenly between what bounds it above and below,
with no crowding and no dead band. The script reports `off centre`, `cramped` and `large empty space`; these are prompts
to look at the screenshot, not proof. Then judge by eye what numbers miss: uneven gaps between stacked items, a heading
that leaves half its line empty, items bunched at one end, artwork drawn on a canvas (the script cannot see it).

## Rules for building it so it holds
1. Never give artwork a fixed share of the height and let text take the rest by luck. The text takes what it needs; the
   artwork shrinks into what is left (flex or grid rows with `minmax(0,1fr)` on the artwork, or a measured height var).
2. Type that scales with width must also be capped by height: `min(…cqi, …svh)`.
3. Use `svh` for pinned heights (mobile browser bars), and safe-area insets at the edges.
4. Short screens drop secondary content (a quote, a fact list) before shrinking body text below 16px.
5. If it still cannot fit, shorten the copy. Ask before rewriting copy that is not yours.

## What to run
Never rerun the whole site out of habit: each stop costs seconds at every size.
- Working on a section: `--only <stops>`, and while iterating list just the two or three worst sizes in `sizes`.
- After any edit, and in pre-push: no flag. It re-measures only sections whose markup or CSS changed, plus earlier
  failures. List layout scripts in `watch` so their edits count too.
- `--all`: before showing or shipping, or after changing the script's assumptions.
Keep `fit-cache.json` out of git.

## The pass
Go one section at a time. Do not batch fixes across sections.
1. Run `fit.mjs` (below; first time with `--all`) to get the list of failures.
2. For each failing section: look at its screenshot, fix the cause with the rules above, rerun it with `--only`.
3. Look at the screenshots of passing sections too, for layout: even gaps, related items close, no orphan words.
4. Finish with one `--all` run, and keep the no-flag run in the project's checks so it cannot regress.

## Running the check
Needs Playwright, any way the project runs it. Where the host cannot (Fedora, for example), use the container:
`podman run --rm --cpus=3 --network host -v <dir>:/w:Z -w /w mcr.microsoft.com/playwright:v1.66.1-noble node fit.mjs config.json`

Two kinds of page:
- **Scrolling** (most sites): leave out `stops`. Each `box` is scrolled into view; checks sideways overflow and overlap.
- **Staged** (slides, pinned scenes, wizards): `stops` names the controls that move between screens.

```json
{"url": "http://localhost:3000/", "box": "main > section", "avoid": "header", "watch": ["src/layout.js"]}
```

`config.json`: `url`; `enter` (optional selector to click past a splash); `stops` (selector of the controls that move to
each section, or empty to measure `boxes` on the page as loaded); `box` (content boxes); `avoid` (header, artwork);
`bounds` (what limits each box's space, default `avoid`);
`balance` (`{skew, loose}` as shares of the height, `tight` in px, or `false`); `sizes` (optional `[[w,h],…]`); `shots` (output folder);
`enterMs`, `settleMs` (waits for animations); `watch` (layout scripts whose edits re-measure everything); `cache` (default `fit-cache.json`).

One run at a time: software WebGL is heavy.
