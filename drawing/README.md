# drawing/

- Drawing engine (build123d + OCCT hidden-line removal): `part.py` (part drawings, one or more sheets), `partdims.py` (ordinates, hole tables, angle dimensions), `tabletags.py` (where a hole table's tags stand), `asm.py` (assemblies), `dwg.py` (sheet, title block, rev log table), `feat.py`, `hw.py`.
- `viewjobs.py` - slow assembly drawings: asks the user first (`SpeedQuestion`, spec `speed`), then draws several views at once within the free cores and memory, and keeps finished views so only changed ones are drawn again; same lines either way. Tests: `tests/test_viewjobs.py`.
- `sheetmetal.py`, `unfold.py` - sheet metal parts and weldments (DRAWING-RULES 74-103); `unfold.py` lays the formed model flat and gives its bend list (86a). Tests: `tests/test_sheetmetal.py`, `tests/test_unfold.py`.
- `asked.py` - what goes on a drawing only when a person asked: build steps, a bought part's drawing, a finish (DRAWING-RULES 40b, 40c, 43a). Tests: `tests/test_install_steps.py`, `tests/test_made_any_way.py`.
- `finishes.py` - the finish list and its wordings (43a); `python drawing/finishes.py` prints it. Tests: `tests/test_finish_list.py`.
- `meshparts.py` - a part of an assembly that only comes as a mesh (16g). Tests: `tests/test_mesh_in_assembly.py`.
- `offparts.py` - balloon leaders off the other parts of an exploded view (24a). Tests: `tests/test_leader_off_parts.py`.
- `balloonlayout.py` - balloon patterns and spacing a person picks, spec `balloon_layout` (27c). Tests: `tests/test_balloon_layout.py`.
- `modelflat.py` - the flat pattern the designer's model holds, read from the files its export leaves beside the STEP; adds one to a part built by a script (DRAWING-RULES 86a). Tests: `tests/test_model_flat.py`.
- `ktable.py` - the user's own K factor table, `k-factors.csv` in their project or models folder (DRAWING-RULES 83a). Tests: `tests/test_k_table.py`.
- `gate.py` - is this drawing ready? Turns the check report into open items, a READY / NOT READY line and an exit code (DRAWING-RULES 111); `textcheck.py` reads the words typed into a spec (13b, 42, 110). Tests: `tests/test_drawing_gate.py`, `tests/test_drawing_gate_engine.py`.
- `typed.py` - the decimals the engineer typed, for the printed sizes (DRAWING-RULES 50a). Tests: `tests/test_model_decimals.py`.
- `scales.py` - the standard scales, and a scale a person types for a sheet or a view (DRAWING-RULES 44a, 44b). Tests: `tests/test_typed_scales.py`.
- `redline.py` - the light redline of a PROPOSED change on the old drawing, and (`--compare`) the agent-only old / new overlay (DRAWING-RULES 61).
- `revs.py` - rev letters (A..Z skipping I, L, O, Q, then AA ...), clerical decimals, and the per-model `REVLOG.md`. Tests: `tests/test_revs.py`.
- `DRAWING-RULES.md` - the drawing rules, a line or two each, with what holds each one; `DRAWING-DETAILS.md` - the numbers, exceptions and history behind them, by the same number.
- `templates/` - `REVLOG.md`, `DRAWING-REVS.md` (revision register with Made with and Evidence columns), `MADE-WITH.md`.
- `settings.py` - title-block `project` (spec, then `DRAWING_PROJECT`, then `local.toml` `[drawing]`, then `PROJECT`) and the initials rule (DRAWING-RULES 32): `requester_initials()` reads env `DRAWING_INITIALS` / `~/.drawing-initials`, prompts a human once, stops an agent. Tests: `tests/test_drawing_settings.py`, `tests/test_initials.py`.

## Using the engine from another project
A project repo keeps its own job specs and run scripts and imports the engine from a handbuilt-cad checkout:
```python
import os, sys
HB = os.environ['HANDBUILT_CAD']            # path to a handbuilt-cad checkout
for d in ('drawing', 'tools/render', 'tools/checks', 'tools'):
    sys.path.insert(0, os.path.join(HB, d))
import part, asm, revs                      # part.make_part(spec, pdf, dxf, preview_prefix)
```
Put `company` (or a `logo` picture) in the spec, or in `local.toml` `[drawing]`, for the title block's top row; units come from the model (`model_units`, else the STEP file; DRAWING-RULES 43). DRAWN is not set in a spec: it is the Rev A BY of the rev log (new log: `revs.add_release(...)` with no `by` uses the requester's initials). The engine's rules (view display modes per view, tangent edges dashed, note flags, small center marks inside each circle, rev log table top right of sheet 1 from `<part no>.REVLOG.md`, model/drawing letters match, letters skip I/L/O/Q then AA, AB ...) are in `DRAWING-RULES.md`. Renders: `tools/render/smooth_render.py` (smooth shading, no mesh lines).

Assembly spec keys for the balloon, exploded-view and label rules (DRAWING-RULES 24-30): item `primary`, `no_balloon`; spec `iso_balloons`, `exploded`, `label_views` (`labels`, `wires`, `text_h`), `tol`; part specs `stage_sheets`, `stage_items`, `stage_notes` (DRAWING-RULES 31); step keys `hide`, `restart` (DRAWING-RULES 31a). Every run writes `<pdf>.checks.json` beside the PDF. Tests: `tests/test_drawing_rules.py`.
- `explode.py` - exploded views and install steps move BOM rows, never pieces of one, along their own axes; every assembly has one; a sub-assembly is one BOM row (DRAWING-RULES 25a-25c, 102b). A move is `(item, (dx, dy, dz))` or `(item, [(dx, dy, dz), ...])` for a path with corners. Tests: `tests/test_exploded_rows.py`.
- `bomcheck.py` - parts list rows: part number, description, one row per number (DRAWING-RULES 102). `revcompare.py` - what changed since the last issue and whether it takes a full letter (DRAWING-RULES 4, 5, 33). Tests: `tests/test_bom_and_rev_letters.py`.
- `boards.py` - a circuit board row drawn as a plain board with its main parts; row keys `pcb`, `pcb_show` (DRAWING-RULES 16f). Tests: `tests/test_circuit_boards.py`.
- `threads.py` - a modeled thread, or a bore the engineer gave a thread, drawn as the thread symbol; the part is measured with a plain cylinder in its place (DRAWING-RULES 16b). Tests: `tests/test_thread_symbol.py`.
- `revmarks.py` - revision triangles (DRAWING-RULES 33): `apply()` draws them on sheet 1 before render and reports into `<pdf>.checks.json`. Tests: `tests/test_revmarks.py`.
- `angled.py` - which sizes fix a flange or web that is not square to the view, and which are missing (DRAWING-RULES 80). Tests: `tests/test_angled_flanges.py`.
- `cutouts.py` - slots and cut-outs on the flat pattern sheet (DRAWING-RULES 81a): what shape each one is, its callout, the places that locate it. Tests: `tests/test_flat_cutouts.py`. Where every ordinate's line starts and on which side it goes: `sheetmetal.flat_ordinates` (rule 62a), `tests/test_ordinate_lines.py`.
- `auxview.py` - holes that no main view looks straight at (DRAWING-RULES 21c): an auxiliary view along them (`VIEW A-A`, its viewing line with two arrows, the sheet and zone when they are on different sheets, hole places, the face's angle), an added sheet or a section when it doesn't fit, warnings for whatever is left. Tests: `tests/test_auxiliary_views.py`.
- `draftcheck.py` - drafting-practice check on part drawings (DRAWING-RULES 109): lists dimensions, leaders and slots that break rules 13a, 47-50, 53, 62-64, 72 or 107 under `drafting_warnings` in `<pdf>.checks.json`; warnings only. Tests: `tests/test_drafting_checks.py`.
- BOM overflow and layout check (DRAWING-RULES 13a): `asm.bom_plan` keeps the BOM above the title block and moves the rest to BOM sheets right after sheet 1; `dwg.layout_problems` fails the run (`LayoutOverlap`, `layout_overlaps` in `<pdf>.checks.json`) when anything touches the title block, tolerance block, rev log or border. Tests: `tests/test_bom_overflow.py`.
- `sheetrefs.py` - sheet anchors (DRAWING-RULES 13b): write `{sheet:step:3}`, `{sheets:step:1..step:7}`, `{sheet:bom}` in notes and step text, never a sheet number; `make_assembly` numbers them after layout and fails (`SheetRefError`, `sheet_ref_problems`) on a typed number or an anchor that does not resolve. Tests: `tests/test_sheet_refs.py`.
