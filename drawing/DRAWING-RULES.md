# Drawing rules (drawing engine)

**This is the one drawing template** (the owner, 2026-12-21). Each rule stands here once, in a line or two, and ends with what holds it. The numbers, exceptions, history and engine names behind a rule are under the same number in [DRAWING-DETAILS.md](DRAWING-DETAILS.md): read that entry before you change what the rule covers, or when the line here does not answer your question. Both bind; where they differ, the newer date wins, and the other is corrected.

| Tag | What holds the rule |
|---|---|
| `[gate: key]` | the build finds a miss and prints DRAWING NOT READY; the drawing can't go out until it is fixed or a person accepts it (rule 111) |
| `[build: test]` | the engine draws it this way, or stops; that test keeps it so |
| `[release: test]` | the release check fails a version folder that breaks it |
| `[hook: test]` | a hook refuses it |
| `[look]` | no script can judge it: look at every sheet yourself |
| `[person]` | a person decides; ask |

`python scripts/rule_list_check.py` fails a rule with no tag, a tag that points at nothing, a check with no rule, a rule that is too long, and a number missing from one of the two files; `--table` prints the whole list by what holds it, `--look` only what you must look at yourself.

A change to the template updates the rule here, its entry in the details, the engine, its tests and the engine rule date (`engine_rules` in `<pdf>.checks.json`) together, plus one plain line in `TEMPLATE-LOG.md` (`python scripts/markers.py drawing-log "..."`; a test fails without it). SR Drawing (`living-relation/sr-tools`) and any repo that keeps a copy (stamp `hb-drawing-template.json`) follow from the merged change.

## Revisions
1. **The model drives the letter and the drawing matches:** CAD-RULES 1. [build: test_revs]
2. **Letters:** A to Z without I, L, O and Q, then AA, AB ... (same skips). [build: test_revs]
3. **Rev A is for brand-new models only.** An existing model's letter counts its past releases (merged PRs that changed the model; no history: saved versions where it changed). Never convert an old rev number. [person]
4. **Model change** (fit, form or function): the next letter, decimal reset (C.02 -> D). A changed material, finish, BOM part number or quantity, tolerance, thread, process or weld is one too. Compare the STEP with the last filed one first (CAD-RULES 2). [gate: rev_change_problems] [build: test_step_diff, test_bom_and_rev_letters]
4a. **One letter a day where nobody approves:** a model changed again on the day its newest letter was made keeps that letter; the change is added to its rev log row and its version folder is filed again. A job with an approval step (57a) takes a letter per release. [build: test_bom_and_rev_letters, test_rev_folders]
5. **Clerical rev:** layout and wording only, on a released drawing: add a decimal, C -> C.01. Each build is compared with the last issue; one difference may keep the letter when named with its reason (`rev_same_ok`). [gate: rev_change_problems] [build: test_revs, test_bom_and_rev_letters]
6. **Workflow:** a proposed change is approved on a redline (61), then the model is fixed, then the drawing is made again; the owner gets only the new PDF. Never hand-edit a drawing. [gate: pdf_sha] [release: test_release_structure]
7. **File names:** each project decides whether they carry rev letters; by default they don't. [person]
7a. **A template change does not reissue an approved drawing.** It moves to the current template at its next issue for another reason. [person]

## Rev log
8. **Every drawing has a rev log**, top right on sheet 1: ECR, Rev, Description, By, Date. ECR = the change request number, blank where there is none. The date prints YYYY-MM-DD, like the title block; the rev log file keeps dd/mm/yy. The four short columns are only as wide as their longest text; Description has the rest. By = the person who asked for the change (32). [gate: release_warnings] [build: test_revlog_table]
9. **One entry per PR or release,** never per edit. [build: test_revs]
10. **Clerical revs (.01 ...) stay out of the table;** the REV box still shows `D.01`. Rev A's description is always `Initial`. [build: test_revs]
11. **The table shows the newest 6 rows;** older ones drop off. [build: test_revlog_table]
12. **The source is the rev log file beside the model's STEP:** `<step name>.REVLOG.md`, or `REVLOG.md` when the folder holds one model. [build: test_revs]
12a. **Each letter's date comes from its release record, never typed.** The sparkCAD approval date wins; else the version folder's SUMMARY.md or a release manifest. A letter with no record keeps its typed date. [gate: revlog_date_problems]
13. **The rev log keeps clear of views and the title block.** See 13a. [gate: layout_overlaps]
13a. **Nothing touches the title block, tolerance block, rev log, border or another table,** on any sheet, and no text leaves its box or runs over other text. A BOM that does not fit goes on BOM sheets right after sheet 1; sheet order: sheet 1, BOM, labels, install steps. [gate: layout_overlaps, drafting_warnings]
13b. **Sheet numbers are never typed.** Use an anchor: `{sheet:bom}`, `{sheet:step:3}`, `{sheets:A..B}`. Part drawings have no anchors: a typed number must exist. [gate: sheet_ref_problems, typed_sheet_numbers]
13c. **The assembly's front / top / right size views can go on the first BOM sheet,** drawn larger (`ortho_sheet: 'bom'`); only when the BOM needs a sheet of its own. [build: test_bom_overflow]

## Lines and views
14. **View display modes, as in SOLIDWORKS; the front view sets them for every view projected from it,** sections, details and auxiliary views too; trimetrics have their own. Hidden lines removed (default), hidden visible, wireframe, shaded with edges, shaded. Hidden lines come only from the mode. Tangent edges show in every line mode as thin dashed lines (the owner; ISO has thin solid). [build: test_owner_template, test_drawing_rules]
15. **Center marks are small and stay inside their circle:** a thin plain cross, arm 0.6 x the radius, 2.5 mm at most; one for concentric circles. [build: test_center_marks]
16. **Never draw cylinder seams or mesh facet lines, in any mode.** Views come from the exact model, never a mesh. [build: test_hlr_covered] [gate: covered_lines_unchecked]
16a. **Tangent edges:** see 14. [build: test_drawing_rules]
16b. **A modeled thread is drawn as the thread symbol, never tooth by tooth.** The symbol names no thread: the size stays in the callout, and only where the engineer gives it (21a). A trimetric shows a plain cylinder. [build: test_thread_symbol]
16c. **Drawings come from solids: a body made from a mesh draws as its outline only, and so does a very small part** (under 2 % of the view). Use the real solid; `real_facets` when the flats are the design. A real solid with many small slopes draws every line. [build: test_mesh_part_refused]
16d. **A scan or a mesh is never the part on a drawing.** No drawing is made of it and nothing is dimensioned: the build stops and says to rebuild it as a real model first. A real model with curves, splines or many small faces is drawn as always. [build: test_mesh_part_refused]
16e. **No cosmetic threads in an assembly drawing, unless a person turns them on.** An assembly drawing draws no thread lines (16b) in any view, at any size: a threaded part there is a plain outline. A person turns them on with spec `cosmetic_threads`: `True` for every view, or the names of the views that get them (`['front']`, `'iso'`). A part drawing shows its thread lines as before, and a thread size a person wrote stays either way. [build: test_thread_symbol]
16f. **A circuit board in an assembly drawing is a plain board with its few main parts, never every component:** connectors, parts that touch another part, the tallest, and the screw holes. The engineer can name others (`pcb_show`) or draw all of it (`pcb: False`). The model and the board's own drawing do not change. [build: test_circuit_boards]
16g. **A part that only comes as a mesh is always drawn in its assembly or weldment,** as its outline, and never holds the drawing. One that gives no lines at all is left out of the views; its parts list row stays. [build: test_mesh_in_assembly]
17. **Renders are smooth-shaded,** no mesh lines: CAD-RULES 6. [person]
17a. **Nothing left over on a sheet:** no construction sketches, planes, stale circles, old hole marks, dangling notes or obsolete views. [look]
18. **Name the tool that made the model** in parentheses: CAD-RULES 12. [release: test_release_structure]

## Edges and walls
19. **Edge breaks are never auto-applied.** Never note, or ask about, an edge that is not modeled. A modeled chamfer is dimensioned and a fillet gets its radius, unless the user says it is a "break all edges" callout (`break_edges`). Breaks to be modeled: 45° chamfers, not fillets. [build: test_edge_notes_dims]
20. **Fillets go last; one that fails is skipped and listed:** CAD-RULES 11. No fillet on inside edges of CNC parts: put the tool radius (1.3 x the nearest tool) in the profile. [person]
21. **Walls:** CAD-RULES 7. [person]

## Holes and threads
21a. **Call out actual hole and thread geometry.** A thread only where the engineer gives it, printed as written. `THRU` only when the hole goes all the way through: any metal left prints the depth. Walls in line with the hole are named: `THRU ALL`, `THRU NEAR SIDE ONLY`. A blind thread shows its real depth, and the hole's own when deeper. Unknown depth: flag it, never invent one. [gate: hole_flags, drafting_warnings] [build: test_hole_callouts, test_thru_or_blind]
21b. **A counterbore or countersink is called out in a view that shows it or its through hole,** with the model's own diameter and angle. On the far face of a through hole it ends in `, FAR SIDE` (`BOTH SIDES` when the near face has the same); a view of that face on the sheet sizes it there instead. Drill points are not called out. [gate: drafting_warnings] [build: test_countersinks, test_hole_visible]
21c. **A hole in an angled face gets an auxiliary view** square to that face, showing every visible edge of the whole part, with an arrow in the parent view; its label stands nearer to it than to any other view; never sized on the oval a standard view shows. No room: another place or sheet. Nothing shows it: a section. Not in bent sheet metal (81). [gate: drafting_warnings]
21d. **One leader per hole, and only on a hole the view shows.** A hole on the far face goes in the view that looks at it, never under the callout of a hole in front of it; a count (`2×`) covers only holes that view shows; one no view shows gets a section, which counts only the holes it cuts through and places them. [gate: drafting_warnings, sizes_missing] [build: test_hole_visible]
21e. **Two blind holes drilled toward each other get a section along both and a detail of the wall between them when the engineer asks for it** (`wall_section`), with no sizes there, so the pair is not taken for one through hole. Never added unasked, and nothing warns about a thin floor or wall. [build: test_hole_visible]

## Files
22. **STEP is the deliverable;** no STL unless a print job needs it: CAD-RULES 13. [release: test_release_structure]

## Sections
23. **Section views are capped,** cut faces filled and hatched: CAD-RULES 15. [build: test_sections]

## Assemblies: balloons, exploded views, labels
24. **A balloon only where its part is clearly visible,** its leader ending on that part and on no other. [build: test_drawing_rules] [look]
24a. **A balloon's leader in an exploded view keeps off other parts where a free place exists.** Where none does it stays, as a note. [build: test_leader_off_parts]
25. **Hidden parts are ballooned in an exploded or alternate view,** joined to their place by a dotted line. Every BOM item with a model has a balloon somewhere. [gate: not_ballooned]
25a. **An exploded view moves the rows of its own BOM, never pieces of a row.** A sub-assembly moves as one piece; its own drawing explodes it. Screws of one row may move apart, each whole. [gate: explode_problems]
25b. **Parts move the way they install:** straight steps along their own axes, never diagonal, turned or through another part. A fastener backs out along its own axis, on the side it goes in from in the model; an O-ring comes out last. One dotted line for each copy of a row. [gate: explode_problems] [look]
25c. **Every assembly drawing has an exploded view,** as many as it takes to balloon every BOM item and no more; an install step that moves a part counts. Weldments: 97. [gate: explode_problems]
26. **No balloons on the first (assembled) 3D view when another view can show them.** Order: exploded view or step, then front / top / right, then the assembled view. Weldments: 97. [build: test_dim_style]
27. **Balloons never overlap or crowd:** 2 mm between circles, 4 mm between tips. [gate: balloon_views] [build: test_open_bores_text_balloons]
27a. **Leaders stay off other balloons, texts and leaders where they can:** longer leaders first, then the item's balloon goes to a view with more room; every item keeps one balloon. Leaders that touch or lie on each other count as a crossing. One that still crosses is a warning, never an open item. [build: test_leader_crossings, test_balloon_room]
27b. **A hole callout's leader keeps 1.5 mm of paper clear of every other hole** where a place allows it. [build: test_leader_off_holes]
27c. **A person can pick the balloon layout,** for the whole drawing, a view or a step (`balloon_layout`): best fit (the default), frame, circle, above, below, left, right, above and below, left and right; spacing tight, normal or loose. Rules 24-27a still hold. No room: closer together, then best fit, and the build says so. Never pick one unasked. [build: test_balloon_layout]
28. **A note label beside a balloon** says what that part serves (`label_views`). [build: test_drawing_rules] [gate: balloon_views]
29. **Wire labels at connection points** carry the project's own text; the engine never makes one up. [build: test_drawing_rules]
30. **Every drawing writes a check report,** `<pdf minus .pdf>.checks.json`, filed beside the PDF. [gate: report, ok] [release: test_release_structure]
31. **A drawing carries install-step sheets (`stage_sheets`) only when a person asks for them** (40b); the shop sheet stays sheet 1. [build: test_install_steps]
31a. **Install steps add up.** A step shows what is fitted, what it fits and nothing else; a part left out is named on the sheet (`hide`). No script tests that a part can travel into place: look. [gate: step_problems] [look]
31b. **Steps show the real build:** fitting order, true insertion path and tool access, in several restrained steps instead of one crowded explosion. Explode lines run between mating features, never through solid material. [look]
32. **Initials: DRAWN is Rev A's person, BY is the requester, never an agent.** Missing: ask, never make them up. [build: test_initials]
33. **Revision triangles:** one near each view a full letter changed (off its upper right corner, never on the view), and one beside the BOM when a part number, quantity, material or finish changed or a row is new, however many things changed there; the rev log's description says what. No leader, no bracket. Two letters shrink to fit inside; the triangle keeps its size. None for clerical revs and Rev A. Old ones stay unless `rev_marks_accumulate: false`. [gate: rev_marks_missing, rev_marks_in_table, rev_marks_unplaced, rev_change_problems] [build: test_revmarks]

## Model structure
These are about the model; the full rule is in CAD-RULES.md.
34. **One part is one solid:** CAD-RULES 20. [release: test_release_structure]
35. **Every part and subassembly is its own file:** CAD-RULES 21. [release: test_release_structure]
36. **SR Fasteners, always:** CAD-RULES 22. On the BOM: 104. [build: test_fastener_pns]
37. **AP242 STEP, plus .f3d when needed:** CAD-RULES 13, 23. [release: test_release_structure]
38. **One source-of-truth assembly:** CAD-RULES 24. [person]
39. **Retention: two versions per assembly:** CAD-RULES 16, 19. [release: test_release_structure]
40. **Assembly packages and part drawings.** Every assembly (more than one part) gets a package: where each item goes, critical interfaces. Every made part gets its own drawing, cut-only and bent parts, weldments and welded pieces too. Bought parts and fasteners need none. All of this is required for a design that goes into a PDM system (sparkCAD); a personal project gets the drawings the owner asks for. No DXF unless asked. [release: test_release_structure] [look]
40a. **An open fabrication hold prints as a hold,** and an interface that cannot be made or fitted is never shown as approved. [look]
40b. **A drawing shows the models and their exploded views; anything else only when a person asks.** Build step sheets need the initials of who asked (`asked_for`). [build: test_install_steps]
40c. **No drawing of a bought part unless a person asks for it** (`asked_for`). One that is asked for has no rules for its dimensions. [build: test_made_any_way]
40d. **Less is more: a note is industry standard practice, or it is not there.** No note for what the views clearly show, and none on how parts go together (`BOLT IN HEAD FIRST`, `INSTALL A BEFORE B`) unless a person asks (`asked_for`). [build: test_assembly_notes] [person]
41. **Printed parts list.** An assembly with 3D-printed parts gets one page: thumbnail, part number, name, quantity, material. [release: test_release_structure]
42. **Material on the drawing and BOM:** the model's own. A person may type over it on one drawing, which is noted; never blank, never guessed: CAD-RULES 27. [gate: blank_materials] [build: test_material_from_model]

## Title block, units and tolerances
43. **Units follow the model; the title block follows one template,** with a DOCUMENT TYPE box. Zones: letters from the top down, numbers from the left. Lines: 0.5 mm wide, 0.25 mm thin, frame 0.7 mm. [build: test_title_block, test_title_text_fits, test_company_lock] [gate: units_warnings, company_row]
    - Units come from the model (`model_units`, else the STEP), never assumed. Unreadable: the box stays blank.
    - Company row: this PC's company and logo on the owner's designs, locked. `customer: <name>` prints the customer's; `customer: False` a blank box; a personal project never prints the company logo.
    - SOURCE: the model's file name only. DESCRIPTION: without the part number. No project name.
    - Bottom row: SCALE, UNITS, SIZE, SHEET, DRAWN BY, APPROVED BY, DATE. Initials only, one date (57).
    - The finish is a note, only when the engineer asks for one: see 43a.
    - Every value prints at one size; only text too long for its box wraps or shrinks. Boxes never move.
43b. **The sheet template sets the paper size:** 11 x 17 (B) unless the spec's `sheet_size` or this PC's `local.toml` names another of SolidWorks' sizes: A, A portrait, B to E, A4, A4 portrait, A3 to A0. Typed page places are for the size they were typed on. [build: test_sheet_sizes]
43a. **A finish prints only when the engineer asks for it:** picked from the finish list (`python drawing/finishes.py`) or typed, as the note `FINISH: ...`, with the engineer's initials in `asked_for`. Never added by itself. [build: test_finish_list]
98. **Sheets 2 and later carry one thin continuation strip, not the full title block,** and point to sheet 1 for tolerances and notes. [build: test_title_block]

## Part drawings: the owner's drawing reviews

### Views
44. **Standard views carry no label, on part and assembly drawings alike.** Sections and details keep their captions. [build: test_part_sheets]
44a. **The SCALE box prints the scale that sheet is drawn at, never words.** The front view and every view projected from it share it. A view at another scale prints `SCALE n:n` right under it, or beside its letter above it. The engine picks ISO 5455 scales only (1:2, 1:5, 1:10 ...). All steps on a step sheet share one scale. A tables-only sheet prints sheet 1's. The standard steps never end, so an assembly of any size gets a drawing. [build: test_scale_box, test_typed_scales]
44b. **A person can type any scale, for a sheet or for one view** (`'1:12'`). It is drawn and printed exactly as typed. When it does not fit, the drawing is not ready and says the largest scale there is room for; never swap it. [gate: typed_scale_problems] [build: test_typed_scales]
45. **Sheet 1 is the display sheet:** the standard views, one trimetric, only the overall sizes. Detailed views go on sheets 2+ (`extra_sheets`), one large view per sheet is fine. A view repeats only for a section, a detail or room (`repeated_views`). [build: test_part_sheets] [look]
46. **Sections project in line with the view that carries the cutting line.** Third angle; first angle on request. A section drawn turned shows a curved arrow and the degrees. [gate: build_warnings] [build: test_part_sheets, test_sections]
47. **Snap features** (tabs, bumps, clips) get a detail of the face and a sectioned detail of the profile, dimensioned; never a note or an over-the-bumps size. [gate: drafting_warnings]
48. **A feature too small to read at the sheet scale** gets a detail or an ordinate line of its own, never two near-equal sizes. [gate: drafting_warnings]

### Dimensions
49. **Dimension every feature needed to inspect the finished part, on the views:** where its shape is true and clearly seen, never on a trimetric, an angled view or a hidden line. Text stays off the part, longer sizes outside shorter, each size once, repeats as `n×`. Sections and details are the exceptions. [gate: unclear_dims, drafting_warnings] [build: test_clear_view]
49a. **A diameter, outside or inside, is called out only on its full circle, never in a side view, unless that is a section along it that is necessary or asked for.** A circle only the other side shows gets that view; one no end view shows (a neck, a groove in a bore) gets a section. Ends and end chamfers go in the side view. A diameter that is the whole part replaces that overall size. [build: test_posts] [gate: sizes_missing]
50. **One dimensioning method per drawing.** Ordinate where possible; never mixed with baseline, chain or plain linear. Ordinates run below and left from the 0,0 corner. On assemblies: overall sizes in parentheses. [gate: drafting_warnings, dims_made_ordinate]
50a. **A dimension shows the model's own size with the decimals the model shows for it; the drawing never picks a precision or a tolerance.** Its size picks the tolerance, never its decimals (58). A STEP does not say its decimals: print the size plain, no zero added. An inch size under 1 keeps its zero, `0.1875`. A size the block's ranges do not cover gets no tolerance from it, and that is fine. [build: test_model_decimals] [gate: typed_decimals_differ, typed_sizes_unused]
50b. **Every drawn step has a size,** each flat face square to X, Y or Z, the centre of an open round cut both ways, and every outside diameter with its chamfer (49a). A hole table's SIZE, a callout's width and depth (`3.4 WIDE`) and a rule 64 note count; one given by another note or a standard is named in `sizes_ok`. [gate: sizes_missing]
50c. **The engineer may add zeros to any one dimension, and only zeros** (`add_zeros`). Only when they ask; a digit that changes the size stops the drawing. Their own tolerance or note prints as typed. [build: test_added_zeros]
50d. **Engraved or raised text is called out by its letters, depth, font and font size, on a thin line that places it both ways.** In an angled face: on a view square to it (21c). On a bent part: on the flat pattern too. Color only when given. Font and size come from the CAD sketch or the engineer (`engraved`), never guessed; one not given is left out, noted. One sheet note may give depth and font for all (`engraved_note`); one that differs says its own. [gate: engraved_text_problems] [build: test_engraved_text]
50e. **A part is dimensioned the same however it is made.** A 3D printed part, or one of any other process, gets every hole, slot and radius with its place, like a machined one; only its tolerance block differs (58). No size stands in parentheses unless the engineer types it so. A purchased part keeps its lighter sheet. [build: test_made_any_way]
51. **A dimension never names or describes its feature:** the value, its symbols (`R`, `⌀`, `×`, `°`, `↧`), its count and its tolerance, and nothing else. No `TOP FACE`, `SLOT`, `LEFT`, `INSIDE` or bend name beside a value. A name typed on an ordinate shows only in the check report. 0,0 is bottom-left. [gate: drafting_warnings] [build: test_no_feature_names]
52. **Hole table** for about 6 or more like features that crowd a view: `TAG | X LOC | Y LOC | SIZE`, a full size on every row, same 0,0 as the ordinates, marked by a small circle. It never replaces dimensions of other features. Each tag stands in or right beside its own feature, or a leader runs from it there. [gate: htable_problems, htable_tags_off] [build: test_hole_table_tags]
53. **A slot is its end radius and a place for each of its two radius centers:** `2× R5`, a blind slot with its depth (`2× R5 ↧6`); no place and no mark on its middle. The same on every part, however it is made, flat pattern included (81a), and only in a view square to it. Another way: 53a. An open notch: width, end radius, that radius's center from the edge, spacing. [gate: drafting_warnings] [build: test_slot_centers]
53a. **The engineer may pick another way to size a drawing's slots, one way per drawing:** `slot_style` `radius` (default, 53), `center_to_center` (`10 X 26 CENTER TO CENTER THRU`), `overall` (`10 X 36 OVERALL THRU`) or `separate` (two dimensions on the slot). Those three place the slot by its middle; `slot_marks` `all`, `ends` or `center` picks their marks. Never set by how the part is made. [build: test_slot_styles]
54. **Inside and outside radii are separate callouts,** count first (`2× R5`), with no word for which is which (51), the leader on an arc that shows in that view. A count on a radius or chamfer covers only what its view shows; covered ones go in the view that shows them, added when the sheet lacks it. [gate: radii_not_shown] [build: test_edge_notes_dims]
54a. **A bend's radius gets no leader on the folded views of bent sheet metal:** the bend note and the bend table give the inside radius (78, 83). A bend that differs from the note gets its inside radius, called out from the open side of the bend, over no line of the part. Never an outside radius. [build: test_bend_radius_inside]
54b. **A radius is called out in the view that shows it largest when it is under 2 mm on paper, and its center gets a center mark.** The mark goes on the radius the leader points to. [build: test_no_feature_names]
54c. **A round-bottom groove no view shows from its end** gets its ends and centre in the view that faces it, and its radius in a section across it, enlarged when under 2 mm on paper. [build: test_sizes_given] [gate: radii_not_shown, sizes_missing]
54d. **Every groove gets a section view across it,** round, flat, V or dovetail, straight or a ring, even when another view shows its end. Places of its sides and bottom no dimension gives go there; one section serves all it cuts. [build: test_grooves]
55. **Callouts and notes name only what is on that drawing:** see 105, 106. [gate: naming_warnings]
62. **Each dimension goes on the side of the view nearest its feature.** Extension lines do not cross the view when there is another way; two extension lines may cross. The value sits in a break in its line, centered between the extension lines (not above it, as ISO has it: 110). Extension lines start 1 mm off the feature and end 1 mm past the arrow. [gate: dim_crossings, drafting_warnings]
62a. **Every ordinate's line runs to the feature it places,** never stops at the part's outline. It starts on the centre mark, or 1 mm off an edge; text moves out of its way first. Close values stand 2.5 text heights apart, on jogged lines. Every place reads on the same two sides, below and left beside 0,0, bend lines too; only one whose line would run through another feature's opening goes to the other side. [build: test_ordinate_lines]
62b. **An ordinate's line stops at the first feature it places,** the one nearest its value; it never runs on to the next one or across the view. When more features share the place, the value carries their count, count first (`2× 60`). A slot or cut-out is one feature. [build: test_ordinate_lines]
63. **A leader ends on the feature it names.** [gate: drafting_warnings]
108. **Every annotation leader ends in one small closed filled arrowhead,** never a dot, a ring or a bare end. [build: test_leader_arrows]
108a. **Every annotation leader leaves its feature at an angle and ends in a level line** to its text, balloon or flag; never one straight line. A hole's leader points at the hole's centre. [gate: leaders_not_bent] [build: test_leader_arrows]
108b. **A callout's words never stand on the part:** hole, slot and radius callouts go off the view's outline, on the nearest clear side, the leader running out to them; a leader that has to cross a bend line or a location line counts as longer. Machined parts and flat patterns alike. No room off the view: a warning, never an open item. [build: test_callouts_off_part]
64. **Busy parts: dimension the critical features fully and well** (mating, fit, load, inspection); the 3D model gives the rest and a note says so, which clears 50b and 54 for them. [gate: drafting_warnings] [look]
65. **Patterns: dimension every member,** by ordinates or a hole table. No minus signs: 0,0 is bottom-left, and a mirrored view (below, behind, left) keeps its 0 lines on the same edges of the part. A slot's end radius prints with its value, `2× R5` (53). [gate: build_warnings] [build: test_open_bores_text_balloons]
66. **Research before guessing:** see 110. [person]
67. **A section, detail or angled view has its letter right above it,** clear of every dimension there: `A-A`, `B (2:1)`. [build: test_part_sheets]
68. **A detail is for a feature too small to read in its view,** never a plain edge. It keeps the scale you asked for and has a clear spot (`at` places one by hand). [gate: detail_scale_changed, details_empty] [build: test_detail_holds_a_feature]
69. **Hole tables also list pattern datums** (what their 0,0 is). [look]
70. **Each view names its 0 line;** heights start at the mounting face on every view. [look]
71. **A detail's letter and scale stand above it,** and the lines from two circles to their details (view links, not leaders) never cross each other's circle or text. [build: test_part_sheets] [look]
72. **Dimension text inside a small detail keeps clear of the angle text.** [gate: drafting_warnings]
73. **A detail linear dimension with a negative offset goes below** (`'h'`) or left (`'v'`). [build: test_part_sheets]

### Feature names and notes
105. **A part drawing names each feature by its own shape,** never by what passes through or sits in it: SLOT, NOTCH, POCKET, TAB. Two of a kind: by size or place (`LONG SLOT`, `END A`). Covers every label, name, tag, caption and note. [gate: naming_warnings]
106. **Notes name only this part.** Faces by place (`TOP FACE`), not by use. Never "check by fitting the mating part". [gate: naming_warnings]
107. **An ordinate label sits beside its own feature;** no size repeats on another view. See 49. [gate: drafting_warnings]
109. **Drafting-practice check on every part drawing:** each entry names the rule, the view, the dimension and the fix. [gate: drafting_warnings]
110. **ISO standards first** (the audit table in the details says what each rule follows)**, then accepted shop practice, then the CAD programs; never assume or guess.** Look them up online (free standards text, Machinery's Handbook, shop guides, CAD help) and link each. Name a standard only for text you have read (`standards_read`) and say which you could not read. Where a source differs from these rules, these rules win: say so in one line. [gate: standards_not_read] [person]
111. **A drawing with an open item is not ready, and does not go out.** Fix it, or a person accepts that one line by name (`accepted`), never an agent. Shown for a decision, it is called NOT READY. [gate: checks_off, build_warnings, release_warnings] [hook: test_drawing_ready_hook] [release: test_release_structure]
111a. **A drawing check looks at the drawing, never at what the model owns:** which way a screw goes in, its finish, how a thread is modeled. The model is the engineer's. [build: test_drawing_gate]

### Sheet and template
56. **A sheet with no notes has no NOTES block.** [build: test_part_sheets]
57. **Title block: APPROVED BY and DATE are one stamp, filled together when the engineer approves.** Never the day it was drawn, never filled in by an agent. The rev log row has the same date. [gate: approval] [build: test_approval_stamp]
57a. **No approval step, no waiting:** most jobs have none (a personal project, anyone on their own): the letter prints as soon as the drawing is made, APPROVED BY and DATE may stay blank and nothing holds the drawing for it. A job with one (spec `approval_process`, or approval records) prints no letter in the REV box until approved; its rev log and triangles show the letter. [gate: approval] [build: test_approval_stamp]
58. **One tolerance block, an ISO class with its own numbers by size:** `SIZES AND DISTANCES, ISO 2768-m`, then ranges (`TO 30 ±0.2`), `ANGLES ±1°`, `TOLERANCING ISO 8015`. The process picks the class (locked table in the details); inch sheets print the limits converted, never looser, as `CONVERTED FROM`. The size picks its tolerance, not its decimals. A tolerance beside a dimension is only ever the engineer's own. The engineer's own block (`tol`) wins. [build: test_tolerance_table] [gate: added_tolerances]
58a. **Ask how a part is made before its first drawing,** once, on a card; assemblies are never asked. [build: test_process_question]
58b. **A part made by more than one process: one ISO class, the loosest of its processes;** a welded part takes its weldment class. No second column and no mark after a size. A size that must be tighter gets the engineer's own tolerance beside it. [build: test_one_tolerance_set, test_tolerance_table]
58c. **A 3D print has one block per print method, width and length (XY) apart from height (Z). MJF: one class in every direction**, with no arrow. With the engineer's build direction: an `XY` class and a `Z` class, and one arrow marked `Z`, `BUILD DIRECTION`, on sheet 1. Without it: the height class. The program never picks the direction. [build: test_tolerance_table]
58d. **A press brake punch or die (the tooling itself) takes the machined metal class plus one line, `GROUND SURFACES ±0.0008`** (`±0.02` mm). A note names the ground surfaces. Its hardness and largest load are the engineer's words, never made up; what the notes leave out is a printed warning. A part bent on a press brake is not this (77). [build: test_brake_die] [person]
58e. **Assemblies and sub-assemblies get no tolerances: the block says `REFER TO COMPONENT DRAWINGS`,** because the parts' own stack up. An assembled circuit board too. Cables, harnesses and diagrams keep their own blocks. [build: test_assembly_tolerance]
59. **Title block SOURCE shows only the model file name:** see 43. [build: test_title_block]

### Revisions
60. **A revision triangle sits near the changed view or beside the changed table, never floating far off and never on the view:** see 33. [build: test_revmarks]
61. **A redline is a markup for approving a PROPOSED change before it is made:** light marks on only what would change. After the change the owner gets only the new PDF. [build: test_part_sheets] [release: test_release_structure] [person]

## Sheet metal and weldments
Everything on these sheets comes from the model or the engineer. What nobody gave is left out, or said to be missing where the shop needs to know.

### Sheet metal parts
74. **Gauge and material come from the model.** The thickness on the sheet is always the model's own; a gauge is named beside it only when it is one. Ask only when the material is missing. [build: test_sheetmetal]
75. **When the agent makes the model it picks standard stock,** hot rolled mild steel by default. A model somebody else made is drawn as it is, in any thickness. [build: test_sheetmetal]
76. **Title block MATERIAL prints the model's own words, the gauge and the stock thickness.** No grade, finish or temper is added. A standard only when the words or the engineer name the grade. [build: test_sheetmetal]
77. **Tolerance block by part type and process:** see 58. Bends longer than 24 in: `ANGLES ±2°`. [build: test_process_blocks]
78. **The inside bend radius comes from the model, noted once;** bend angles too. One nobody read prints `NOT READ`, never a guess. [build: test_sheetmetal] [gate: radius_not_read]
79. **Formed sizes go to the outside (mold line) surfaces.** Notes never say how the shop works. [build: test_sheetmetal]
80. **Sheet 1 shows the formed part** with every bent size and no hole sizes; the FLAT PATTERN sheet follows the part sheets. [build: test_angled_flanges] [gate: sizes_missing]
81. **Flat pattern dimensions are ordinates from its bottom-left 0,0,** holes and bend lines included. No words stand under its title (no blank size, no side) and none at or about a 0,0 corner that is off the metal. Hole sizes and places are on this sheet only, except a hole made after bending (`after_bend`); a counterbore or countersink cut from the blank's other face ends in `, FAR SIDE`. [build: test_flat_hole_callouts] [gate: holes_see_sheet]
81a. **Slots and cut-outs in bent sheet metal are sized and placed on the flat pattern sheet too:** a slot as on any part (53), `2× R3` and a place for each radius center, never on the formed views; a rectangle by an ordinate to each of its four sides and one corner radius, never a note. [build: test_flat_cutouts] [gate: cutouts_not_sized]
81b. **A blind hole or pocket in bent sheet metal is on the blank, in the face it is cut from.** One in the face the flat pattern shows is sized and placed there with its depth, `⌀8 ↧1`, never on the formed views. One in the other face is sized in a view of that face, `FLAT PATTERN, OTHER FACE`: beside the flat pattern when both fit, else on a sheet of its own, or where the engineer puts it. [build: test_flat_pockets] [gate: pockets_not_sized]
82. **Bend lines are thin dashed lines** (the owner's rule; ISO 128-24 has thin solid), on inch and metric sheets; they run past the blank, tagged B1, B2 at the end away from their place value. [build: test_sheetmetal, test_ordinate_lines]
83. **Bend table on the flat pattern sheet:** bend, direction, angle, inside radius, bend allowance, bend deduction. Never K (83b). [build: test_sheetmetal]
83a. **Which K:** the K given for the part, then the model's own K, then the user's K factor table (`k-factors.csv` in their project or models folder), then the usual K of the metal. A supplied flat pattern shows the K it was unfolded with. [build: test_k_table]
83b. **K is an engineering value and is nowhere on the drawing.** The model's own K is used by default: read it in the CAD program first (`model_k`), `None` when it has none. The check report keeps K and where it came from. [gate: k_not_looked_for] [build: test_k_table]
84. **Reliefs, tabs and notches are sized once,** by the flat pattern's ordinates. [look]
85. **Grain arrow only when the engineer sets a grain direction.** [build: test_sheetmetal]
86. **The model drives the drawing; no drawing judges the model.** No hole, flange, relief, radius, thickness, thread depth or stock limit is checked, no question is asked about one, and no warning, flag, stamp or note about one is written, on the sheet or beside it. The cnc-part-check skill checks models. [build: test_sheetmetal, test_hole_callouts]
86a. **The flat pattern is the model's own.** Every bent part's drawing shows the one the designer's model holds, exported with its bend lines and K beside the formed STEP. Without one the drawing is made all the same, from a flat unfolded here, or the formed part alone when that can't be done, and the designer is asked for the model's. [build: test_model_flat, test_unfold] [gate: flat_not_the_models, unfold]
86b. **A part drawing never says what goes in a hole.** A hole is sized as modeled; hardware goes on the assembly. BOLT CIRCLE is a shape and passes. [gate: naming_warnings]

### Weldments
87. **Weld symbols per ISO 2553:2019, system B,** one system per drawing, named in note 1. [build: test_sheetmetal]
88. **Fillet sizes always carry their letter:** `z` (leg) on inch drawings, `a` (throat) allowed on metric. [build: test_sheetmetal]
89. **The tail carries the weld process only when the engineer gives it.** [build: test_sheetmetal]
90. **All-around circle, field-weld flag, intermittent welds** as ISO: `n x l (e)`, e = the gap, not the pitch. [build: test_weldment_sheet]
90a. **Groove angle and root gap print on the weld symbol only,** never in a table: the gap inside the symbol, once; the angle beyond its open end, on each welded side; neither touches a line or other text. [build: test_weld_groove]
91. **Weld quality prints only when the engineer gives it.** [build: test_sheetmetal]
92. **Weldment tolerance block:** see 58; the process note says welded sheet metal or large weldment, else the drawing stops and asks. [build: test_tolerance_table]
93. **Cut list on the weldment sheet;** the title block MATERIAL says `SEE CUT LIST`. **It reads from the bottom up** like the BOM (102a): headings at the bottom, item 1 just above them, the `CUT LIST` title still on top; spec `cut_list_reads: 'down'` turns it around on that one drawing. [gate: cut_list_order_problems] [build: test_sheetmetal, test_weldment_sheet]
93a. **The cut list and the weld table stand where a parts list stands:** on the title block, the weld table above it, or left of it when the column is full. [build: test_weldment_sheet]
94. **A weld symbol key** on the weldment sheet; it names no process. [build: test_weldment_sheet]
95. **Weld symbols go only on the weldment drawing:** see CAD-RULES 31. [look]
96. **Parts bolted on after welding** are on the parent assembly drawing: see CAD-RULES 31. [look]
97. **Every weldment item is ballooned on the trimetric.** [gate: not_ballooned_items]

### Notes the user types
100. **Generated notes are a starting point the user can type over.** Draft and override notes stay last. [build: test_sheetmetal]

### Note flags and the BOM
101. **Numbered note flags are flag pentagons,** each pointing at the feature a note on the same sheet is about. Balloons are circles, revision marks triangles. [gate: note_flag_problems]
102. **BOM columns:** `ITEM | QTY | PART NUMBER | DESCRIPTION | MFR P/N | MATERIAL / FINISH`; MFR P/N only for bought items. Every part has a row, a part number and a real description. One part number is one row. [build: test_owner_template, test_bom_and_rev_letters]
102a. **The BOM and the rev log sit at opposite ends of the sheet** so both can grow. **The list reads from the bottom up on every sheet,** lowest item number at the bottom, the column headings under it. An automatic list always goes to the same place: against the right border, a little space above the title block; a place a person types (`bom_place`) wins. [gate: bom_order_problems] [build: test_bom_overflow]
102b. **A sub-assembly is one BOM row;** its parts are listed on its own drawing. A flat STEP can't show it: look. [gate: bom_row_problems, bom_tree]

### Weld table
103. **A weldment can carry a weld table** (`weld_table: True`): W1, W2 boxed in the symbol's tail; identical welds share one row; no groove angle or root gap column (90a). [build: test_sheetmetal, test_weld_groove]

### Fastener part numbers
104. **Every fastener row in a BOM carries its SR Fasteners smart part number** (CAD-RULES 22), never a standard code or a store number. A fastener SR Fasteners does not offer is a maker part. [build: test_fastener_pns]
