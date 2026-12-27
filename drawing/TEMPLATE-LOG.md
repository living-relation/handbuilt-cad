# Drawing template log

Newest first. One line for every change to HB's drawing template (`DRAWING-RULES.md` in this folder): the template id
after the change, the date (ET), what changed in plain words with the rule numbers, and the PR. A line that ends in
`(no copy change)` changes nothing a copy has to follow (wording, a note about process).

Repos that keep their own copy of the template (SR Drawing in `sr-tools`, listed in `template-copies.json`) keep a
stamp file named `hb-drawing-template.json` next to their copy:

```json
{"template_id": "<id from this log>", "matched": "YYYY-MM-DD", "copy": "<folder of the copy>", "kept_differences": []}
```

At each session start, and when HB changes during a session, the handbuilt-cad plugin compares the stamp with the
newest id here. When HB is newer it tells that session what changed since the stamp, and the session brings its copy up
to date through that repo's own PR and checks, without asking
(DECISIONS 2026-12-27, a template copy updates without a question). A part changed in that repo stays as it is and is named.
A stamp id the plugin's own log does not have, matched on or after the log's newest day, may simply be newer than the plugin:
the session is then sent to this log on GitHub to check, never told to go back.
`kept_differences` lists deliberate differences that repo's own decisions record.

Add a line after changing `DRAWING-RULES.md`: `python scripts/markers.py drawing-log "<what changed> (DRAWING-RULES <n>)"`.
`tests/test_drawing_template_log.py` fails when the rules changed without a new line. The first line below is PR 146,
when HB became the one template (2026-12-21); older changes are in `DECISIONS.md`.

- 120703c57dbc 2026-12-27: A circuit board in an assembly drawing is a plain rectangular board with its screw holes, connectors, parts that touch another part and tallest parts, never every component; row keys pcb and pcb_show (DRAWING-RULES 16f)
- ff3476d84db1 2026-12-27: Which K a bent part is laid flat with: the part's, the model's, the user's own k-factors.csv table, then the usual K; no sheet changes without a table (DRAWING-RULES 83a)
- dcfed5111fae 2026-12-27: A location line stops at the first feature it places; its value carries the count of the features that share the place, count first (DRAWING-RULES 62b)
- 3a62217d3641 2026-12-27: A drawing for every made part is required only for a design that goes into a PDM system; a personal project gets the drawings the owner asks for (DRAWING-RULES 40) (PR 292) (no copy change)
- f8ade9972521 2026-12-26: The MATERIAL box prints the model's own material; words typed over it on one drawing print as typed and the check report notes them; never guessed (DRAWING-RULES 42) (PR 283)
- 61b1a0baa0c4 2026-12-26: A weldment's cut list reads from the bottom up like the BOM: headings at the bottom of the same box, item 1 just above them, the CUT LIST title still on top; spec cut_list_reads 'down' turns one drawing's list around; a list that reads the wrong way is an open item (DRAWING-RULES 93)
- d3a3a6fcc2f9 2026-12-26: The parts list stands a little space (3 mm) above the title block on sheet 1 again, and the same above the title strip on BOM sheets; an automatic list always goes to that place; a typed place (bom_place) wins (DRAWING-RULES 102a)
- af47d9949fcb 2026-12-26: a thread in a bought part's model (teeth of spline faces, no cylinder under them) is swapped for the symbol the same way, and the maker's file stays as it is; background text only (DRAWING-RULES 16b) (PR 282) (no copy change)
- 8389bfa73945 2026-12-26: A scan or a mesh is never the part on a drawing: no drawing is made, and the message says to rebuild it as a real model first (DRAWING-RULES 16d) (PR 275)
- 762da2d1ead4 2026-12-26: On sheet 1 the parts list stands on the title block's top line against the right border, no gap (it stood 3 mm above); the views and the number of rows on sheet 1 stay the same (DRAWING-RULES 102a)
- 472c87189781 2026-12-26: Screws of one BOM row may go in at different install steps: the step check counts copies, so only the same copy twice, a whole row twice or more copies than the row holds is listed; earlier copies left out of a later step are refused (DRAWING-RULES 31a) (PR 280)
- 661ba19031dc 2026-12-26: a crowded assembly view clears its own crossed leaders: longer leaders on a square farther out round the view first, then the item's balloon goes to a front, top or right view with more room; every item keeps one balloon; a view with no crossing is drawn as before (DRAWING-RULES 27a) (PR 271)
- f180972dd846 2026-12-26: THRU only when the hole goes all the way through: any metal left prints the depth, and a floor under 0.01 mm is listed for the engineer; walls in line with a hole are named (THRU ALL, THRU NEAR SIDE ONLY); a hole, counterbore or countersink is called out only in a view that shows it, and that view is added when missing; FAR SIDE and BOTH SIDES only on a through hole stepped on both faces; two facing blind holes each get their own callout, and a count (2X) covers only the holes its view shows; every countersink prints its own diameter and angle (DRAWING-RULES 21a, 21b, 21d) (PR 270)
- a837d91fcbdd 2026-12-26: Engraved text: a dimensioned line under it, and font, font size, depth and color in its callout (DRAWING-RULES 50d) (PR 267)
- 21ad221584f5 2026-12-26: An assembly of any size gets a drawing: the standard scales go on past 1:200 in the ISO 5455 steps; a person can type a scale for a sheet or one view, printed exactly as typed and never swapped (DRAWING-RULES 44a, 44b) (PR 265)
- e0a5d78fa4e1 2026-12-26: A slot is sized by its width and the distance between its two radius centers on the flat pattern, SLOT 6 X 14 CENTER TO CENTER THRU, with a cross on each radius center and the middle; an overall length typed on a slot is listed; a slot's end radius prints with its value where its width is not given (DRAWING-RULES 53, 65, 81a)
- b27e9bb68da8 2026-12-26: A part made by more than one process has one set of tolerances, each row the looser of its processes: the MACHINED (MACH) column and the MACH mark after a size are gone (replaces the 2026-12-24 line); a tighter size carries the engineer's own tolerance (DRAWING-RULES 58b)
- 99baebb22610 2026-12-26: a leader over a balloon, a text or another leader is a warning, never an open item, on every kind of drawing; no drawing looks different (DRAWING-RULES 27, 27a) (PR 266)
- 23298ce4107c 2026-12-26: Rule 108a (every leader bends) and rules 24, 27, 28, 68, 71 and 101 are in the short list form; their full text is in DRAWING-DETAILS.md (no copy change) (PR 262)
- fa535a19d623 2026-12-26: Rule 102a (the parts list reads from the bottom up) is in the short list form; its full text is in DRAWING-DETAILS.md (no copy change) (PR 262)
- 2603ac685bd7 2026-12-26: The rule list is one or two lines a rule, each with what holds it; the full text moved word for word to DRAWING-DETAILS.md, numbers unchanged; 17a, 31b and 40a were only in the cad-drawing skill (DRAWING-RULES 17a, 31b, 40a)
- 8fea116d57b7 2026-12-26: every leader leaves its feature at an angle and ends in a level line to its text, balloon or flag; a straight one is NOT READY (DRAWING-RULES 108a) (PR 264)
- 909966ad5a40 2026-12-26: The parts list reads from the bottom up on every sheet: headings at the bottom, lowest item just above them, the continued note above the top row; on sheet 2 and later it stands on the title strip against the right border, no gap (left border when the size views share the sheet); a list that reads down or is not snapped is stopped (DRAWING-RULES 102a) (PR 263)
- 9f6186cb347b 2026-12-26: Every made part gets its own drawing; open round cuts and slot ends are placed by their centres; views from below, behind and the left keep the 0 lines; engraved text is one note; no balloon line over another balloon (DRAWING-RULES 27, 40, 50b, 50d, 65) (PR 261)
- 0725042ee412 2026-12-26: Projected views and sections take the front view's mode and scale; threads draw as the thread symbol; mesh bodies and very small parts draw as an outline; standard scales down to 1:200 (DRAWING-RULES 14, 16b, 16c, 44a) (PR 260)
- d50a86947d4c 2026-12-26: Parts move in straight steps along their own axes, never turned or on a diagonal, screws head side first, dotted lines on top of each other are one; every assembly drawing has an exploded view; a sub-assembly is one BOM row (DRAWING-RULES 25a, 25b, 25c, 102b) (PR 257)
- cc0d1dc847cc 2026-12-26: What takes a full rev letter is checked against the last issue; every BOM row has a part number and description, one row per number; the finish is a note (DRAWING-RULES 4, 5, 33, 41, 43, 102) (PR 259)
- acf4228cba19 2026-12-26: A drawing with an open check item prints NOT READY and is held until the item is fixed or a person accepts it; hole words list extended (DRAWING-RULES 111, 86b)
- 68355d80b452 2026-12-26: An exploded view or install step moves the rows of its own BOM, never pieces of a row: a sub-assembly listed as one row moves as one piece, and its own drawing explodes it; a click on a part of a sub-assembly picks its whole row (DRAWING-RULES 25a, 31a) (PR 255)
- e921ecd1da68 2026-12-26: The parts list reads down on every sheet: header on top, item 1 under it, on sheet 1 too; the continued note prints under the last row (DRAWING-RULES 102a) (PR 254)
- fdb725f308ed 2026-12-25: A table is solid for the layout check: a view, line or text drawn over a BOM, hole, cut, bend or weld table is an overlap (DRAWING-RULES 13a) (PR 253)
- 2ad4a1c7a2c1 2026-12-25: Machined metal and the general block start with CAD program numbers: .XXX ±.005 (was ±.008), mm X.XX ±0.13 (was ±0.20); .X ±.1, .XX ±.01, angles ±1° and every other process stay; a size finer than the last row prints with no tolerance from the block, for the engineer to add (DRAWING-RULES 43, 50a, 58, 58b, 77)
- 5522e79fccdb 2026-12-25: The SCALE box prints the scale its sheet is drawn at, never AS SHOWN or other words; a view at another scale prints its scale; step sheets use one standard scale (DRAWING-RULES 44a, 13c, 43, 98) (PR 250)
- 5e15b5ad1dd0 2026-12-25: A dimension prints the decimals the model shows or the engineer typed, never filled up: a plain 10 prints 10; a bare STEP's sizes and sizes with no tolerance row are listed (DRAWING-RULES 50a, 50c)
- 75761c6f6eae 2026-12-25: Install steps add up: a part that vanishes between steps is refused; assembly reports carry the four drafting entries (DRAWING-RULES 31a, 109) (PR 248)
- 6aad7df4e44c 2026-12-25: Where one face can't be read, only the lines over it stay unchecked for lying behind a nearer face, and the checks report lists them (DRAWING-RULES 16) (PR 247)
- 5cf09db34bc2 2026-12-24: The engineer may add zeros to any one dimension, and only zeros; a size that is not the model's stops the drawing; flat pattern places across a bend print the normal decimals (DRAWING-RULES 50a, 50c) (PR 246)
- e1df248dab78 2026-12-24: A dated rev log row on a drawing nobody approved is listed as a warning, never a stop (DRAWING-RULES 57) (PR 245)
- de57dc1c2150 2026-12-24: Every location line runs to its feature; a cutout is its four sides and one radius; words move before a line is broken; a notch is sized once; each sheet's SCALE box is for its own views (DRAWING-RULES 62a, 81, 81a, 84, 98) (PR 244)
- 3c03243dd410 2026-12-24: No warning when only two extension lines cross (DRAWING-RULES 62) (PR 243)
- 6b5f17554d2a 2026-12-24: Flanges and webs that are not at 90° are fully sized on the formed sheet, with no size twice (DRAWING-RULES 80) (PR 242)
- cb5494ebbcdf 2026-12-24: Sheet metal and weldments print only what the model or engineer says: MATERIAL in the model's own words, a standard only for a named grade, no stock tolerance for plain steel; bend radius from the model or NOT READ; an assumed K says so; weld process and quality only when given; grain arrow only when set; notes on bend deduction, cut sheet, rolling direction, piece drawings and bolted-on parts gone (DRAWING-RULES 74, 75, 76, 78, 79, 83, 85, 89, 91, 94, 96, 103) (PR 240)
- 665476c4dd7a 2026-12-24: Title block: DATE is the approval date, filled together with APPROVED BY from the engineer's approval; both blank until approved; no drawn date; the rev log row of the revision carries the same date (DRAWING-RULES 43, 57) (PR 239)
- 83d175b193d2 2026-12-24: Slots and cut-outs in bent sheet metal are sized and placed on the flat pattern sheet (DRAWING-RULES 81a) (PR 238)
- 1551a9297ff2 2026-12-24: A part made by more than one process: machining tighter than the first steps gets a MACHINED (MACH) column in the tolerance block, only for dimensions marked MACH; shared rows on request; two drawings only for a third set (DRAWING-RULES 58b) (PR 237)
- 55c2c91c0e5e 2026-12-24: The header says a copy is updated once the user says yes to one question (no copy change) (PR 231)
- 92ec6a7e1a41 2026-12-24: Sizes print the model's own number, a tolerance beside one is only the engineer's, a hole is just a hole: no PEM callouts, no guessed threads (DRAWING-RULES 21a, 43, 50a, 58, 81, 86b, 88, 99) (PR 236)
- e80420183fc2 2026-12-24: Holes in angled faces get an auxiliary view; sizes never on a trimetric or an oval; one leader per hole, only on a hole the view shows (left, bottom or back view, BOTH SIDES); holes in bent sheet metal sized on the flat pattern only, every bent size on the formed views; the count first on radii; a bore with a core in it reads as open; look up drawing practice online first (DRAWING-RULES 21a, 21b, 21c, 21d, 45, 49, 54, 80, 81, 86b, 109, 110) (PR 234)
- 6edc688066f7 2026-12-24: DRAWN BY and APPROVED BY hold initials only; the one date is the DATE box right of APPROVED BY (DRAWING-RULES 43, 57) (PR 235)
- 9ab77a31891e 2026-12-24: Metal under 0.001 mm across a hole is a slip in the model: the hole still says THRU (DRAWING-RULES 21a) (PR 228)
- 7cfe00f7a162 2026-12-24: THRU only when the hole goes through: two blind holes facing each other on one line are two holes, and a floor of any thickness makes a hole blind (DRAWING-RULES 21a) (PR 227)
- 95987cfcd7f7 2026-12-24: The viewing arrow of a slanted hole's view goes near whichever hole has room, one that is seen on the near side; a tip more than 3 mm from its hole gets a thin centre line to it (DRAWING-RULES 21c) (PR 226)
- 6658d8efc50c 2026-12-24: The flat pattern prints each hole's own tolerance, thread, counterbore and countersink, the same as the formed part's sheets; same-size holes with different callouts are counted apart (DRAWING-RULES 81) (PR 224)
- 7613b1f04301 2026-12-24: Holes at a slant get a view straight into them, never a silent miss (DRAWING-RULES 21c) (PR 223)
- a090e62fb127 2026-12-24: Every printed size is rounded once, from the model's own value, and a half goes up: 143.047 prints 143.0 (was 143.1), 6.775 prints 6.78, .125 prints .13, 12.25 prints 12.3; ordinates, hole and radius callouts, hole tables, blank size, bend table and notes, inches and mm (DRAWING-RULES 50a) (PR 220)
- b17b7d072009 2026-12-24: The header says when a copy updates: by itself only where automatic CAD updates are on (no copy change)
- e43f2790d8b6 2026-12-24: Sheet metal drawings print 2 places in inches and 1 in mm on the formed views and the flat pattern, one more only on tight-fit holes (size and location); the bend table's radius, allowance and deduction and the bend radius note keep 3 and 2; clinch hardware holes keep the maker's size; two flat pattern locations that print alike are one line (DRAWING-RULES 50a, 81) (PR 218)
- 9fea71cd5519 2026-12-24: Counterbores and countersinks print from the face the callout's view looks at, the other face's end in FAR SIDE, for countersinks too, a line for each face; countersinks are 60 to 120 degrees; whatever is found in a hole and not printed (taper, edge break, undercut) is a warning (DRAWING-RULES 21b, 109) (PR 217)
- 3b0a8a47d6aa 2026-12-24: Inch weldment drawings print 2 places on every size and cut length (.XX ±.08); weld leg sizes and root gaps keep 3 (DRAWING-RULES 50a, 88) (PR 216)
- e94285de6306 2026-12-24: Metric drawings that are not sheet metal (parts, assemblies, weldments) print 1 place on every size, 2 only for tight-fit holes, end zeros kept; a tight hole keeps its extra place in named ordinates and hole tables too, inch and mm (DRAWING-RULES 50a) (PR 215)
- 8fd1bf9a4fb3 2026-12-24: When nobody can tell which side a supplied flat pattern shows, the title names no side, a note says it is not confirmed, and bend directions and hardware sides print a dash with a line that says so; a bend supplied with no direction prints a dash, not UP (DRAWING-RULES 80, 83, 86a, 86b) (PR 213)
- 2213469b104b 2026-12-24: Flat pattern sheet: 0,0 with no metal under it says (OFF PART) and a note gives a corner on the metal to zero on; bend line locations carry the bend's name, a slanted one LEFT and RIGHT, and its angle prints under the bend table; metric sheet metal prints 2 places on every size; note 1 names every sheet with formed sizes; the title says SAME SIDE or OPPOSITE SIDE and the top view's sheet (DRAWING-RULES 50a, 80, 81, 83, 86a) (PR 212)
- 623401b2a381 2026-12-24: A sheet metal size matches a model only inside its own printed tolerance, nothing added; metric sizes that fit none are asked about, no metric table (DRAWING-RULES 74, 75) (PR 211)
- feccabf6836b 2026-12-23: Faceted curves are not chamfers; warnings for text over text and lines through text (DRAWING-RULES 13a, 19, 109) (PR 199)
- d3399987f003 2026-12-23: The blank and bend list are unfolded from the formed model when no flat pattern is supplied; a slanted bend line is placed by both ends; clinch hardware (PEM) callouts and table on the flat pattern sheet, checked against the maker's limits (DRAWING-RULES 81, 83, 86a, 86b, 99) (PR 197)
- aeb2727eedfa 2026-12-23: Drafting-practice check on part drawings, inside and outside radii as two callouts, edge wording off assembly and weldment notes, stainless fasteners by default (DRAWING-RULES 19, 47-50, 53-55, 62-64, 72, 104, 107, 109) (PR 198)
- 4400b5550496 2026-12-23: Sheet 1 SIZE box prints just B, as on the strip (DRAWING-RULES 43) (PR 193)
- 8f641a52149f 2026-12-23: Title block and strip text: one size and font on every template; wraps or shrinks only when too long for its box; boxes fixed; strip SCALE 27, UNITS 18, PART / DWG NO. 45 mm (DRAWING-RULES 43, 98) (PR 191)
- f26f2d65da02 2026-12-23: Sheet metal shape limits can be accepted by name on a release drawing: each prints on the flat pattern under ACCEPTED AS DESIGNED with its number, initials and date, any other problem still stops the drawing; relief problems print their measured width and run past the bend zone (DRAWING-RULES 86, 99) (PR 188)
- c6427574d3c5 2026-12-23: A slit too narrow for a bend relief is named as a slit with its width, and a hole near a slit or notch says inside corner, not edge; no limit changed (DRAWING-RULES 86) (PR 186) (no copy change)
- 0a5920504194 2026-12-22: Title block and sheet 2+ strip text stays inside its own box: text widths are read from the font, every value keeps 1 mm clear of each side, the strip's SCALE box is 24 mm wide (was 18, taken from the first box) so AS SHOWN fits, a value whose top line would print over its label moves under it, and the layout check fails on a value or label that leaves its box or a value that prints over its label (DRAWING-RULES 13a, 43, 98) (PR 185)
- 6843275e4e5d 2026-12-22: Parts bent from flat bar, copper C110 included, get the sheet metal drawing: bar thickness x width from the model, no gauge or sheet-size check, `FLAT BAR` material line; copper takes radius and K from the model; cut choices and process `saw` (and cut `machined`) read the machined rows, no tolerance value changed; hole callouts keep off bend lines; overall ordinates read the real edge, not a corner arc (DRAWING-RULES 58, 58a, 75-78, 81, 83, 85) (PR 184)
- 475d3d8edeb6 2026-12-22: Every annotation leader (item balloons, wire labels, notes and callouts, note flags, problem flags, weld symbol arrows) ends in one small closed filled arrowhead, the dimension arrow's size (DRAWING-RULES 108) (PR 182)
- c4785668d075 2026-12-22: Only the edge sentence or step leaves a note; the rest stays, and trimmed notes are listed (DRAWING-RULES 19). A repo marked once as the owner's personal project prints no company logo (DRAWING-RULES 43)
- 2560d88038fb 2026-12-22: Every tolerance block row is now a value from a standard's own table, and locked. ISO 2768-m (assemblies, machining, router, laser, punch, PCB): .1 / .01 / .008, mm 2 / 0.3 / 0.20. ISO 2768-c (waterjet, press brake, MJF / SLS / SLA, machined plastic or wood, thick cuts): .2 / .03 / .020, mm 4 / 0.8 / 0.50. ISO 2768-v (FDM, plasma): .3 / .06 / .039, mm 8 / 1.5 / 1.00. ISO 13920-B (weldments): .2 / .08 / .039, mm 6 / 2.0 / 1.00. The mm rows are the table values; the inch rows are those converted (DRAWING-RULES 43, 50a, 58, 77, 92) (PR 177)
- 56751870423f 2026-12-22: The rules' opening paragraph now says each template change gets a line in this log, and repos that keep a copy keep a stamp and are told when HB is newer (no copy change) (PR 175)
- 681b9431f576 2026-12-22: The tolerance block is the loose, general tolerance: a tighter one is written beside the dimension that needs it, never in the block. The `.X ±.1` row names its real basis (ISO 2768-v, 120-400 mm); no tolerance value changed (DRAWING-RULES 58) (PR 174)
- 6021cab64b35 2026-12-22: Tolerance rows: each value has the same decimals as its row and no two rows share a value; the mm block is the inch block converted row for row; every value rounds to a standard or published shop number (basis column). Changed values: press brake .XX ±.03, FDM .XX ±.03, plasma .XX ±.04, weldment .XX ±.08 and .XXX ±.040 (DRAWING-RULES 58; wording in 43, 77, 92) (PR 173)
- 6992d84cad10 2026-12-22: No captions under standard assembly views, missing-size check (PR 172)
- f953ce841ded 2026-12-22: No edge notes, radius on a drawn corner, ordinates only, 2-place inches, BOM on the title block (PR 170)
- b7babb6e98b2 2026-12-22: Dimension style (value in a broken line, 1 mm extension gaps), balloons off the first 3D view, DATE last in the bottom row, projection box (DRAWING-RULES 26, 43, 46, 62) (PR 168)
- c99b04db2bad 2026-12-22: One simple tolerance block for every process, replacing the ISO 2768 / ISO 13920 tables (DRAWING-RULES 58) (PR 169)
- 2f9954933517 2026-12-22: Rule 13 matches 13a: an overlap fails the build (DRAWING-RULES 13) (PR 167)
- c74b56ea039d 2026-12-22: Company logo locked on the owner's designs; `customer` key for others (DRAWING-RULES 43) (PR 165)
- 3b848464171f 2026-12-22: A tolerance block for every process (DRAWING-RULES 58) (PR 162)
- 3d48388d12a7 2026-12-22: Dimensions only where the feature is clearly seen (DRAWING-RULES 49, 51) (PR 164)
- 5a000385bc0d 2026-12-22: No false countersink from a boss chamfer; cut-only block only for plain cut notes (PR 159)
- 0d43919170f0 2026-12-22: Long title-block material names wrap to two lines (PR 157)
- c03a84045e81 2026-12-22: Ask how a part is made before its first drawing (DRAWING-RULES 58, 58a) (PR 160)
- 8ce1c49c8fb6 2026-12-22: Part drawing features named by their shape (DRAWING-RULES 105-107) (PR 156)
- b11811a56ca3 2026-12-22: BOM fastener rows must carry SR Fasteners smart part numbers (DRAWING-RULES 104) (PR 155)
- 68401c57a64e 2026-12-22: Proposal redlines only, face compare before a new letter, hole table SIZE column, layout check on every sheet, approved drawings keep their template (DRAWING-RULES 6, 7a, 13a, 52, 61, 68, 69) (PR 153)
- 347c35da89b6 2026-12-22: Rev triangles out of tables, covered hidden-line-removal lines dropped, blank company box (PR 152)
- 70331a34c370 2026-12-21: Weldments: weld table with W1, W2 tags, groove angle and root gap (PR 151)
- 5d7443d8789d 2026-12-21: Assembly drawings: size views can go on the first BOM sheet (PR 150)
- c392347595c9 2026-12-21: Tolerance blocks: one table per part type (DRAWING-RULES 43, 58, 77, 92) (PR 149)
- 5b382ecf3b22 2026-12-21: Inch printed parts get ISO 2768-c in inches (DRAWING-RULES 43, 58) (PR 148)
- bf872972204f 2026-12-21: Small center marks inside the circle; no per-view tangent switch; weldments take first angle; inch weldment block prints all 5 rows (DRAWING-RULES 15, 16a, 46, 92) (PR 147)
- e25d57a6c037 2026-12-21: HB becomes the one drawing template: units from the model, company row, DESCRIPTION, view modes, BOM MFR P/N, note flags, first angle (PR 146)
