---
name: cad-drawing
description: >-
  Use when making or regenerating a drawing from a finished, checked STEP: an
  assembly drawing package (build order, installation, printed-parts list) or
  an 11x17 part drawing for a machined or printed part, even if the user just
  says "draw it up" or "make the PDF". No DXF unless asked. Runs on the user's
  machine.
---
A project's own rules win over this skill, including where it files its CAD and drawings. The CAD and drawing rules are handbuilt-cad's `CAD-RULES.md` "CAD and drawing rules" and `$CAD_HOME/drawing/DRAWING-RULES.md`; this skill only says how to run the engine and what to look at. Model checks are cnc-part-check; filing is publish-to-models.

Paths: `$CAD_HOME` is the CAD toolkit folder that setup made (the session hook names it; on Windows `%LOCALAPPDATA%\handbuilt-cad\package`, or the clone on a clone PC). When it is empty, setup has not run here: read the files in this plugin's folder (`${CLAUDE_PLUGIN_ROOT}`; outside Claude Code, two folders above this skill) and run the cad-setup skill before any tool.

## When to use
A finished, checked STEP, using the handbuilt-cad drawing engine (`$CAD_HOME/drawing/part.py`, `$CAD_HOME/drawing/asm.py`). Runs on the user's machine.

## Models and drawing scope
- Full, accurate CAD models remain required for every part and every subassembly, including unmodified off-the-shelf hardware used in the design (maker model, primary-source-spec-check). The drawing rules never allow deleting or leaving out models. Weldments: each weldment and each welded piece gets a drawing, with weld symbols and flat patterns (CAD-RULES.md rule 31).
- Sheet metal and weldments follow `$CAD_HOME/drawing/DRAWING-RULES.md` rules 74-97 and 99. Drawing an existing model: take material and gauge from the model (the engine checks the flat's thickness against the gauge table); when it raises `SheetMetalQuestion`, ask its choices on a decision card and re-run. A user's model that fails the sheet metal checks (key `mode`) is never fixed by the drawing: tell the user what to change, then offer fix the model first, a draft (marked, problems listed) or an override (as modeled, no tolerances or standards) (rule 99). Generated notes are a starting point: put the user's own typed notes and references in `notes_add`, and their rewording or removal of a generated note in `notes_edit` (rule 100). No checks tied to one shop's press-brake tooling. Making the model: ask for gauge and material (standard stock only, hot rolled mild steel by default), or pick (`sheetmetal.pick_gauge`) when the user says to, and say why. A part spec with `sheet_metal: {material, cut, gauge, flat, bends, ...}` gets the gauge MATERIAL line, the sheet metal tolerance block and a FLAT PATTERN sheet with its bend table; a weldment uses `sheetmetal.make_weldment` (ISO 2553 system B weld symbols, cut list, ISO 13920-BF; `weld_table: True` numbers the welds W1 ... and lists them, with groove angle and root gap, rule 103). Worked sample: `$CAD_HOME/examples/sheetmetal/make_sample.py`.
- An assembly is any model with more than one part. Every assembly gets an assembly drawing package: as many 11x17 sheets as needed to communicate build order, where each item installs, and assembly-critical interfaces.
- Machined and printed parts also get their own 11x17 part drawing (`part.make_part`; CAD-RULES.md rule 26, the user 2026-12-16). No DXFs unless the project asks. Fabrication-critical details that matter at assembly (grooves, interfaces) still go in dimensioned assembly sections/details too.
- Completed subassemblies appear as one installation item in their parent package. Give each subassembly its own assembly package when needed; do not explode it again in the parent.
- Unmodified bought hardware stays in the model-driven BOM.
- For any assembly containing 3D-printed parts, include one single-page printed parts list: every printed part with a thumbnail, part number, name, quantity, and material. It is a supporting list, not an engineering drawing.

## Where it runs
- WSL or Linux on the user's machine, with the handbuilt-cad venv (`[python] cad_py` in `local.toml`, empty = the repo's `.venv`). Shared venvs are read-only for agents.
- From another project: set `HANDBUILT_CAD` to the toolkit folder (`$CAD_HOME`) and put `$CAD_HOME/drawing`, `$CAD_HOME/tools/render`, `$CAD_HOME/tools/checks` and `$CAD_HOME/tools` on `sys.path` (`$CAD_HOME/drawing/README.md`). The project keeps its own specs and run scripts in its own repo; never copy the engine into it.
- Output goes to the job's run folder in the parts home (`~/cad-parts/<job>/runs/<stamp>/`, `$CAD_HOME/tools/paths.py`), never into the toolkit repo or the models folder.

## Inputs
- Full component and assembly STEPs that passed cnc-part-check and the other applicable checks. The model drives the drawing: redline the drawing, change the model if required, then regenerate. Never make a drawing differ from its model.
- Assembly and subassembly spec dicts. Common fields: `file`, `pn`, `title`, `material`, `process` (a word or the whole process note, e.g. `PROCESS: MJF, PA12`; it picks the tolerance block, DRAWING-RULES 58), `model_units` (the unit the model was designed in: Fusion's design unit, or the build script's unit; DRAWING-RULES 43), `units` (used only when the model's unit cannot be read), `company` / `logo` (title block top row), `projection` (`third` default, `first` on request), `view_modes` / `view_mode` (DRAWING-RULES 14), `note_flags` (DRAWING-RULES 101), `ortho_sheet` (`'bom'` puts an assembly's front / top / right size views on the first BOM sheet, DRAWING-RULES 13c), BOM item `mfr` (DRAWING-RULES 102), `approval_dates` (sparkCAD approvals, DRAWING-RULES 12a), `source` (the model file name with extension only; a part drawing defaults to its `file`'s name), `tol` (replaces the general tolerance block; must not name other units than the sheet's, or the build stops), `views`, `iso`, `scale`, `dims`, `ordinates`, `holes`/`threads`, `section`, `details`, `notes`, `center_marks`; BOM hierarchy and build sequence are also required. `project` and `drawn` come from the spec, then `DRAWING_PROJECT` / `DRAWING_DRAWN`, then `local.toml` `[drawing]`.
- `REVLOG.md` beside the assembly model (template `$CAD_HOME/drawing/templates/REVLOG.md`); the engine draws it as the Rev log table at the top right of sheet 1. Letters come from `$CAD_HOME/drawing/revs.py` only. Initials come from `~/.drawing-initials` / `DRAWING_INITIALS`; if missing, ask the user for the requester's initials (AGENTS.md "Initials, never agent names").
- Use real fastener-tool hardware models and real specifications, never placeholder fasteners or guessed dimensions. Verify numerical values and normative ISO syntax against authoritative sources; mark unconfirmed items TBD.
- Notes the model cannot carry: skipped fillets from the build report, approved assembly procedures, verified torque/threadlocker requirements (only when the user asks for them), approved edge-break leaders (`BREAK ALL EDGES, STD` or a user-given length; only after the user approves, never a default title-block note and never an auto-applied general note), approved thin spots if the drawing should show them, and unresolved fabrication holds. Never present an impossible interface as approved.
- BOM with process/material per part so printed vs machined vs OTS is not guessed. One model-driven identity for every BOM line and balloon across all sheets.

## Gotchas
- Units follow the model (the owner, 2026-12-21): spec `model_units`, else the STEP file's length unit. build123d always writes mm STEP files, so a part modeled with build123d but designed in inches needs `model_units: 'in'`, or its drawing comes out metric. A spec `units` that disagrees with the model only warns. Unit not readable: the UNITS box stays blank with a warning; never type a guess.
- A spec `tol` that names other units than the sheet's stops the build (`TolUnitsMismatch`), and a `source` that is not the model's file name stops it too (`BadSource`). Fix the spec; never work around the check.
- The redline tool (`$CAD_HOME/drawing/redline.py`) needs PyMuPDF in the CAD venv. If `import pymupdf` fails, setup on this PC is behind: offer the cad-doctor / cad-setup skills, never `pip install` into the shared venv.

## Holes and threads
Hole and thread callouts go on the part drawing, and in capped assembly sections/details where they matter at assembly (`$CAD_HOME/drawing/part.py` `hole_callouts`, DRAWING-RULES 21a, `$CAD_HOME/docs/CNC-MACHINING-RULES.md` CNC-THREAD-DEPTH):
- Through holes (plain or tapped) are `THRU` with no depth. Depth is only for blind holes.
- Blind taps use the actual `spec['thread_depth']` (or a modeled thread). When the hole is deeper than the thread, both are called out, e.g. `M4x0.7-6H ↧6` and `⌀3.3 ↧8`.
- If thread depth is unknown, flag it; do not invent a depth from 1.5×D. Only under-1.5×D engagement is a model-check flag, and it must not change the drawing text. Deeper than 2×D is never flagged.

## Steps
1. Storyboard the real build before making views. For each step identify what is already fitted, what moves, the true insertion path, final seating and tool access. Reverse a realistic disassembly sequence; use multiple restrained steps instead of one crowded explosion.
2. Use `asm.make_assembly(spec, out_pdf, png_prefix)` for the assembly package (balloons, BOM) and `part.make_part(spec, out_pdf, png_prefix=...)` for each machined or printed part drawing (no `out_dxf` unless the project asks; spec `process` `printed` makes a metric sheet say ISO 2768-c, otherwise ISO 2768-m). Put necessary groove, hole and hidden-interface information in capped assembly sections/details with verified ISO callouts and dimensions (THRU / actual blind depths as above).
   Part drawings follow `$CAD_HOME/drawing/DRAWING-RULES.md` rules 44-73 (the owner's drawing reviews): sheet 1 is the display sheet (standard views, one trimetric, overall dims only); the dimensioned views go on `extra_sheets` (one large view per sheet is fine); one dimensioning method, ordinate by preference, with every line named (`('ord', ...)`, origin at the bottom-left, no minus signs); a hole table (`('htable', ...)`) for patterns of about 6 or more; snap features and small features get details; inspection-critical features dimensioned fully, the model defines the rest. When unsure how to dimension a feature, look up ASME Y14.5 / ISO 129-1 practice first.
3. Keep finished subassemblies intact in the parent package. Move related groups first, then separate only what the step needs. Connect explode lines to actual mating features along insertion axes; use intermediate holes where required, never through solid material. Manually verify every automatically generated line.
4. If the assembly has printed parts, make the one-page printed parts list (PDF) with a thumbnail of each printed part from its STEP, plus pn/title/qty/material.
5. Open every exported PNG sheet yourself and check at intended print scale:
   - build order, installation locations, dimensions and access are clear and uncrowded;
   - hidden lines only where a view's display mode shows them (drawing rule 14), tangent edges dashed, no seams or mesh lines; small center-mark crosses inside every hole and boss (drawing rule 15);
   - each key dimension appears once, in the ASME/ISO-correct view, repeats as one dimension with (xN); no overlapping text, dims or balloons;
   - section views are capped (solid cut faces); the engine refuses an open cut, never work around it;
   - groove and hole details have verified dimensions, tolerances and callouts (THRU with no depth for through holes; actual thread and hole depths for blind holes, both when the hole is deeper than the thread);
   - explode routes agree with real insertion/removal paths and do not cross solids;
   - construction sketches, planes, stale circles, superseded hole marks, dangling annotations and obsolete views are absent;
   - title block filled; SOURCE shows only the model file name; the tolerance block matches the sheet's units (inch rows, or ISO 2768-m / -c on mm sheets); rev letter, Rev log and revision triangles match the model's rev (every logged letter after A has a triangle, rev-log dates match the release records, or the build fails);
   - one consistent BOM/balloon identity agrees with all sheet quantities and the actual assembly;
   - the BOM stops above the title block and any rest is on BOM sheets right after sheet 1 ("BOM CONTINUED ON SHEET N"); `layout_overlaps` in `<pdf>.checks.json` is empty (the engine fails the run otherwise, DRAWING-RULES 13a);
   - every sheet reference in notes, step text and revision marks is an anchor (`{sheet:step:3}`, `{sheets:step:1..step:7}`, `{sheet:bom}`), never a typed number, and each one points at the right sheet; `sheet_ref_problems` is empty (DRAWING-RULES 13b);
   - printed parts list is one page and every printed part has a readable thumbnail;
   - skipped-fillet notes present where needed; if chamfers or fillets are modeled, their actual dimensions are annotated, with no general edge-break note; approved unmodeled cut-risk edges use a leader `BREAK ALL EDGES, STD` or the user-given length, never a default title-block note.
   - standard views have no labels; no view repeats across sheets unless a section, detail or room needs it (`repeated_views` in `<pdf>.checks.json`); each section is in line with the view carrying its cutting line; captions sit under all dimensions and ordinates; no NOTES block on a sheet without notes;
6. Fix problems in the spec (or the model, via the redline order), regenerate and recheck every sheet. When you show the owner a changed drawing, give the old one as a redlined copy: `$CAD_PY $CAD_HOME/drawing/redline.py OLD.pdf NEW.pdf OUT.pdf --mark <new letter> --note "what changed and why"` (DRAWING-RULES 61). Never hand-edit PDFs or DXFs. Log the problem/reason, source revision and output revision; review dependency changes model, then assembly, then drawing, then PDF.
7. Report the package files and an image of each sheet, with the tool in parentheses after the model (e.g. "<assembly> Rev F (build123d)"), preserving any real unresolved fabrication holds as explicit holds. Raise only real problems. Report and ask as cnc-part-check "Asking the user" says.
8. After approval, file the models plus package with publish-to-models (the package and printed parts list go in `drawings/` of the new version folder), or follow the project's own filing rule and a PR.

## Notes
- Tests: `$CAD_HOME/tests/test_title_block.py`, `$CAD_HOME/tests/test_part_sheets.py`, `$CAD_HOME/tests/test_revs.py`, `$CAD_HOME/tests/test_drawing_settings.py`, `$CAD_HOME/tests/test_sections.py`, `$CAD_HOME/tests/test_hole_callouts.py`.
- CNC wall floors (0.030" / 0.762 mm metal, 0.060" / 1.52 mm plastic), 1.3x inside-corner radius, edge-break policy, and thread rules are in `$CAD_HOME/docs/CNC-MACHINING-RULES.md`. The in-repo Xometry guide text is `$CAD_HOME/docs/references/xometry-design-guide-cnc-machining-2025-04-16.md` (the PDF stays in the models folder, `references/`).
