---
name: cnc-part-check
description: >-
  Use before calling a CNC part or assembly CAD model done, asking for
  approval, handing it off or running FEA. Runs on the user's machine.
---
Use for 3D CAD models (single parts or assemblies) of CNC-made parts, before calling a model done, ready for review, or ready for FEA. Checks include valid bodies, STEP round-trip, size/weight/fit vs saved limits, CNC wall minimums (`docs/CNC-MACHINING-RULES.md`; 3D-printed bodies use the structural-only minimum wall), machinability sanity, and saved review views. This skill checks the model only; drawings are a separate step (cad-drawing: assembly-only packages, no separate part drawings or DXFs). The model always shows the finished part.

The project's own rules (AGENTS.md, decision log, revision register) win over this skill wherever they differ.

## Where it runs
All checks and CAD work run on the user's machine, never on the agent's own computer. If that machine is offline, stop and tell the user; don't fall back.
- Paths come from the toolkit repo's `local.toml` (created by its setup step from `local.toml.example`); each key can also be set by the environment variable named beside it. Never hard-code a user, home or cloud-drive path.
  - `[python] cad_py` (`CAD_PY`): the CAD Python (build123d, pyvista). Empty = the repo's own `.venv`.
  - `HBCAD_PARTS_HOME` (`[paths] parts_home`, default `~/cad-parts`): the one place for working files, review renders and reports (`tools/paths.py`).
  - `[paths] freecad_dir` (`FREECAD_DIR`): folder holding `bin/freecadcmd` (`freecadcmd.exe` on Windows) for headless FreeCAD.
  - If a key the step needs is empty or the path is missing, stop and ask the user to fill it in; don't guess.
- Use the project's check scripts if present, else the toolkit's (`tools/cnc_check.py`, `checks/`). A project that pins its own environment keeps it; never re-point or rebuild another project's environment.
- Shared environments and tool folders are read-only for agents: use what's installed, never install or upgrade into them.
- pyvista renders under WSL or headless Linux need offscreen mode (`PYVISTA_OFF_SCREEN=true` plus xvfb or osmesa), or they hang.
- Write review renders and reports under the job's run folder in the parts home (`~/cad-parts/<job>/runs/<stamp>/views`, `tools/paths.py run_dir()`). On Windows + WSL, write from WSL out to `/mnt/c/...`; never write through `\\wsl.localhost` paths from Windows.
- Tip (Windows + WSL): write a .sh file and run it with `wsl -e bash -c "tr -d '\r' < file | bash"` to avoid PowerShell quoting problems.

## First time on a model: fill gaps, then save
Use what the user already gave (brief, BOM, existing SUMMARY.md). Ask only for what's missing; skip asking if nothing is. Save answers in SUMMARY.md and reuse them unless the user changes them. On a check-only run, don't save; report what's missing so it's saved at the next publish.
- Limits: overall size or stock, critical bores and holes, wall minimum, material. CNC machined walls use `docs/CNC-MACHINING-RULES.md` (0.030" / 0.762 mm metal, 0.060" / 1.52 mm plastic or composite); don't ask for a looser number. For a 3D-printed body, the minimum wall is for critical or structural features only: if SUMMARY.md has no value, ask once here; never assume one (not 2 mm, not any default). Do not ask about auto-applying edge breaks.
- Review views: if none are saved yet, render a sensible default set, send it to whoever assigned the job (the user, or the reviewer) to confirm, then save.
- Fit targets: what it bolts to or sits next to.
- Never ask the user about cutters unless they are the machinist. Assume standard shop end mills and state the radius used.

## Asking the user
- Look it up first. For bought parts, mating parts and standards, find the maker's drawings, datasheets and specs yourself (primary sources) and cite them. Ask only what those can't answer, and mark a value TBD only if no source settles it (primary-source-spec-check). Unplanned GPIO/PCB pins are TBA, not a guessed pin.
- Inside a project repo with its own rules (an AGENTS.md or a decision log), those rules win: for example, open questions go in its open-items list instead of pickers, and maker drawings and specs are looked up before asking.
- Everywhere else: one decision at a time, each with an image and multiple-choice answers labelled with one letter plus a number (a1, a2), with a recommended answer when there is one.

## Which files to check
Check the primary file(s) named on the Files line of the version's SUMMARY.md (assemblies: the assembly STEP plus each machined part). If none are named, ask; on a check-only run, check the obvious files by name and flag it as a guess. Other files people add (drawings, PDFs, photos) are expected; ignore them, never move or delete them.

## Assemblies: check each body by type
- Before changing any part on its own, look at the assembly to see how it is oriented and what it mates with.
- Machined bodies: all steps.
- 3D-printed bodies: valid body, minimum wall on critical or structural features (the 3D-printed wall rule in step 3; flag the rest), and hole sizes vs saved limits. Skip weight, machinability and setups.
- Purchased or customer-supplied parts (screws, enclosures, circuit boards, extrusion brackets, plates, inserts): valid body and no overlap only. Off-the-shelf parts use the supplier's official CAD model. A bought part with no maker model fails `tools/checks/release_structure.py`; in the models folder its maker STEP goes in `Parts/`. Put the supplier's part number on the BOM. Save every part model, purchased and fabricated, in a `parts/` folder inside the project. Keep inserts in the assembly model for fit; the STEP sent to the shop is the part without inserts, with SKU, depth, face and count on the drawing (`docs/CNC-MACHINING-RULES.md` CNC-INSERT).

## Steps
1. Valid bodies. A part is one valid solid; in an assembly every body is valid on its own.
2. STEP round-trip. Export, reopen, confirm the same bodies and volume within 0.1%. The STEP is what the shop gets, and export can silently break geometry.
3. Size vs saved limits. Size and bores vs saved limits; flag anything out of range. Walls:
   - CNC machined bodies: the wall minimums in `docs/CNC-MACHINING-RULES.md` are the rule — 0.030" (0.762 mm) metal, 0.060" (1.52 mm) plastic/composite. Thicker is better; don't design to the minimum. A wall under that minimum fails. Project rules in AGENTS.md / DECISIONS.md still win where they're stricter.
   - Structural minimum (AGENTS.md rule 34): the CNC floor is a machining limit, not a strength limit. Use the project's structural minimum wall (`--structural-min-wall`, or spec `structural_min_wall_mm`); if the project has none, ask once and save it, never assume one. Walls under it are flagged; each is fixed or approved by the user, and approved spots go in spec `approved_thin` so they are not re-flagged. A load-carrying part also gets FEA with the project's real loads before it is shown (step 8 and rule 34).
   - 3D printed bodies only: the minimum wall applies to critical or structural features only (load-bearing walls, outer skins behind pockets, mounting / clip / retention features, walls that separate circuits or fluids, and anything that seals). Use the saved value; if none is saved, ask once per First time, never assume one. A thin spot on any of those fails. A thin spot elsewhere is not a failure, but list it for the user to change or approve. If you can't tell whether a spot is structural, call it questionable and flag it; never pass it silently.
   Thin spots the user already approved are listed under "Approved thin spots" in SUMMARY.md (location, thickness, date), or in the project's own record if it has one (e.g. the exemptions in its wall-check config, `checks/walls.example.toml`); don't re-flag them unless the geometry there changed (different thickness or surrounding faces). Fix thin walls in geometry before adding fillets or edge breaks.
4. Weight (machined bodies). Compute mass; record material and density. Compare to the last approved rev's mass from its version's SUMMARY.md, or write "no baseline". A sudden drop with the same material usually means a chunk fell out when shapes were joined.
5. Fit. Check against saved fit targets; report passes vs total. Assemblies also check overlaps and mates. Intentional O-ring or gasket squeeze is not a failure: report the squeeze % and flag it if outside the normal range (static O-rings about 15–30%).
6. Machinability, no toolpaths (machined bodies). Report the setup count (flips and re-clamps, as a minimum), the smallest inside corner radius vs the assumed cutter radius, and unreachable or knife-edge spots. Judge the part against `docs/CNC-MACHINING-RULES.md`. `tools/cnc_check.py` flags inside corners under 1.3× the nearest standard (or configured) tool radius and exact standard tool sizes, and treats CNC walls under the floor as FAIL (`--process machined`, default). Also flag hole/pocket/thread ratios the script does not yet check, thread engagement under 1.5× screw diameter, and (as a cost flag) tolerances tighter than ±0.005" (±0.127 mm). Matching holes use the same depth. The 1.5×D minimum is a flag only and must not change drawing callouts; drawings use the actual modeled depths (`docs/CNC-MACHINING-RULES.md` CNC-THREAD-DEPTH). Deeper than 2×D is never flagged.
7. Review views. Render the saved views with the model shown as smooth solid bodies, mesh triangulation and polygon edges hidden; look at them yourself, then send. Section views are capped (closed-surface clipping, solid cut faces), never open cut faces, which render as hollow shells. (`tools/render/smooth_render.py --section`).
8. Report numbers and views, then (following Asking the user) walk the user through the open problems and the flag list (thin spots that are non-structural or unclear, skipped fillets) one decision at a time: each finding gets an image of the spot and multiple-choice answers labelled a1, a2 (e.g. a1 Change it / a2 Approve as is — recommended / a3 Not sure, discuss). Save the approvals where step 3 lists them (on a check-only run, report them so they're saved at the next publish). No strength or FEA until geometry is approved, unless the user asks for early tests to check the overall design or find risks, or the part carries load and is about to be shown to the user (AGENTS.md rule 34: FEA first, with the project's real loads cited).

## Fillets and edge breaks
- Do not fillet inside edges of CNC parts. Put the tool radius (1.3× the nearest standard tool, never an exact standard size) in the pocket or profile. Leave floors sharp unless function needs a floor radius (`docs/CNC-MACHINING-RULES.md` CNC-CORNER-R).
- Feature fillets (outside or functional) come last, after all cuts. Apply in small batches; if a batch fails, split it to find the bad edge; if that edge still fails on its own, skip it and add it to the flag list and the drawing notes. Never stall the model on one fillet.
- **Edge breaks are never auto-applied.** Do not run `chamfer_batch.py`, `edge_break.py` or `checks/edgebreak.py` unless the user explicitly asks to model breaks. Prefer 45° chamfers, not fillets.
- If chamfers or fillets are already modeled: no prompt and no general note; the drawing annotates their actual dimensions.
- If they are not modeled and the model has exposed sharp edges that could cut hands, prompt the user (multiple choice, a1/a2, with a recommended answer). Only if they approve, add a drawing leader pointing at those edges: `BREAK ALL EDGES, STD`, or a chamfer length they gave. If they decline, leave the edges and add no note (the shop still deburrs by default).
- When the user does ask to model breaks: select only convex outside edges, never inside corners. Skip edges next to walls thinner than a skip wall the user set (chamfers there leave slivers). Never chamfer an edge if it would take a CNC wall below the minimum in `docs/CNC-MACHINING-RULES.md`, or a 3D-printed structural wall below the saved minimum wall. Apply in small batches (headless FreeCAD from `freecad_dir`, or the timeline owner's CAD); log which edges each batch did; if a batch fails, split it; save progress between batches. Then re-run the size/minimum-wall (including bolt-hole walls) and fit checks. On a CNC machined body, a wall under the minimum in `docs/CNC-MACHINING-RULES.md` is a failure. On a 3D-printed body, a new thin spot on a structural feature is a failure; any other new thin spot goes on the flag list.

## Notes
- New versions follow publish-to-models: a new `rev<LETTER>/` folder in the job (existing job names kept), AP242 STEP only. Never edit an existing version. The 2 latest versions of each assembly are kept. Run `tools/checks/release_structure.py` on the job folder.
- Drawings follow the drawing rules (cad-drawing, assembly-only): no hidden lines, no mesh lines, the model drives the drawing. Workflow: redline the drawing, then change the model, then regenerate the drawing.
- Designs with electronics need a plan document (wiring tables, schematic, electronics BOM) per AGENTS.md "Electrical and design plans". Wiring tables list every required wire; unplanned GPIO/PCB pins are TBA. Electrical designs use real gauges, connectors, routing and device specs.
- The in-repo Xometry *Design Guide: CNC Machining* text is `docs/references/xometry-design-guide-cnc-machining-2025-04-16.md`; `docs/CNC-MACHINING-RULES.md` is the project rules pointer. The full PDF stays in the models folder (`references/`).
