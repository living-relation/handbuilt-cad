---
name: primary-source-spec-check
description: >-
  Use whenever a design, drawing, BOM or answer needs a real spec value
  (thread, pinout, dimension, tolerance, part number): cite the official
  source; mark unknowns TBD.
---
# Primary-source spec check

Paths: `$CAD_HOME` is the CAD toolkit folder that setup made (the session hook names it; on Windows `%LOCALAPPDATA%\handbuilt-cad\package`, or the clone on a clone PC). When it is empty, setup has not run here: read the files in this plugin's folder (`${CLAUDE_PLUGIN_ROOT}`; outside Claude Code, two folders above this skill) and run the cad-setup skill before any tool.

Get the value from the official standard, manual or datasheet (including ratings). Mark anything unconfirmed TBD instead of guessing. GPIO/PCB pins that can't be planned yet are TBA, not a guessed pin.

1. List every spec value the task depends on (threads, pins, dimensions, tolerances, ratings, part numbers).
2. For each, find the primary source: the official standard, OEM service/installation manual, or manufacturer datasheet. Forums, AI answers and reseller listings are leads only, not sources.
3. Record per value: value, unit, tolerance/fit class, source title + revision/date, page/table, and a link.
4. If no primary source confirms a value, write `TBD (unconfirmed)` with what was tried. Never guess or "typical value" it into geometry. Unplanned GPIO/PCB pins are `TBA`, not an assigned pin.
5. Purchased parts: put the supplier's part number on the BOM, with a live product/datasheet link. Use the supplier's official CAD model (dev boards, extrusion brackets, plates and similar hardware). A bought part with no maker model fails `$CAD_HOME/tools/checks/release_structure.py`. Save every part model, purchased and fabricated, in a `parts/` folder inside the project, and in the models folder file the maker STEP (AP242) in the version's `Parts/`, listed in its SUMMARY.md under `## Bought parts` (publish-to-models). Open each link to verify it loads and matches the part number before reporting.
6. Where sources conflict, show both, prefer the newer official revision, and flag it.
7. Put the table in the deliverable (e.g. SUMMARY.md, BOM notes, or the electronics plan) so reviewers can trace every number.

## Gotchas
- A size that a fit snapped to a drill or radius table (Fairsolid `fits/fits.csv`, scan-to-parametric) is a guess, not a source. Its source stays TBD until a primary source is cited.
