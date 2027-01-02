# Changelog

## 2027-01-02: A hole drilled at an angle gets its angle, its place and its depth

- A hole that enters its face at an angle used to print only its diameter. Now the view along its centre line gives `⌀8 ↧30 AT CENTERLINE`, the view that shows it from the side gives the angle between its centre line and the face (60°), and the view square to the face gives the point where the centre line meets it. A counterbore gets its depth the same way.
- A round hole in an auxiliary view prints as a true circle. Before, it had 14 flat sides. The letters at the viewing line keep clear of the sizes near them.
- An auxiliary view that needs its own sheet is drawn as large as fits, up to 1:1. Before, it kept the scale of sheet 1.
- Rules and messages no longer say "a hole in an angled face". They say "a hole that no main view looks straight at".

## 2027-01-02: An auxiliary view is marked with a viewing line and two arrows, and both ends name the other's sheet

- The view an auxiliary view is seen from now has a thin dash-dot line along the face, with an arrow and the letter at each end, as SOLIDWORKS draws it. Before, it had one arrow. The view itself is named `VIEW A-A`.
- When the two are on different sheets, the arrows say `SEE SHEET 2, ZONE C4` and the view says `SEE SHEET 1, ZONE B3`. On the same sheet nothing is added.
- A view with no room on sheet 1 goes alone on the next sheet, with its viewing line on sheet 1. Before, that sheet drew the front, top or right view again.
- An engineer can ask for the same: `extra_sheets=[dict(aux_views=True, hide_views=['front', 'top', 'right'])]` with `aux_views: False` on sheet 1.

## 2027-01-02: Drawings and tolerance blocks follow ISO standards, with four changes of our own

- The tolerance block prints the ISO 2768 table for the part's process (ISO 13920 for welded parts) and says TOLERANCING ISO 8015. The size of a dimension picks its tolerance; its number of decimals no longer does. The ASME line is gone. ISO has millimeter limits only: an inch block says CONVERTED FROM ISO 2768-m, and no converted number is looser than the ISO one (0.2 mm prints 0.007).
- Dimension values stay in the middle of their line. Inch sizes under 1 get a zero in front (0.375). A count prints with × (4× ⌀5).
- A section, detail or view is named above it: `A-A`, `B (2:1)`. Dates print as 2027-01-02.
- The border counts from the top left corner and has centering marks, and the title block has a DOCUMENT TYPE box.
- The program picks only ISO scales (1:1, 1:2, 1:5, 1:10 ...), so some parts take a second sheet. A person can still type any scale.
- Radii and chamfers only the view from below shows now get that view on a second sheet when sheet 1 has no room; before, they were listed as missing.
- Location values that would stand too close are spread apart, each on a jogged line, on every view; before, only on a flat pattern.
- The hatching is left out behind the letter of a detail circle, so the letter reads.
- The check names a detail circle that holds nothing small to enlarge. A snap ring groove in a bore is no longer called out as a counterbore: its diameter stands in the section, and its width where you put it, in the detail or the section.
- Kept, against ISO: the decimal point, the value in the middle of its dimension line, dashed bend lines, dashed lines where a round starts. Also kept: 11 x 17 sheets, third angle, and assemblies that refer to their component drawings.

## 2027-01-02: Pick how the balloons stand on a drawing

- You can ask for a balloon layout: frame, circle, above, below, left, right, above and below, or left and right. Each comes tight, normal or loose. One choice can cover the whole drawing, or each view can have its own.
- Say nothing and drawings look as they did (best fit).
- When the paper has no room for your choice, the balloons move closer together first. If that isn't enough, best fit is used and you are told.

## 2027-01-02: Hole table tags that already stand beside their hole stay put

- A tag right beside its own hole was moved when another slot happened to be a little nearer off its corner. It now stays where it was put.
- A tag that does have to move keeps clear of leaders, arrowheads and the full width of every line. When a line still runs through a moved tag, the drawing is held.

## 2027-01-02: Every groove gets a section view, and one note can cover all engraved text

- Every groove of a machined part is shown in a section across it: flat, round, V or dovetail, straight or all the way round, even when another view shows its end. The section also places its sides and its bottom when nothing else on the drawing does. One section serves all the grooves it cuts.
- `engraved_note: True` prints one note, `ALL ENGRAVED TEXT: FONT ARIAL, SIZE 16, 0.5 DEEP.`, and each text it covers is called out by its letters only. A text that differs keeps its full callout. Without it nothing changes.
- The label of a section view no longer touches long values under a small view.

## 2027-01-02: Drawings of bent parts show the flat pattern from your model

- The flat pattern on the sheet is the one in the CAD model, with the model's own bend lines and K factor. Before, the program worked one out from the bent shape.
- A bent part the program could not unfold by itself had no flat pattern sheet. It gets one now, from the model.
- When a model comes without its flat pattern, the drawing is still made, and you are asked for the flat pattern before it counts as ready.
- A flat pattern from an older version of the part is noticed and not drawn.

## 2027-01-02: Every hole table tag stands at its own hole

- A tag that was put nearer to another hole or slot than to its own now goes into its own hole or right beside it. Where the letters don't fit, the tags of that table get a little smaller, or the tag gets a leader to its hole. Tags that already read right stay where they were.
- The drawing check reads the finished sheet and holds the drawing when a tag still reads as another hole's. Before, it passed seven such tags on a fuse box drawing.

## 2027-01-02: Assemblies get no tolerances, and drawings get fewer notes and checks

- The tolerance block of every assembly and sub-assembly, and of an assembled circuit board, says REFER TO COMPONENT DRAWINGS. Cables and harnesses keep their own block. Nobody is asked any more how an assembly's parts are made.
- Notes such as BOLT IN HEAD FIRST or INSTALL A BEFORE B are left off, unless a person asks: `asked_for: {'assembly_notes': '<initials>'}`. Torque, threadlocker and finish notes stay.
- The drawing checks no longer look at what the model owns: which way a screw goes in, a fastener that is not stainless, a modeled thread that can't be drawn plainly. The parts list keys `head_first` and `finish_asked` do nothing now.

## 2027-01-02: Two-letter revisions fit inside their triangle

- The letters of a revision such as AM shrink until they stay inside the triangle, which keeps its size. Before, they crossed its sides and the drawing was held. One letter looks as it did.

## 2027-01-02: An auxiliary view shows the whole part, and its label stays clear of other views

- A view square to an angled face (`VIEW A`) drew only that face. It now shows every visible edge of the whole part, like any projected view.
- Callouts and location values stand off the whole part, on the side where their lines cross the least of it.
- The `VIEW A` label keeps 12 mm away from every other view, so it can't be read as that view's label.
- The bigger view sometimes needs a smaller scale, printed under it, or a sheet of its own. Round parts with many angled holes take some seconds longer.

## 2027-01-02: A sub-assembly no longer counts as machined, and a groove's typed width counts as its size

- A parts list row that only says ASSEMBLY counted as machined, so the assembly could ask for more than that sub-assembly holds. It now counts like any part nobody gave a process: bent sheet metal, and an open item before release. Give the row the tolerance block on its own drawing.
- The line OR ±0.3% OF SIZE IF LARGER no longer comes from a printed part whose own tolerance block doesn't have it.
- A bought part's row can say process PURCHASED; it then sets no tolerance.
- A groove called out as `3.4 WIDE, 4.45 DEEP` is no longer listed as having no size, once a dimension places it.

## 2027-01-02: A round-bottom groove cut in a face is sized by itself

- Both ends and the center are placed in the view that faces the groove. The radius goes in a section across it on an added sheet, enlarged when it is under 2 mm on paper.
- Before, nothing about such a groove printed and the drawing was held.
- A radius the engineer types, or turning the radii or hole callouts off, leaves the section out.

## 2027-01-01: Sizes in a hole table count, and open grooves are no longer called holes

- The missing size check now counts what a hole table gives: the flats of a hex, the width of a cutout and a depth.
- A note that the 3D model gives the rest clears the missing sizes and radii. Before, each one still held the drawing.
- Two round-bottom grooves in line, or one cut in two by a slot, printed as a through hole on an added sheet. They no longer do.
- A radius typed on the drawing counts as given. When hole callouts are turned off, the report says which radii went with them; nothing is held for it.

## 2027-01-02: Engraved text in an angled face is called out, with its right depth

- Engraved or raised text on an angled flange or a ramp gets a view square to that face, with the callout, the line under the letters and its place. Holes in the same face share the view. Before: no callout on the formed part, and a wrong depth on the flat pattern (32.3 for letters 0.5 deep).
- The owner, 2027-01-01: "Anything with engraved text gets it."

## 2027-01-02: The drawing shows the model as it is and judges nothing about it

- No drawing is stopped, stamped, questioned or flagged for the shape of its model any more: hole, flange, relief, radius, thickness, stock size, thread depth and thin floor limits are gone, and so are DRAFT, OVERRIDE, the numbered problem flags and the ACCEPTED AS DESIGNED list.
- MATERIAL always prints the model's own thickness. A gauge is named only when it is one; the word NONSTANDARD is gone.
- A flat pattern is drawn only when it is the model's own. A supplied one that differs is replaced by the model's. When the model can't be unfolded, the formed part is drawn alone with its holes sized on it; before, no drawing was made.
- K is nowhere on a drawing. The model's own K is used when the job gives it; the check report keeps it.
- Build step sheets, a drawing of a bought part and a finish note appear only when a person asks for them. The finish is picked from a list or typed.
- A part that only comes as a mesh is always drawn in its assembly and never holds it. A solid with many small slopes draws every line.
- Engraved text is called out on the flat pattern too. Color is optional, and a font nobody gave no longer holds the drawing.
- A weldment's cut list and weld table stand in the parts list's place.
- A hole's leader keeps 1.5 mm clear of other holes, a balloon's leader keeps off other parts where it can, balloons spread as far as the sheet allows, and a view's own scale stands right under it.
- The owner, 2027-01-01: "Models drive the drawing, not the other way around. The drawing only must accurately show the model."

## 2027-01-01: Bend lines are dashed; a flat pattern's position values stand on the same two sides

- Every bend line on a flat pattern is a thin dashed line, on inch and metric sheets. Before: a long-short-short line on inch sheets and a plain thin line on metric. Note 2 on the sheet says so.
- Every position value reads below or left of the blank, beside the 0,0 corner: a bend line's value too (it stood above or right), and a hole near the far edge (its value stood on that side for a shorter line). Only a value whose line would run through another hole or cut-out goes to the other side.
- A bend's tag (B1) moved to the other end of its line, top or right, so it does not stand among the values.
- Position values that would stand too close are jogged further apart than before, the group centred on where its values belong, and each jogged line ends straight at its value.
- On the view of a blank's other face every value reads below or right, beside its 0,0 corner, and the view keeps clear of the flat pattern.
- A flat pattern has no line of words under its title any more (blank size, same or opposite side), and nothing is written at a 0,0 corner that lies off the metal. The owner, 2027-01-01: "Remove the text notes".
- The owner's words, 2027-01-01: "Bend lines must be dashed"; "All position dims should be on the same side of the view where possible." On the result: "Either is fine. Be flexible when things on all sides get dimensioned"; "Use additional jog in the jogged dim lines".

## 2027-01-01: An assembly is never tighter than a part in it, and bent bar is bent sheet metal

- An assembly's tolerance block takes the loosest number of its parts in every row. Only machined parts: ±0.5 / ±0.25 / ±0.13 mm as before; with a bent part ±1 / ±0.5 / ±0.25; with welded sheet metal ±2 / ±1.5 / ±0.76.
- Each parts list row says how its part is made, or carries the engineer's own block when the part has one. A part nobody gave a process counts as bent sheet metal and stays an open item before release.
- The separate sawn numbers are gone: a bar sawn and then bent prints the bent sheet metal numbers, ±1 / ±0.5 / ±0.25 mm (inch .1 / .02 / .010; was ±1 / ±0.8 / ±0.38). Sawn only: the same.

## 2027-01-01: MJF prints have one number in every direction; SLS, SLA and FDM keep a looser one for height

- MJF prints of any material: ±0.5 / ±0.4 / ±0.30 mm (inch .1 / .02 / .012) in width, length and height, plus the line OR ±0.3% OF SIZE IF LARGER. No XY and Z columns and no build direction arrow.
- SLS, SLA and FDM prints keep a looser number for height and the build direction arrow. Their width and length take the numbers Hubs publishes: SLS and SLA ±0.5 / ±0.4 / ±0.30 mm (inch .1 / .02 / .012) or ±0.3% of the size if larger; FDM, and a print that names no method, ±1 / ±0.8 / ±0.50 (inch .1 / .03 / .020) or ±0.5%.

## 2027-01-01: Round posts, outside diameters and the chamfer round their end are sized on every part drawing

- A round post, boss, disc or shaft gets its diameter on a leader to its circle, only in the view that shows the full circle. Its two ends and the chamfer round its end are sized in the side view. Before, none of these printed.
- A circle that only shows from the other side gets that view. A neck or a groove inside a bore that no end view shows gets a lengthwise section, and its diameter goes there.
- A diameter typed in a plain side view is listed and holds the drawing.
- A hole on the centre of a round part no longer prints its distance from the rim.
- A turned part says `⌀40` once instead of an overall width of 40.
- The check that lists missing sizes now also lists an outside diameter or its chamfer.
- The overall height no longer prints a loose number for the place where a chamfer ends.

## 2026-12-30: A dimension never names its feature; a small radius moves to a larger view and shows its center

- No dimension on any drawing carries a name or description any more: ordinates print the value alone, radii lose `INSIDE` / `OUTSIDE`, slot callouts lose the word `SLOT`, and bend locations on the flat pattern lose the bend's name (its tag still stands on the bend line). A tolerance the engineer types beside a value still prints.
- A size typed by hand that names its feature prints as typed and is listed in the check report.
- A radius under 2 mm on paper is called out on the sheet that shows the same view larger, when there is one. The radius the leader points to gets a center mark.
- An ordinate's 0 line starts at the corner of the part, also when a step is cut out of that corner of the view. Before, it could start in empty space below the part.

## 2026-12-30: A press brake punch or die has its own drawing template and tolerance block

- Say a part is a press brake punch or die (the tool itself) and its drawing gets the machined metal tolerances plus one line, `GROUND SURFACES ±.0008` (±0.02 mm), for the surfaces the notes call ground.
- The build says when the notes leave out the hardness, the ground surfaces or the largest load. It never fills one in.
- Parts bent on a press brake keep their own block.

## 2027-01-01: One parts list row can hold bolts that go in both ways

- The note that a bolt is dropped in head first can name single bolts of a row by their place; the others are still checked to back out head side first.
- A place where the row has no bolt is held as an open item. No drawing looks different.

## 2027-01-01: The drawing check also looks at screws drawn in their place in an install step

- A screw that no view pulls out is checked for a clear way in. When a part behind its head closes that side, the drawing is held until its parts list row says it is dropped in head first, and why.
- A person can accept such an item as it is. No drawing looks different.

## 2027-01-01: The drawing check no longer holds a clean assembly drawing for its relay and part names

- A name that only ends like a standard (relay K-EPS-EN, terminal 30) is not read as one, and neither is a view name.
- A part number such as ST185-FB-115/-116 in the parts list is not read as a size with a tolerance.
- Exploded views: every copy of a screw is checked for the way it backs out, also one that moves along with another part.
- A bolt that is dropped in head first can say so in its parts list row; it then has to back out point first.

## 2026-12-29: The mm tolerance block matches what other shops publish

- Machined metal, assemblies, router, thin laser and thin punched parts: ±0.5 / ±0.25 / ±0.13 for whole, one and two decimals (was ±2 / ±0.3 / ±0.13).
- Bent parts ±1 / ±0.5 / ±0.25 (inch .1 / .02 / .010, was .1 / .03 / .020), the press brake numbers Hubs publishes.
- Sawn parts, and bar that is sawn and bent, ±1 / ±0.8 / ±0.38 (was ±2 / ±1.5 / ±0.76; inch .03 / .015, was .06 / .030).
- Thick laser, waterjet, machined plastic and thick punch: a whole mm is ±1 instead of ±2.
- Circuit board drawings print the normal assembly block (was ±2 / ±0.3 / ±0.20), because they show assembled boards.
- Nylon printed by MJF or SLS: ±0.5 / ±0.4 / ±0.30 across, ±1 / ±0.6 / ±0.42 in height.
- Plasma, welded parts and other prints keep their numbers. Each row names the shops it comes from, with links.

## 2026-12-29: A blind hole or pocket of a bent part is on the flat pattern, in the face it is cut from

- A bent sheet metal part with a blind hole or a pocket now gets it on the flat pattern. Before, the blank showed full metal there, the drawing was held as not ready, and the folded views sized the blind hole.
- Cut from the face the flat pattern shows: a round one reads its size and depth there, `⌀8.0 ↧1.0`, placed like every other hole. Another shape is placed by its sides like a cut-out and gives its depth with its corner radius, `4X R2.0 ↧0.8`, or alone when its corners are sharp, `↧0.8`.
- Cut from the other face: a second view, `FLAT PATTERN, OTHER FACE`, shows the blank turned over left to right and sizes only what is cut from that face. Its places run from the flat pattern's own 0,0 corner. It stands beside the flat pattern when both fit at one scale; the bend table then goes under it. With no room it gets a sheet of its own, and a note on each sheet points to the other.
- The engineer can put that view on any sheet: `other_face_sheet` and `other_face_at` in the drawing's sheet metal settings.
- The folded views no longer size these holes, and no view from below is added for one under the base. A blind hole made after bending stays on the folded views.
- A pocket with no flat floor, one round an island or one with a through hole at its edge is still listed and holds the drawing.

## 2026-12-26: A through hole stepped on a far face is sized from the face shown, ending in FAR SIDE; the wall between two facing holes gets a section and a detail when the engineer asks

- A through hole with a counterbore or countersink only on a face the sheet does not show is sized in the view that shows the hole, and that step ends in `FAR SIDE`: `⌀6 THRU` over `⌴ ⌀12 ↧4, FAR SIDE`. Before, a sheet was added with a view of that face. When the sheet already has a view of that face, the callout is there and prints no `FAR SIDE`, as before.
- The flat pattern of a bent part reads as it did: a countersink cut from the blank's other face prints `⌵ ⌀6.0 X 90°, FAR SIDE`.
- Every far-side step now prints a comma before the words, as SOLIDWORKS does: `⌴ ⌀10 ↧3, FAR SIDE`, `⌵ ⌀6.0 X 90°, FAR SIDE`. Before, it printed without the comma. `BOTH SIDES` and `THRU FAR SIDE ONLY` read as they did.
- A blind hole on a face no view shows still gets the view that looks at it.
- Two blind holes drilled toward each other: the engineer can ask for an added sheet with a section along both and a detail of the wall between them, with no sizes (`wall_section` in the drawing's settings). Nothing is added unasked, and nothing judges how thin a wall is: that is the engineer's call.
- A section that finds no room is listed and holds the drawing.
- A bent part with a countersink or counterbore is no longer held as "one face is cut back more than the other". That check was a false alarm for a hole stepped on one face; a pocket or a slanted edge on one face is still listed.
- A size the engineer types on an ordinate drawing, with an end where its view draws no line (the floor inside a closed box seen from outside), is now printed as a warning and listed in the check report. It never holds the drawing, because an engineer typed it. Before, nothing said so. A size typed to the sharp point of a bent or rounded corner (a formed size to the mold line) is not listed.

## 2026-12-26: A count such as 4X covers only what its own view shows, on radii, chamfers and sections too

- A radius or chamfer callout with a count (`4X R.31`) now counts only the corners its own view shows. Before, a bracket with four rounded base corners, two of them under a square upright, read `4X` on the top view, which shows two.
- When another view shows the whole group, the callout goes there (the view from below, in that example) and the drawing gets that view when it has none. When no one view shows them all, each view counts the ones it shows and none is counted twice.
- Corners no view can show are never counted. They are listed for the engineer and the drawing is held.
- A section that sizes holes no view can look at counts only the holes it cuts through. Equal holes off its cutting plane get a section of their own. Before, one section said `3X` while it cut through one hole.
- A hole sized in such a section now gets its location there too: its height in the section, and where the section cuts. Before, it had a size but no location, and the drawing still passed as ready. A hole left without a location now holds the drawing.
- In such a section the callout's leader ends on the edge of the hole nearest its text. Before, it could run across the hole to the far edge.
- A covered corner is no longer taken for a shown one at small scales.
- Not changed: counts on a flat pattern and in the view of an angled face. They already counted only that view's own features.

## 2026-12-28: A 3D printed part is dimensioned like a machined part

- A 3D printed part's drawing now shows every hole, slot and radius with its place, and its overall sizes without parentheses, the same as a machined part. Before, it showed up to four hole sizes with no places, no slots or radii, and its overall sizes in parentheses, and a printed part with a slot was held as NOT READY.
- The same goes for a cast or molded part and any other made part. Only the tolerance block still follows the process.
- An engineer can still type parentheses or REF on a single size. A purchased part keeps its lighter sheet.

## 2026-12-27: A voltage in a wire label is no longer read as a tolerance

- A label such as Switched +12 V held the drawing for a tolerance nobody typed. The check now leaves signed volts, amps, watts, hertz, temperatures and wire sizes alone.
- Every real typed tolerance, such as +0.08/0 or +0.1 mm, is still caught, also when a voltage stands in the same text.

## 2026-12-27: An edge you can't see no longer blocks a dimension

- The check that asks "could a reader mistake this edge for another one?" also counted edges deep inside or behind the part that the view never prints. On the side of a large box base no dimension could pass.
- It now counts only edges the view prints. An edge seen through an opening, or drawn dashed, is still caught.

## 2026-12-27: A typed tolerance is never missed because of how it is written

- A hole callout such as ⌀5.0 +0.08/0 THRU went out as READY with nobody's initials against it, because the check only knew ±.1 and +.1/-.0. It now also sees a zero with no sign, +.1 on its own, two limits (5.0/5.1), MAX or MIN, and a fit such as H7.
- Such a drawing now says NOT READY until the tolerance is taken off or accepted with the initials of the engineer who gave it. That includes one carried over from the last revision.
- Nothing on the sheets looks different.

## 2026-12-27: 3D print tolerance blocks by print method, with height apart from width and length

- A 3D printed part's tolerance block now depends on how it is printed, and height (Z, along the build) has its own numbers, looser than width and length (XY). Inch `.XX / .XXX`, plus or minus; `.X` is `.1` for all (the mm block shows the same amounts):
  - MJF: XY `.03 / .020`, Z `.04 / .030`.
  - SLS: XY `.03 / .020`, Z `.04 / .035`.
  - SLA: XY `.03 / .020`, Z `.03 / .025`.
  - FDM, and a print that names no method: XY `.03 / .025`, Z `.04 / .035`.
  - Before: `.2 / .03 / .020` for all but FDM, and `.3 / .06 / .039` for FDM.
- New spec field `build_direction` (a model axis such as `+Z`): the block then shows an `XY` and a `Z` column, and sheet 1 shows one arrow marked `Z` with `BUILD DIRECTION` beside a view. The program never picks the direction.
- With no build direction the block has one column with the height numbers, the looser set.
- Nothing else on a drawing changes.

## 2026-12-27: Callout text never sits on the part

- On a flat pattern, a hole, slot or radius callout whose text was written on the blank now stands off it, beside the nearest clear edge, with the leader running out to it. A callout that already stood off the blank stays where it was.
- Machined part views already kept callout text off the part; that is now a written rule with its own test.
- When a sheet has no room off the part on any side, the text goes on the part as before and the drawing prints a warning. It never stops the drawing.

## 2026-12-26: Slots are sized by their end radius and placed by both radius centers, on every part

- A slot prints its end radius, 2X R5, with a location line to each of its two radius centers and a cross on each. Nothing is placed or marked at its middle. This is the way the owner circled as correct.
- Flat patterns now read the same way. Until now they printed SLOT 6 X 14 CENTER TO CENTER THRU with one location to the slot's middle.
- On machined and cut parts the radius callout's leader leaves the slot's near end and runs outward, instead of crossing the part. A blind slot shows its depth beside the radius.
- The engineer can pick another style for a drawing: one callout with the distance between the radius centers, one with the overall length, or two dimensions on the slot. The style never depends on how the part is made.

## 2026-12-27: Leader lines that touch now count as crossed

- Two balloons side by side could have the level ends of their leader lines meet in the middle. On paper that looked like one line joining the two balloons, and the drawing counted it as no crossing.
- Leader lines that touch or lie on top of each other now count the same as lines that cross: in the warning under the READY line, in each view's count, and when the drawing decides whether to re-arrange a view's balloons.
- Level ends that face each other now keep 3 mm of paper between them. Where a row has no room for that, the balloon moves out of the row or goes to a view with more room.
- A view with no crossed or touching lines is drawn exactly as before. A very crowded view that must keep all its balloons may show one more warning than before, because touching now counts.

## 2026-12-27: Circuit boards on assembly drawings are drawn as a plain board with a few main parts

- An assembly drawing no longer draws every resistor and chip. A circuit board is a plain rectangle with its screw holes, its connectors, the parts that touch something else, and its tallest parts.
- The model and the parts list do not change, and a drawing of the board itself still shows everything.
- An engineer can name the parts to show on one drawing, or have the whole board drawn.
- Sheets with a full board on them are made much faster: a sample with 144 components took 19 seconds instead of 74, with the speed-up below already in.

## 2026-12-27: Slow drawings really go faster in cloud sessions

- After a yes to "draw it faster", a cloud session with 4 cores still drew one view at a time. It now draws up to 3 at once and keeps one core free. The drawing comes out exactly the same.
- Other long CAD jobs in a cloud session get the same room.
- Nothing changes on your own PCs: they keep the same cores and memory free for Fusion and your other programs.

## 2026-12-26: Fewer revision triangles, rev letters without an approval step, an ECR column and month/day/year dates

- Revision triangles: one near each view that changed (off its upper right corner, never on the view) and one beside the parts list, however many things changed there. The revision table's description says what changed. No more triangle on every changed spot and row.
- A triangle that finds no room at full size is drawn smaller.
- A drawing in a job with no approval step (the normal case: personal projects, anyone working alone) prints its rev letter as soon as it is made. APPROVED BY and DATE may stay blank, and nothing calls the drawing unfinished because of it.
- One letter a day there: a model changed again on the day its newest letter was made keeps that letter. The change is added to that letter's row in the rev log.
- A job that does have an approval step prints no letter in the REV box until it is approved. Its rev log and triangles still show the letter.
- The revision table has a new first column, ECR, for the change request number (up to ECR-999999 on one line). It is blank where there is none.
- The revision table prints its dates month/day/year with four-digit years, such as 04/03/2026. The title block date is unchanged, and rev log files are read as before.
- The ECR, REV, BY and DATE columns are only as wide as their longest text, so DESCRIPTION gets the rest of the same 108 mm table.
- A date typed into a rev log with slashes and a four-digit year that could be read two ways (03/04/2026) now stops the run and asks for year-month-day. One that reads only one way (25/03/2026, 03/25/2026) is taken that way.
## 2026-12-26: No cosmetic threads in assembly drawings

- An assembly drawing no longer draws thread lines (cosmetic threads) in any view, at any size: a screw or a threaded hole there is a plain outline. This is how SolidWorks does it.
- A person can turn them on for one drawing: for every view, or only for the views named. Turned on, they look as they did before.
- Part drawings are unchanged. A thread size the engineer wrote on the drawing stays: that is text, not thread lines. The check report still lists every thread.

## 2026-12-26: Groove angle and root gap now print on the weld symbol

- A butt weld's root gap prints inside its weld symbol, and its groove angle just beyond the symbol's open end. Before, both were only in the weld table.
- The weld table no longer has the ANGLE and ROOT GAP columns.
- It works for square, V and bevel welds, on the arrow side, the other side and both sides, with one number or both. On a weld on both sides the angle prints on each side and the gap once.
- A symbol with a gap is drawn a little larger, so the number never touches its lines. A weld with neither number looks as before.
- A weldment no longer needs a weld table to carry these numbers.
- Nothing to do on a PC.
## 2026-12-26: New default tolerance blocks

- The default numbers in the tolerance block changed for most ways of making a part. They now go by decimal places, whatever the part's size, and are looser only where a process can't hold them. Each number has a named shop or engineering source; the ISO classes are no longer the basis.
- Inch `.X / .XX / .XXX`, all plus or minus (the mm block shows the same amounts):
  - Machined metal, assemblies, nothing named: `.1 / .01 / .005`, as before.
  - Router, laser under 1/4 in, punch up to .13 in: `.1 / .01 / .005` (the last was `.008`).
  - Laser 1/4 in and thicker, waterjet, machined plastic or wood: `.1 / .02 / .010` (was `.2 / .03 / .020`).
  - Punch over .13 in: `.1 / .02 / .015` (was `.2 / .03 / .020`).
  - Bent sheet metal: `.1 / .03 / .020` (the first was `.2`).
  - Welded sheet metal: `.1 / .06 / .030` (was `.2 / .08 / .039`). Plasma: the same (was `.3 / .06 / .039`).
  - Sawn metal: `.1 / .06 / .030` (was `.1 / .01 / .005`, so this one got looser). Holes drilled in a sawn part take these rows too: a hole that matters needs your own tolerance beside it.
  - Large weldments: `.2 / .13 / .063`.
- A laser cut now changes to the looser rows at 1/4 in (it was over .13 in). Waterjet and plasma no longer change with thickness.
- Weldments come in two kinds now: welded sheet metal and large weldment. The "how is it made" question offers both. A drawing whose saved answer only says "weldment" or "welded" stops and asks which one it is. It never guesses.
- Not changed: 3D prints (their new numbers come separately), circuit boards, harnesses, engraved marks, angles, and how the block looks.
## 2026-12-27: Big assembly drawings are made faster

- Assembly drawings take much less time and come out exactly the same. A sample enclosure with 10 views went from about 2 minutes to 45 seconds. How much a real drawing gains depends on its parts.
- When a drawing would still take more than about 10 minutes, Claude asks you first whether to speed it up. Yes: several views are drawn at once, never using more of the computer than it has free, and finished views are kept, so the next time only views with a changed part are drawn. No: it runs as before, and the question does not come back for that drawing.

## 2026-12-26: Your own K factors for bent parts, in a table you can edit

- A bent part is still laid flat with the usual K factor (.40 steel, .42 aluminum, .45 stainless) when nothing else is set. New: you can keep your own values in a small table, one line per metal and thickness, and edit it in Notepad or Excel.
- The table is a file named `k-factors.csv` in your project, or in your models folder for every project on that PC. A starter copy comes with the plugin. It is never kept inside the plugin, so an update can't overwrite it.
- Which K is used, in this order: the K given for that one part, the K of the model's own sheet metal rule when it is known, your table, then the usual K.
- A line in the table that can't be read stops the drawing and names the line, so a value you typed is never skipped without a word.
- Nothing on a drawing looks different when you have no table. With a table, the K in the bend table is yours; the line under it still reads `ASSUMED, NOT FROM THE MODEL` until the owner picks its wording.
- Not in this change: checking that a bend stays inside the drawing's tolerance block.

## 2026-12-26: A location line stops at the first feature, and its number carries the count

- A location line (the thin line from a number at the side of a view to the hole or slot it places) now stops at the first feature it reaches. Before, it ran on through every hole at that place, from hole to hole across the view.
- When two or more features share that place, the number says how many: `2X 60`. The count goes first, as on every callout.
- A slot or a cut-out is one feature, so a line through a slot's two round ends gets no count.
- The same on machined parts, flat patterns and auxiliary views. Callouts (`4X ⌀5 THRU`, `2X R5`) did not change.

## 2026-12-27: A personal project no longer needs drawings

- Drawings are required only for a design that goes into a PDM system, such as sparkCAD. There, filing still fails when a part we make has no drawing.
- In a personal project Claude makes the drawings you ask for. Filing a version there no longer warns about a part with no drawing, and machined, printed and welded parts no longer need one either.
- When a folder has no drawing at all and nothing marks the project as personal, filing still warns, because nothing says whose design it is.

## 2026-12-27: A repo's copy of the drawing template updates by itself, with no question

- When the drawing template here changes, a repo that keeps its own copy is brought up to date through that repo's own pull request. Before, Claude asked first, and a question nobody saw left the copy behind.
- A part that someone changed in that repo stays as it is, and Claude names it.
- The question about updating the CAD setup on a PC stays as it was.

## 2026-12-26: The MATERIAL box takes the model's material, and a person may type over it

- A part drawing now prints the material the model names. Before, the material was a typed field and the model's own was left out.
- A person can still type other words for one drawing. They print on that drawing, the model stays as it is, and the check report notes that the words were typed and what the model says.
- Claude never types a material by itself. When the model names none and nobody typed one, the box stays blank and the drawing is NOT READY. Nothing is guessed.
- A drawing made the old way, with only a typed material, still prints it. The check report notes that the model names none.
- A Fusion STEP file carries no material name, so the program that reads the Fusion model passes it along with the file.


## 2026-12-26: Weldment cut lists read from the bottom up

- The cut list on a welded frame drawing now reads like the parts list: its headings are at the bottom, item 1 sits just above them and the numbers go up. The table stays in the same place and has the same size, and its CUT LIST title stays on top.
- One drawing can turn its own cut list around (headings on top, reading down) with the setting `cut_list_reads: 'down'`. Parts lists have no such setting: they always read from the bottom up.
- A cut list that reads the wrong way makes the drawing NOT READY.

## 2026-12-26: The parts list has a little space above the title block again

- The parts list stands 3 mm above the title block on sheet 1 again, and now the same 3 mm above the title strip on later sheets. It still stands against the right border and reads bottom to top.
- A list made automatically always goes to that same place. Rows that don't fit on sheet 1 go on to the next sheet, as before.
- New: a person can type where sheet 1's list goes (`bom_place`), anywhere on the sheet. The views keep clear of it.

## 2026-12-26: Threads in bought parts' models draw as the thread symbol

- A thread that a maker modeled tooth by tooth in a bought part (a screw terminal on a circuit board, a connector's coupling thread) now draws as the plain thread symbol, like every other thread. Before, the drawing could not take such a thread out, drew it tooth by tooth and stayed NOT READY.
- The maker's model file is never changed. The swap happens only inside the drawing.
- Nothing else on a drawing changes. A thread that already drew as the symbol draws exactly as before.
- Still to check: the real TE connector model, once the project that reported this sends it. A test shape with the same thread sizes passes.

## 2026-12-26: A scan or a mesh no longer gets a part drawing

- A part drawing is not made when the part is a scan file, a mesh file, or a body made of mesh triangles. Before, it was drawn as an outline and dimensioned as well as it could be, with a warning.
- The message says in plain words that the part is a scan or a mesh, and that it has to be rebuilt as a real model first.
- Real models are drawn as before, also ones with curves, splines, lofts, many holes or many small faces. A design made of flat triangles on purpose (a die, a pyramid) is not stopped.
- A bought part that only comes as a mesh, inside an assembly, is unchanged: outline only, listed, and the drawing waits for a person's yes.
## 2026-12-26: The parts list on sheet 1 touches the title block

- On sheet 1 of an assembly drawing the parts list stood 3 mm above the title block. It now stands right on it, against the right border, like the list on sheet 2 ("snapped to the border or title block at one corner").
- Nothing else moved: the views, the balloons and the number of rows on sheet 1 are the same.

## 2026-12-26: Screws of one parts list row may go in at two build steps

- An assembly drawing is no longer called NOT READY because some screws of one parts list row go in at one step and the rest at a later step. The step check counted item numbers only, so the second step looked like the same part fitted twice.
- Still listed, and still NOT READY: the same screw fitted twice, a whole row fitted twice, and more screws fitted than the row holds.
- New: when a later step adds screws of a row but leaves the row out of the parts already in place, the screws fitted before are missing from that view. The drawing is refused, as for any part that vanishes between steps.
- Nothing on a sheet looks different.

## 2026-12-26: Crowded assembly views sort out their own crossed leader lines

- When balloon leader lines cross in an assembly view, the drawing now fixes it by itself. First it gives the leaders more length: the balloons move to a square farther out round the view, the way SOLIDWORKS arranges them. If lines still cross, those items get their balloon in a front, top or right view that has more room.
- Every item on the parts list still has exactly one balloon. An item that only one view can show stays there, and its crossing is printed as a warning.
- A view that had no crossed lines is drawn exactly as before. Views where you list the balloons yourself keep all of them.
- Test drawings with 25 and 40 small parts on a plate went from 12 and 89 crossings to none. Very crowded drawings take about twice as long to build.

## 2026-12-26: A hole says THRU only when it goes all the way through, and is sized only where you can see it

- THRU prints only when the hole really goes all the way through. Any metal left at the bottom, however thin, prints the depth. Before, a floor of 0.001 mm or less was forgiven as a slip in the model and printed THRU. A floor thinner than 0.01 mm is now listed for the engineer, because it is most likely a modeling mistake.
- A hole, counterbore or countersink is called out only in a view that shows it. A hole on the back or bottom face gets its callout in a view of that face, and that view is added when the drawing has none.
- BOTH SIDES and FAR SIDE stay for one case: a through hole that is counterbored or countersunk on both faces. Two blind holes that face each other no longer share one callout marked BOTH SIDES; each has its own, in its own view.
- When a part has walls in line with a hole (a U-bracket), the callout says which walls the hole goes through: `THRU ALL` for every wall, `THRU NEAR SIDE ONLY` for the near wall alone. A plain plate keeps plain `THRU`.
- Every countersink prints its own diameter and angle, whatever the angle. Before, only 60° to 120° printed and the rest were listed as a problem.
- A count such as `2X` covers only the holes its own view shows. Equal holes on the opposite face are counted in their own view.
- Not changed: on bent sheet metal, holes are still sized on the flat pattern only.

## 2026-12-26: Cursor agents can take the Fusion and harness.design locks

- The plugin's copy in Cursor now holds the app lock script. Before, the session note in Cursor pointed at a script that was not in that copy, so a Cursor agent could not take a lock.
- Each PC's Cursor copy gets the script by itself within about 30 minutes of the next session start.
- Nothing to do on a PC.

## 2026-12-26: Engraved text is fully called out and placed

- Engraved or raised text now stands on a thin line, and that line is dimensioned from the part's edges both ways. The callout gives the letters, the depth, the font and the font size.
- When the letters have another color than the part, the callout says how they get it and which color: PAINT FILL: WHITE, RAL 9003, or LASER MARK: BLACK.
- The font, its size and the color come from the CAD sketch or the engineer. A STEP file does not hold them, so a drawing without them is NOT READY and says what is missing. It also asks when the CAD file colors the letters and nobody said why, or when the size can't be right for the letters.
## 2026-12-26: Sessions waiting for Fusion or harness.design now get the app in order

- A session that asks for the Fusion Desktop or harness.design lock while another one has it is put in a waiting line. Before, whoever asked first after a release got it, so a waiting session could be passed over.
- When the lock comes free, only the first in line can take it. It gets 2 to 15 minutes, by how often it has been asking, so a session that looks only every few minutes keeps its turn. If it doesn't come, the next one gets its turn.
- A session that stops asking drops out of the line by itself after 45 minutes, or at once when it says it has left.
- The status readout lists who is waiting, so a session with several jobs can give the app up between them.
- A session still running the older script is not held back by the line until its copy updates. Locks it holds are respected as before.
- Nothing to do on a PC.

## 2026-12-26: Drawings of any size, and scales you type yourself

- An assembly of any size gets a drawing now. The scales used to stop at 1:200, so anything longer than about 25 m ran off the sheet and was refused. They go on in the standard steps (1:500, 1:1000, 1:2000 and so on) for as long as needed.
- You can type any scale, such as 1:12 or 3:4, for a whole sheet or for one view. It is drawn and printed exactly as typed. A view that differs from its sheet has its scale under it.
- A typed scale that does not fit is never changed for you: the drawing is held, and the message says the largest scale there is room for.
- Drawings that already fitted come out the same as before.

## 2026-12-26: Slots are sized between their radius centers

- On a flat pattern a slot now reads its width and the distance between its two radius centers, for example `SLOT 6.0 X 14.0 CENTER TO CENTER THRU`. Before, it gave the overall length, which nobody can set a cutter or a punch to.
- A cross marks each radius center and the middle of the slot. The slot is still placed by its middle.
- Slots in a bent part are sized on the flat pattern only. A bent part whose blank was supplied and could not be matched with the model used to print the slot's end radius on the formed views; that is gone.
- If an engineer types a slot size with an overall length, the build lists it so a person can change it.
- Machined parts are not changed: a slot there keeps its end radius and a place for each radius center.

## 2026-12-26: A part made two ways has one set of tolerances again, the looser of the two

- The title block of a part that is cut, bent, welded or printed and then machined shows one set of tolerances, the looser of its processes. The second column, `MACHINED (MACH)`, is gone, and so is the word `MACH` after a size.
- A size that must be tighter gets the engineer's own tolerance beside it, which prints as typed.
- The numbers for each process did not change.
- An old drawing file that still marks sizes as machined stops with a message, so a tight size can't turn loose without anyone knowing.
- Nothing to do on a PC.

## 2026-12-26: A crossed leader line no longer stops a drawing

- A leader line that runs over a balloon, a text or another leader is now a warning. Before, a line over a balloon or a text made the drawing NOT READY, which a crowded assembly could not always clear.
- The build still says where each crossing is, on every kind of drawing, so it can be fixed where there is room.
- No drawing looks different. A part line or an extension line through a text still stops the drawing.

## 2026-12-26: Drawings can't change how they look without your own words on record

- Six sample drawings (two parts, an assembly with a long parts list, sheet metal, a bent bar, a weldment) are now drawn before and after every change to the drawing tools. If a sheet comes out different, the change can't be merged until your words about it, with the date, are written in the decisions list.
- The check also makes before and after pictures, with what went in red and what is new in blue, so you can be asked with something to look at.
- It would have caught the parts list that was turned over without asking you.
- Its limit: it sees that your words are there, not that they are true, and only what the six samples show.

## 2026-12-26: The CAD and drawing rules are short, and each one says what checks it

- The drawing rules were as long as a small book, so rules got missed and you had to repeat them. The list is now about a fifth as long: a line or two for each rule. No rule was dropped and no number changed; the background moved to a page of its own.
- Rules that stood in both the CAD list and the drawing list now stand in one, and the other points to it.
- Each rule ends with what holds it: a check that stops the drawing, a check on the filed folder, or "look yourself" where no script can judge.
- A new check fails when a rule has nothing that holds it, gets too long, stands twice, or lives only in a skill.
- Filing now also stops when the "Made with" line of the version's summary is still blank.

## 2026-12-26: Every leader bends

- Every leader now leaves its feature at an angle and ends in a level line to the text or balloon: hole and radius sizes, notes, item balloons, wire labels and note flags, on part, sheet metal, weldment and assembly drawings. Before, hole leaders and balloon lines could run straight in.
- A hole's leader points at the center of the hole.
- Balloons move round the view to where their lines bend and stay clear of each other. On a crowded test assembly that also cleared every overlap.
- A drawing with a straight leader is NOT READY, and the message says which one and how to fix it.

## 2026-12-26: The parts list reads from the bottom up on every sheet

- On every assembly drawing the lowest item number is at the bottom of the parts list, with the column headings under it. A list that goes on to the next sheet reads the same way there and starts with the next item. This replaces this morning's change, which made the list read down.
- On sheet 2 and later the list stands in the bottom right corner, touching the border and the title strip with no gap. When the size views share that sheet, it stands in the bottom left instead.
- A drawing whose parts list reads down, or is not snapped to a corner, is stopped with a message that says which sheet and item.

## 2026-12-26: Every made part needs a drawing, and round cuts get their place

- Filing a new version now fails when a part we make has no drawing, cut-only and bent parts included. Bought parts and fasteners need none. In a personal project, or while no drawing is filed yet, it only warns.
- A round cut that is open to one side used to print only its radius. Its centre is now placed both ways. The ends of a slot get their centres too, so a slot is fully sized.
- A view from below, behind or the left now measures from the same edges of the part as the top, front or right view. Before, a hole 12 mm from the front edge read 48 in the bottom view.
- Engraved or raised text prints one note with its letters and depth, such as TEXT "SPARK" 0.5 DEEP. Before, every letter was reported as missing sizes.
- A balloon's line no longer runs over another balloon. Where it can't be moved, the check fails and says in which view.

## 2026-12-26: Every assembly drawing has an exploded view, and parts move the way they install

- An assembly drawing with no exploded view and no install step that moves a part is stopped with a message.
- A part moves in straight steps along its own axes. A diagonal move, a turned part, a screw moved sideways or point first stops the drawing. A path with a corner is given as steps, up and then aside, and gets a dotted line for each step.
- Dotted lines on top of each other print as one line.
- A sub-assembly is one row of the parts list. When the assembly's STEP file has a sub-assembly and the list names its parts as loose rows, the drawing is stopped. The check report says when the STEP file could not show it.
- Not tested yet: whether a part would pass through another one on its way out.

## 2026-12-26: Every parts list row names its part, and a real change can't hide behind a decimal rev

- An assembly drawing stops when a parts list row has no part number, no description, or the same part number as another row. The message names every bad row. Before, such a list was drawn and reported as fine. A placeholder like TBD counts as blank.
- A part, assembly or weldment drawing with no part number or description of its own stops too, and so does a cut list row with no description.
- A decimal rev (C.01) is for layout and wording only. Each check report now records the material, finish, tolerances, threads, process, welds and parts list rows. The next build compares itself with the last issue and stops when one of them changed but the letter did not.
- With a new letter, every parts list row that changed (part number, quantity, material or finish, or a new row) needs its triangle, or the build stops.
- A finish given for a part prints as the last note: FINISH: and its words. Nothing prints when none is given.
- The printed parts list and the rules say description, not name.

## 2026-12-26: A drawing with an open problem is stopped, not just warned about

- The drawing program already found most mistakes, but only printed warnings that were easy to miss. Now each drawing ends as READY or NOT READY, with every open problem, its rule and how to fix it.
- Claude can't send you a drawing that is NOT READY as if it were finished, and can't file one. It can still show you one to ask about an open problem, and must say so.
- A problem can stay only when a person accepts it by name. A tolerance typed beside a size counts too, until the engineer who gave it is named.
- New checks: words that say what goes in a hole (screw, bolt, pin, press fit), a blank material, a standard named without a link to its text, a sheet number that does not exist, text over text on weldments.
- Filing checks the drawings too: approved, unchanged since it was made, drawn from the same model that is filed, and a printed parts list where parts are 3D printed.

## 2026-12-26: Claude can no longer start Fusion in the cloud

- A Fusion session in the cloud wiped the owner's Fusion settings on 2026-12-23. The rule against it was only words. Now the plugin refuses the two tools that start or drive one, in every session, and says why.
- Fusion on the PC works as before.

## 2026-12-26: Threads print as the thread symbol, and projected views follow the front view

- A modeled thread used to print every tooth, in every view. It now prints as the standard thread symbol: thick and thin lines from the side, a thin three-quarter circle from the end. Tapped holes the engineer gave a thread get the same symbol. The thread's size still prints only where the engineer gives it.
- The top, right and other projected views, and a section in a view's place, always show lines the way the front view does. A different setting typed for one of them is not used, and the check report says so.
- A part that came from a mesh prints as its outline only, and a curve made of flats prints without a line at each flat. The check report asks for the real solid model.
- On an assembly, a part smaller than 2 % of the view prints as its outline.
- Large assemblies now fit: the scales go on to 1:20, 1:50, 1:100 and 1:200, and a 12 m gantry prints at 1:100. Before, a 4 m assembly stopped with an overlap error.

## 2026-12-26: Exploded views follow the parts list

- An exploded view on an assembly drawing now moves only what its own parts list names. A sub-assembly listed as one row moves as one piece. A drawing that pulls a sub-assembly apart is stopped with a message that names the view and the item.
- The detail goes on the sub-assembly's own drawing, exploded by its own parts list. Install steps follow the same rule.
- Four screws on one row may still move in different directions, each screw whole.
- A sub-assembly that moves gets one dotted line to its place, not one for every part inside it.

## 2026-12-26: The parts list reads down on every sheet

- On an assembly drawing's first sheet the parts list read upward: header at the bottom, item 1 above it. Its continuation on the next sheet read downward, so one list read two ways. Now every sheet has the header on top and item 1 under it, and the next sheet carries on in order.
- The list still sits on the title block and still keeps clear of the revision table. The line BOM CONTINUED ON SHEET 2 now prints under the last row.

## 2026-12-25: A view drawn over a parts list is caught

- A view placed over a row of a parts list (or over a hole, cut, bend or weld table) went unnoticed: the check report said no overlaps and ok. The layout check now treats every table as solid. Anything drawn over one that is not the table's own lines and text is listed as an overlap and stops the drawing.
- The views the engine places by itself were tested and already keep clear of the tables.
## 2026-12-25: The tolerance block starts with CAD program numbers on machined metal and assemblies

- Three-decimal inch sizes on machined metal, on assemblies and on parts with no process named now get ±.005. They got ±.008. On mm drawings, two-decimal sizes get ±0.13 where they got ±0.20.
- The other rows of that block stay: .X ±.1, .XX ±.01, angles ±1°.
- Laser, router, punch, waterjet, press brake, plasma, weldment, circuit board and 3D printed blocks do not change. Neither do machined plastic and wood.

## 2026-12-25: The SCALE box always prints a real scale, never AS SHOWN

- The SCALE box of every sheet now prints the scale that sheet is drawn at, such as 1:2. AS SHOWN, AS NOTED, NONE or any other words stop the drawing with a message.
- Install-step sheets used to print AS SHOWN, with every step at its own odd scale and the words NOT TO SCALE. Now all steps on a sheet are drawn at one standard scale, the box prints it, and NOT TO SCALE is gone. A step given its own scale prints it under its title.
- An assembly's first sheet with only trimetric views used to print AS SHOWN. Its views are now drawn at one standard scale and the box prints it.
- A trimetric view on an assembly's first sheet is drawn at the sheet scale where it fits. Where it is not, SCALE and its number print under it. Before, it was drawn at an odd scale with no word.
- A sheet with tables only (a continued parts list) prints the drawing's own scale in place of NONE.
## 2026-12-25: A dimension prints the decimals the model shows, never more

- A plain 10 now prints 10. It used to be filled up to 10.0 mm or 10.00 in, which picked a tolerance row nobody had chosen.
- When the model's source says how many decimals a size shows, or how the engineer typed it, the drawing prints exactly that, ending zeros too.
- A bare STEP file does not say. Its sizes print plain, and the check report lists them so the engineer can add zeros where a size needs a tighter row.
- The check report also lists every size the tolerance block has no row for, such as a whole number on an inch drawing. Before, it listed only sizes with too many decimals.
- Flat pattern sizes that cross a bend, and bend table values, print as before.

## 2026-12-25: Install steps that do not add up are refused

- An assembly package could pass with a part that an earlier step fitted missing from a later step, so a connector hung in the air and a lid could not be fitted, and the check report showed nothing. Each step is now compared with what the steps before it fitted. A part that vanishes with no word on the sheet, or that shows up in place though no step fitted it, stops the drawing. The sheets are still written so the fault can be seen.
- A step may leave fitted parts out to keep the view clear, and then says so on the sheet: NOT SHOWN: ITEM 2, or OTHER FITTED PARTS NOT SHOWN.
- The check report lists, for every step, the parts already fitted, the parts it adds and the parts it hides. Part drawings with install steps get the same check.
- Assembly check reports now carry the four entries the drawing skill reads on part drawings: text that overlaps, overall sizes not given, unclear dimensions and views drawn twice. Before, they were missing, so "empty" could not be told from "not checked".
- Not checked yet: whether a part can physically travel into place along its path.
## 2026-12-25: The CNC check and the blend tool run on Windows, and one bad face no longer switches off a whole view's line check

- The CNC part check stopped at the start on Windows, because it asked for a Linux-only part of Python. It also stopped later, when it wrote its report about a tight inside corner. Both are fixed. The memory figure is left out on Windows.
- The blend tool had the same start problem and now runs on Windows too. GitHub now runs both on a real Windows machine for every change.
- Drawings: lines behind a nearer face are found by looking through every face. When one face could not be read, the whole view went unchecked and only a log line said so. Now only the lines over that face stay unchecked. A warning says how many, and the drawing's check report lists the sheet and view.

## 2026-12-24: The engineer can add zeros to any one dimension

- More decimals means a tighter row of the tolerance block. An engineer can now ask for more zeros on any single size on a drawing, such as 20.00 for 20.0: ordinates, hole and slot sizes, hole tables, radii, chamfers, angles, bends, cut lists, weldments and assemblies. Before, zeros went on every equal size at once, and angles and some others took none.
- Only zeros can be added. A size that would change the model's (2.2 for 2.15), or that the drawing doesn't have, stops the drawing and the message says what the model's size is. Before, it was a warning at most, and a rounded size went through unnoticed.
- The engineer's own tolerances and notes print as before.
- Flat pattern sizes that cross a bend now print two decimals in inches and one in mm. They come from the bend math and an assumed K factor, so 2.1375 claimed an accuracy the blank does not have, and no row of the tolerance block covered it. Sizes beside a bend, and a blank the engineer supplied, keep their own numbers.

## 2026-12-24: A warning when a revision has a date but nobody approved the drawing

- The date in the revision table is the approval date. A drawing with that date filled in and APPROVED BY blank used to build with no word about it. It still builds, and now it warns.
- Nothing about how releases get their dates has changed.

## 2026-12-24: Every location line runs to its feature, and cutouts show all four sides

- On flat patterns the location sizes stopped at the part's outer edge, so nobody could tell what they were for. Each line now runs to the center of the hole or slot, or to the edge, it places. When several share a place, one line runs through all of them, on machined parts and angled-face views too.
- A rectangular cutout now has a size to each of its four sides and one radius for its corners, instead of a note and a center.
- On flat patterns a size goes above or to the right when its line is shorter or clearer there. Words move out of the way of these lines, on up to three lines; a line stops either side of words only when there is no clear place.
- The flat pattern sheet's title strip gives the scale of the view on that sheet. It gave sheet 1's scale.
- A two-line MATERIAL text no longer touches the word MATERIAL.
- The sample bracket sizes its corner notch once, and its revision row has no date because the sample is not approved.
- A wide flat pattern with a cut-off bottom-left corner could stop the drawing because its `0,0 (OFF PART)` ran over the border. It now fits.

## 2026-12-24: No warning when only two extension lines cross

- The drawing check said an overall size crossed a line when it only crossed the thin extension line of another overall size. That is normal drafting, so it no longer warns.
- It still warns when an extension line crosses the part, a dimension line or anything else. Sizes still go on the side with the fewest crossings.

## 2026-12-24: The length of an angled flange is always on the formed drawing

- On some bent parts with a flange or web that is not at 90°, the formed drawing left a length open: it gave the flange end's height but not how far across it sits, or nothing at all for an angled web between two bends. Those sizes now print by themselves.
- Nothing is sized twice: a plain bracket whose overall sizes and bend angle already fix the flange looks as before.
- The missing-size check warns about the same cases when a size can't be placed.
- A hat-shaped part with angled sides could stop with "the blank would overlap itself" when it came from a STEP file. It now unfolds.

## 2026-12-24: Part folders with a hyphen in the name get their folder note

- A part folder such as `press-jig_1130` was skipped: it got no note saying what is in it, and a warning said the name needed a date ending that it already had. Hyphens now count.
- The next CAD setup or folder check adds the missing notes. Nothing already in a folder is changed.

## 2026-12-24: Sheet metal and weldment drawings print only what the model or the engineer says

- MATERIAL prints the model's own words with the gauge and stock thickness. `Stainless Steel` no longer turns into 304 with a standard and a 2B finish. The standard prints only when the grade is named in the model or picked by the engineer.
- A model that says only `Steel` gets its gauge and thickness, with no stock tolerance and no standard, because hot rolled, cold rolled and galvanized sheet differ. A warning says which picks would give one.
- The bend radius comes from the model. When nobody could read it, the drawing says so in place of a number.
- The K factor is marked `ASSUMED, NOT FROM THE MODEL` unless the engineer gives it.
- The weld process and weld quality print only when the engineer gives them (`weld_process`, `weld_quality`). A weldment no longer needs a material.
- Gone: the notes on the shop's own bend deduction, the sheet size to cut from, the rolling direction, each item's piece drawing and bolted-on parts; and the grain arrow, unless the engineer sets a grain direction.
- The material names `aluminum` and `copper` now mean just those metals. For the named grades use `al5052` and `c110`.
- Nothing to do on a PC.

## 2026-12-24: The title block date is the approval date

- The DATE box now shows the day the drawing was approved. It used to show the day the drawing was made.
- APPROVED BY and DATE are filled together, from the engineer's approval: their initials and that day. Until then both are blank, and the check file and the build say the drawing is for review, not finished.
- An approval with no date anywhere stops the drawing. Today's date is never filled in, and an agent never fills in an approval nobody gave.
- The rev log row for that revision carries the same date; the check file lists a row that differs.
- There is no drawn date.
## 2026-12-24: Slots and cut-outs in bent sheet metal are sized on the flat pattern
- The flat pattern sheet now gives the size and place of every slot, window and odd-shaped cut-out, like it already did for round holes. Before, they were drawn with no size, so a shop could not cut them from the drawing.
- A slot reads `2X SLOT 6.0 X 20.0 OVERALL THRU` and a window `CUTOUT 12.0 WIDE X 30.0 HIGH THRU`, both placed by their center. Other shapes get their corners, arc centers and radii.
- The sheets of the bent part no longer repeat the corner radii of those openings, and what you type on one moves to the flat pattern.
- A side that is neither straight nor an arc can't be sized. The drawing says so and the check file lists it.
- Callouts on the flat pattern keep off the bend table, the title and the openings.
- A wide flat pattern (about 200 mm across and 100 mm or more high on the sheet) no longer stops the drawing with an error.
- Nothing to do on a PC.

## 2026-12-24: A part made by more than one process gets both tolerance sets in one block

- A part that is cut or bent (or welded, or printed) and then machined now shows two columns in its tolerance block when machining holds tighter: the first steps' tolerances, then `MACHINED (MACH)`. Same block size, same text size, same three rows.
- The machined column applies only to dimensions marked `MACH` (for example `1.00 MACH`). The engineer says which dimensions are machined; nothing guesses. A dimension with no mark takes the first column.
- A two-column block with no marked dimension still draws, with a warning in the check file.
- One shared set (each row the loosest step) is still there on request. Steps with the same tolerances (laser cut and milled, for example) keep the one set as before.
- Two drawings are only for a part that would need a third set. The second drawing can name the first with a `MADE FROM` note.
- Every value comes from the approved table; none is new.
- Nothing to do on a PC.

## 2026-12-24: One yes or no question when something is out of date

- The on/off switch for automatic CAD updates is gone. When the CAD setup on your PC is out of date, Claude asks "Update it now?" and you tap Yes or No. On Yes, Claude does all of it. On No, it asks again only when the next version is out.
- Only one session per PC asks, however many projects you have open. A repo that keeps its own copy of the drawing template gets the same question about that copy.
- In a claude.ai project thread, no answer in 10 minutes counts as Yes, and the card says so. In the Claude Code app or terminal the question waits for you.
- Setup still never runs while a CAD job does.
- If you had answered the old switch, that answer no longer counts and the next setup clears it. Nothing is added to Claude's settings any more.
- The setup itself changed, so each PC shows as out of date once.

## 2026-12-24: Drawings show the size you modeled, and add no tolerance of their own

- A dimension now shows the model's own number. A hole made at 2.15 mm prints 2.15; it used to print 2.2, or 2.15 only when someone marked it as a tight fit. The same goes for places, depths, radii, hole tables, the flat pattern, assemblies and weldments.
- A size with no exact number (one that comes out of an angle or a bend) still prints one decimal in mm and two in inches.
- A size with more decimals than the tolerance block has rows prints whole, gets no tolerance, and is listed in the drawing's check file.
- A tolerance you type on a dimension prints as you typed it, tighter or looser. The check file lists each one. Nothing else puts a tolerance beside a size.
- A hole on a part drawing is just a hole. The press-in (PEM) hardware tags, table and tolerances are gone from the flat pattern, and so are threads read from a hole's size and the added "-6H". Hardware is on the assembly drawing and its parts list.
- Nothing to do on a PC.

## 2026-12-24: Bent sheet metal parts size their holes on the flat pattern only
- Holes in a bent part are cut while the sheet is still flat, so their sizes, tolerances, threads, countersinks and places are now on the flat pattern sheet and nowhere else. The sheets of the bent part keep the bent sizes and angles, and a note points to the flat pattern.
- A hole that is made after bending can be named in the job. It is then left out of the flat pattern, sized on the bent part, and marked AFTER BENDING.
- Every bent flange now gets its height and place on the bent part's sheet by itself, and a missing one is a warning. Before, only the overall sizes were placed, plus a stray number where a bend starts.
- One drill through two flanges is now counted as two holes in the flat blank.
- A hole size on the flat pattern no longer sits across the blank's edge, and its leader no longer crosses another one.

## 2026-12-24: Holes are sized the way a machinist reads them
- A hole in an angled face now gets a proper auxiliary view: a view square to that face, lined up with it, showing just the face, its hole sizes and where the holes sit. The angle of the face, and where it starts, are given in the view that shows it edge-on.
- Nothing is sized on a trimetric or on a hole that shows as an oval any more. When a sheet has no room, the view goes on another sheet. When no view can show the hole, a section does.
- A hole gets one leader, in a view where you can see it. A hole on the far face used to be called out from the near side with "(FROM -X SIDE)", sometimes as a second leader on the same circle. Now the left, bottom or back view is added for it. Two equal holes facing each other get one callout that ends in BOTH SIDES.
- Two equal counterbores on both faces of a plate used to print one wrong depth. Fixed.
- A ring groove cut in a face (a bore with a core left standing in it) used to read as closed at both ends, so its depth was not called out in a normal view. It now reads as open, with its depth. Parts with hundreds of holes are read about four times faster.
- The count comes first on every callout: `4X R5.0 INSIDE`, not `R5.0 INSIDE (4X)`.
- Agents now look up drawing practice online before they answer or build, and link what they read.

## 2026-12-24: The CAD plugin holds no pieces of the other plugin

- The CAD plugin's repo carried 15 files copied from the other plugin (project state checks and a rule text). They are gone, so nothing there can fall behind or be updated twice.
- The file guard, the secret scan and every CAD test stay.
- A new test stops such copies from coming back.
- Nothing changes in your projects, and there is nothing to do on a PC.

## 2026-12-24: The scan fitting tools are finished; hard parts are modeled by hand

- No more work goes into making the automatic scan fitting better. The tools stay as they are.
- When a scan does not close into a clean solid, agents now model the part by hand from the scan, instead of tuning the fitting.
- Nothing to do on a PC.

## 2026-12-24: Initials only in DRAWN BY and APPROVED BY

- Both boxes now hold a person's initials and nothing else, on every drawing template. The title block has one date: the DATE box right of APPROVED BY.
- Before, the APPROVED BY box also accepted a date typed after the initials, and the rule text said it had room for one. Now a date typed there is dropped with a warning, and a full name or an agent name stops the drawing.
- Nothing to do on a PC.

## 2026-12-24: Test windows are closed by one plugin, not two

- With both of your plugins on, the same clean-up of leftover test windows ran twice at every step of a session. The CAD plugin's copy is gone; the other plugin does it alone, as before.
- A repo that has only the CAD plugin no longer gets that clean-up.
- Agents still close what they opened in Fusion or harness.design before they hand the app back.
- Nothing to do on a PC.

## 2026-12-24: A tiny slip in the model no longer turns a through hole blind

- Two faces of a model that should be one, less than 0.001 mm apart, could leave a skin across a hole. The drawing then said the hole was blind. Metal that thin is now ignored and the hole says `THRU`.
- A real floor still counts: 0.005 mm is tested, and so are two tapped holes facing each other, which keep their own thread and depth.
- Nothing to do on a PC.

## 2026-12-24: THRU only on holes that go through

- Two blind holes drilled toward each other from opposite sides, with solid metal between them, were called out as one hole: `THRU`, or `THRU` with a counterbore when their sizes differ. A shop would have drilled through the part. Each now gets its own callout with its depth.
- One blind hole with a thin floor also read `THRU` (under about 1.5 mm for an 8 mm hole, 0.8 mm for a 4 mm hole), and so did a hole with a ball end. They now give their depth, however thin the floor is.
- **Check older drawings** of parts with holes facing each other from two sides, with a thin floor under a hole, or with a ball end. Make those drawings again.
- Nothing to do on a PC.

## 2026-12-24: The arrow for a slanted hole stays with its hole

- The viewing arrow of a slanted hole could land 18 to 30 mm from the part with nothing showing which hole it meant. It now goes to whichever hole of the view has room, close to it.
- Where the hole is deep inside the part, the arrow stays outside and a thin center line joins it to the hole.
- When even that leaves the letter on a line, the checks list it.
- When one view stands for holes all the way round a part, its arrow points at a hole you can see, not one behind the part.
- Nothing to do on a PC.

## 2026-12-24: Good Fusion exports are no longer refused

- Splitting a Fusion export into one file per part could stop with "does not match" although every part was fine. Small threaded and knurled inserts set it off: their volume reads a hair different each time the file is opened, while the part stays the same.
- The check now looks at each part's name, place, turn, size, number of faces, area and volume. A part that is really changed, missing, moved or turned still stops it, and the message now names each one and where it sits.
- A part name with a letter such as Ø no longer stops the split either.
- Nothing to do on a PC.

## 2026-12-24: A hole reads the same on the flat pattern

- The flat pattern sheet used to print only a hole's size. A tolerance given to that hole, its thread, and its counterbore or countersink were on the dimension sheet only, so a shop cutting from the flat pattern could miss them. Both sheets now say the same.
- Two holes of one size with different callouts are no longer counted together (`2X`) on the flat pattern.
- A tapped hole shows the size to cut, then the thread. A countersink says FAR SIDE when it is on the back of the blank as drawn.
- With a flat pattern you supply yourself, if it is not clear which hole is which, the callout says SEE SHEET 1 and the checks warn you.
- Drawings whose holes are all plain keep their words. Nothing to do on a PC.

## 2026-12-24: A large, ragged casting gets the rounds it needs

- From the raw scan the bezel was refused at the limit of 30 repair rounds with 1 of its 679 faces open. Two rounds more close it. The limit is now 60 rounds and 5 hours.
- A part that makes no progress for 8 rounds still stops early, as before.
- Nothing to do on a PC.

## 2026-12-24: Holes that run at a slant are called out

- A hole that leans away from every flat view used to be left off a part drawing with no word about it. A strut lost four countersinks that way. Each slanted direction now gets its own small view looking straight into the hole (VIEW A), with an arrow A on the main view and the full callout beside it.
- No room on the sheet: the callout points at the oval the hole shows as, and the checks say so. A hole that no sheet calls out is always listed as a warning.
- Where the face is not square to the hole, a depth or countersink width differs round the rim, so no number is printed and the checks ask for a note.
- The hole's place and angle still come from your own dimensions or the "3D model defines" note; the checks warn when there is neither.
- Drawings with straight holes only do not change. Nothing to do on a PC.

## 2026-12-24: The PC has its own update switch

- All your projects on a PC share one CAD setup, so its automatic updates now have one switch for the whole PC. A repo's switch covers only that repo's own copy of the drawing template. Both are off until you choose.
- Claude asks about the PC once, not in every repo, and asks about a repo only when it keeps a copy of the template.
- Say "turn automatic CAD updates on for this PC" or "for this repo", or "off". An answer you already gave on a PC is kept.
- Only one CAD setup runs at a time on a PC. A second session that finds it out of date skips it, and a late one stops when there is nothing left to do.
- The setup itself changed, so each PC shows as out of date once.

## 2026-12-24: Printed sizes are rounded once

- Some sizes were rounded twice, so a few printed one step too high or too low: a bend line at 143.047 mm printed 143.1 and now prints 143.0. This hit ordinates, hole and radius callouts and the flat pattern, in inches and metric. Before, a tight 3-place inch location could be off by .001.
- A size exactly halfway now always rounds up: .125 in prints .13 and 12.25 mm prints 12.3. Before, some went up and some down.
- A drawing you make again can show a last digit that differs by one. The part did not change.
- Nothing to do on a PC.

## 2026-12-24: Automatic updates you can switch on and off

- You now choose per repo whether the CAD tools update themselves: the CAD setup on your PC, and the repo's own copy of the drawing template if it keeps one. Off is the default.
- Claude asks once in each repo with CAD work, and again whenever it sets up a PC. Say "turn automatic CAD updates on" or "off" any time to switch.
- Off: one line tells you when something is out of date, and "update the CAD setup" does it once. Until you answer, updates are off, so nothing updates itself without your yes any more.
- On: no questions, still never while a CAD job runs. It adds one sentence to Claude's settings on that PC, because Claude's own safety check refused the setup re-run without it. Off takes it out again. Say it once on each PC.
- One PC, several repos: the PC setup updates when you open any repo that is on.

## 2026-12-24: Sheet metal drawings print two decimals

- Sheet metal sizes now print two decimals in inches and one in metric, on the formed views and the flat pattern, like the other drawings. A laser cut and bent part gets ±.03 in or ±0.8 mm on them. Before it was ±.020 in or ±0.50 mm.
- Holes you mark as tight fits print one more decimal, for their size and their location, on the flat pattern too.
- The bend table and the bend radius note keep their extra decimal, because the shop works out the blank from them. Holes for pressed-in hardware keep the maker's size.
- Nothing to do on a PC.

## 2026-12-24: Countersinks print at every angle and name the right side

- Countersinks of 110° and 120° never printed on part drawings, and 100° only sometimes. Now every one from 60° to 120° prints.
- A countersink or counterbore cut only in the far face used to read as if it were in the near face. With a counterbore on each face, FAR SIDE stood on the wrong one. Both now say FAR SIDE where it belongs, and a hole countersunk on both faces gets a line for each.
- A tapered bore no longer prints as a countersink. Anything found in a hole that the callout can't give now shows up as a warning.
- Look again at drawings of parts with steps on the far face made before today: their callouts may name the wrong side.
- Nothing to do on a PC.

## 2026-12-24: More curved castings close, with fewer patches

- The steering knuckle, pump hanger and bezel scans now each become one closed solid, with 91.7%, 91.1% and 83.4% of it within 0.2 mm of the scan. None was ever finished before.
- The fuel pump needs 223 curved patches instead of 338 and grades 93.4% (94.9% before). The pedal adapter needs 258 instead of 456 and grades 85.2% (86.6% before).
- Bad spots in a scan (false pinholes, tiny burrs, crumpled ground) are smoothed over, only where they are. The report lists every spot, its size and how far it moved. The grade is still taken against the scan as it came.
- A few faces could go missing in a print or STL export even though CAD called them valid. The cause is fixed. Every solid is now saved, opened again and tested face by face before it counts as done, and the grade counts any face it can't measure as a miss instead of skipping it.
- The STEP file now says how close its borders really are (0.02 mm). It used to claim 0.005 mm, and a CAD program opening it redrew a few borders up to 0.5 mm wrong.
- A mostly flat part keeps its true flats: dents where the scanner saw nothing are no longer copied into the solid.
- A rounded edge that keeps the CAD engine busy without end is stopped after 30 seconds. One that leaves a corner open is taken back. Both stay sharp and are listed as left out.
- The bezel's scan is ragged at its thin rim, so 1 of its 678 faces could still go missing in an STL. The report counts such faces.
- On the home PC the fuel pump now takes 4 minutes (12.5 before) and the pump hanger 19. One as large as the bezel takes over an hour. Nothing to do on a PC.

## 2026-12-24: Inch weldment drawings print two decimals

- Sizes and cut lengths on inch weldment drawings now print 6.00, not 6.000. The welding shop gets ±.08 in on them, the same as on the metric drawing of the same part. Before it was ±.039 in.
- Weld sizes and root gaps keep three decimals (a 1/8 in weld stays .125).
- Nothing to do on a PC.

## 2026-12-24: Metric drawings print one decimal on every size

- Machined, printed, assembly and weldment drawings in millimeters now print 17.0 and 31.4, not 17.0 and 31.39. Two sizes of one slot no longer get different tolerances just because one is a round number.
- Holes you mark as tight fits print two decimals, for their size and their location. That now also works in hole tables and named locations, on inch drawings too (three decimals there).
- Sheet metal stays at two decimals.
- Nothing to do on a PC.

## 2026-12-24: A drawing template copy that is ahead is no longer called behind

- A project with its own copy of the drawing template (SR Drawing) could be newer than the plugin installed in that chat. The notice then called the copy behind and told Claude to set it back to the older version. Nothing was set back.
- Now the notice says the plugin is probably the older one, says where to check, and never sends a copy back.
- It does not call such a copy up to date either, because a mistyped version would look the same.
- Nothing to do on a PC.

## 2026-12-24: The flat pattern sheet no longer guesses which side it shows

- When a flat pattern is supplied and nobody can tell which side of the part it shows, the sheet used to say SAME SIDE AS TOP VIEW. If that was wrong, the part could be bent backwards. Now the title names no side, a note says it is not confirmed, and the bend table gives no UP or DOWN until someone says which side it is.
- The same goes for the face that clinch nuts and studs are pressed into.
- A bend that came with no direction used to print UP. It now prints a dash and says so.
- Flat patterns made from the model itself are not affected: their side is always known.
- Nothing to do on a PC.

## 2026-12-24: The flat pattern sheet says where 0,0 is and which bend is which

- On a part with a slanted flange the 0,0 corner can fall where there is no metal. A shop that zeroed there would cut the part off position. The sheet now says 0,0 is off the part, draws the corner, and gives a corner on the metal to zero on.
- Every bend line location now carries its bend's name, and a slanted bend line shows its angle.
- Metric sheet metal drawings always print two decimals (17.00, not 17), so both sides of one slot get the same tolerance.
- The note about formed sizes names the sheets those sizes are really on.
- When a flat pattern you supply shows the other face of the part, the title says OPPOSITE SIDE TO TOP VIEW.
- Nothing to do on a PC.

## 2026-12-24: A metric sheet no longer prints as the wrong gauge

- A 1.5 mm aluminum part used to print as `.063` sheet, 1.60 ±0.09 mm, a range that leaves out the part's own 1.5 mm. The shop could have cut it from the wrong sheet. Now a size is used only when its printed tolerance really holds the part; otherwise you are asked: redo the model at a standard size, or confirm the odd thickness.
- The same happened with 2.5 and 3.2 mm hot rolled steel, and 0.8 mm cold rolled and galvanized. Every normal inch gauge drawn in millimeters still matches as before.
- When a drawing names a gauge the part doesn't fit, the question now also offers to confirm the odd thickness.
- Nothing to do on a PC.

## 2026-12-24: SR Fasteners screws pass the release check

- Filing an assembly with SR Fasteners screws inside used to fail, because the check only knew words like "screw" and not part numbers like `SSH-M3-0.5 x 12 18-8 SS`. Now it knows every SR Fasteners number, so no extra text is needed in the screw's name.
- An ordinary part left inside the assembly still fails, and the message now names it. One screw in the Parts folder can no longer hide such a part, and neither can a part that is hollow.
- New: a Fusion export (one file with everything in it) can be split into the assembly file plus one file per part. Every part stays where it was, repeats and subassemblies included, and the screws stay inside. The result is read back and compared with the export; if anything moved or is missing, nothing is filed.
- Nothing to do on a PC.

## 2026-12-23: One plugin update line per reply

- When several updates arrive before the next reply, the reply shows one `HB updated:` line: the newest change plus how many more there were. It used to show one line for each update.
- Nothing to do on a PC.

## 2026-12-23: Finished work is no longer called unfinished on Windows

- The check that a pull request is fully wrapped up could say a file was missing when Windows had only failed to read GitHub's answer. It now reads the answer right, and says "not checked" when it can't. It also no longer stops halfway when it prints a letter Windows can't show.
- The other scripts that read GitHub or git answers got the same fix.

## 2026-12-23: Scans with curved areas become one closed solid

- Turning a scan into a solid used to stop at parts that are mostly curved. Now each curved area is filled between its neighbours' edges, smooth where the part is smooth, so the result is one closed solid you can open and machine. It holds true surfaces, never triangles.
- Tried on two of your archived castings: the fuel pump closed as one solid with 94.9% of it within 0.2 mm of the scan, and the pedal adapter with 92.6% within 0.18 mm where the scan has data. Both were refused before.
- A part that can't be closed this way is still refused, with the reason. Every curved patch that sits off the scan, and every tight corner that is not quite smooth, is listed in the report.
- The accuracy grade was too harsh on big curved faces, because it measured them on a coarse mesh. It now measures the real surface.
- A curved casting takes about 10 to 30 minutes. Nothing to do on a PC.

## 2026-12-23: CAD PC setup waits for running CAD jobs

- Setup no longer runs while a CAD job is running, because both use the same Python. It names the job, changes nothing and stops.
- When Claude's auto mode refuses the automatic setup update, Claude now tells you so, with the reason and how to do it yourself. Before, it could stay silent and the PC stayed behind.
- The **handbuilt-cad setup** shortcut on the Desktop now also works on a PC that runs from a git clone: it updates the clone first.
- An older plugin copy no longer says that a newer PC setup is behind.
- To do on a PC: setup runs once more after this update. If Claude says it was refused, double-click **handbuilt-cad setup**.

## 2026-12-23: CAD skills start on more of the ways you ask

- Asking for a redline of a drawing, one single check on a model (overlaps, hole sizes, thin walls), the next revision folder, or a model from photos plus a scan now starts the right skill. So does asking to build a part by hand after a failed Fairsolid run.
- Tested with 108 sample questions on the six main CAD skills.
- Nothing to do on a PC.

## 2026-12-23: The plugin update line is short and shows no ID codes

- The line at the end of a reply now reads `HB updated: <what changed>`. The ID codes and version numbers are gone, and a long title is cut short.
- A brand-new session shows no update line. A chat you already had open still shows one line per update.
- Nothing to do on a PC.

## 2026-12-23: Scan-fitted parts no longer fill the drawing with tiny edge sizes

- A curved edge made of many short flats, as on a part fitted from a scan, used to get a size callout for every flat, which buried the view. Those are now left off. Real chamfers keep their sizes.
- A chamfer too small to show at the sheet's decimals (it printed as .00) gets no callout.
- Part drawings now also warn when text sits on other text or a line runs through a text.
- Nothing to do on a PC.

## 2026-12-23: Clinch nuts and studs on sheet metal drawings

- PEM and other press-in hardware is now called out: its holes carry the maker's size and tolerance and a tag (H1, H2 ...), and a CLINCH HARDWARE table lists the count, part number, description, hole and which face it is pressed into.
- The model is checked against the maker's limits: hole size, thinnest sheet, and how close a hole may be to an edge.
- No sizes are stored or guessed. Each number must be read from the maker's data sheet, and the drawing stops if one is missing.

## 2026-12-23: Sheet metal parts unfold by themselves

- A sheet metal drawing no longer needs a hand-made flat pattern or bend list. The blank, its holes, every bend line and the bend table are worked out from the formed model.
- Bend reliefs, hole spacing and flange lengths are now checked on the formed model itself, so a missing relief is caught even when nobody made a flat pattern.
- If a part can't be unfolded safely (a sharp corner instead of a bend, an emboss, a stud fused to the sheet, a tube), it says why and asks for a flat pattern instead of guessing. A flat pattern you supply is still used as it is, and is now compared with the model: a different size, hole, bend or relief gives a warning.
- A bend at an angle gets both of its ends dimensioned on the flat, and the cut edge of a slanted flange is no longer called out as a chamfer.

## 2026-12-23: Drawings check more of your drafting rules by themselves

- Every part drawing is now tested for things only a person could spot before: a dimension line that cuts across the view, a dimension on the far side of its feature, a leader that points at nothing or at the wrong size, the same size given twice, a slot with no width or location, two sizes too close to tell apart, and text sitting on the part. Each one is listed with the fix, and the agent clears the list before you see the drawing. Nothing stops a drawing from being made.
- Inside and outside corner radii of the same size now print as two separate callouts.
- Edge-break and deburr wording is now left off assembly and weldment notes and step notes too, the same as on part drawings. The rest of the note stays.
- Stainless steel is the default for every screw, nut and washer. A drawing with another finish gets a warning unless you asked for that finish.
- Nothing to do on a PC.

## 2026-12-23: FreeCAD stays at 1.1.4, and setup keeps no old simulation copies

- FreeCAD 26.3 was tried on a separate copy. Its meshing program does not start on Windows (a known FreeCAD bug), so strength checks inside FreeCAD would fail. Setup keeps installing 1.1.4 until FreeCAD fixes it.
- The FreeCAD check now meshes and solves a small steel beam. The old check only looked whether FreeCAD's strength tools load, and 26.3 passed that.
- When the simulation environment is on an old Python, setup used to move it aside and leave about 2 GB behind. Now it deletes the one it made itself and builds it again. One it did not make is never touched: setup stops and tells you which folder it is.
- Setup can unpack FreeCAD when it is started from Git Bash too.
- PC setup re-runs by itself once on each PC.

## 2026-12-23: Background jobs open no terminal windows

- Refreshing the Cursor copy in the background and running a long CAD job no longer put a terminal window on your screen. The jobs run the same as before; a long job's progress is still in its log file.
- Nothing to do on a PC.

## 2026-12-23: Tests use Chrome, never Edge, in one window

- When a session tests a page on your PC, it now opens Chrome with a throwaway profile, never Edge. If nobody needs to look, there is no window at all.
- Every try of the same test stays in one window instead of opening a new one each time.
- If a PC has no Chrome, the session tells you and opens nothing. A program that opens Edge by itself still gets its leftover window closed.
- Nothing to do on a PC, if Chrome is installed.

## 2026-12-23: SIZE box prints just B

- Sheet 1's SIZE box now shows B at the standard size, the same as sheets 2 and later. It used to show B (11x17), which was longer than its box and printed smaller than its neighbours.

## 2026-12-23: Title block text wraps or shrinks only when it is too long

- Every title block box, and the strip on sheets 2 and later, prints its text in one font at one standard size on every drawing template. Everyday values such as AS SHOWN, the date and inches used to print a hair smaller than their neighbours; now they match.
- Text changes if and only if it is too long for its box. It then wraps to two lines under the box's label or shrinks on one line, whichever prints larger. A long company name on the strip now wraps instead of shrinking to tiny print.
- A box never moves or changes size with its text. Tests hold that for the title block and the strip.
- The strip's SCALE box is 27 mm and its UNITS box 18 mm (5 mm taken from the part number box), so the everyday values fit at the standard size.
- A long description no longer drops to a smaller size at 38 characters; it changes only when it does not fit.

## 2026-12-23: Tests close the windows they opened

- When a session tests something on your PC, it now has to close the windows, tabs and terminals that test opened before it finishes, unless you still need them. If it forgets, the plugin closes the ones it can prove are the test's.
- Your own windows, other sessions' windows and your browser itself are never closed. A window it can't tie to a test is only listed for the agent to check.
- Tests started on your PC from a cloud chat now run through a small helper that closes everything they opened, with a time limit.
- Nothing to do on a PC.

## 2026-12-23: Cursor cloud, web and phone chats can use the plugin

- Those chats run on Cursor's machines and never load the plugin copy on your PC. INSTALL.md now has a short text to paste once into Cursor's User Rules. It tells the chat to read handbuilt-cad from GitHub.
- Chats on a Cursor worker on your PC do load the copy, if the worker was started on Cursor CLI 2026.11.19 or later (run `agent update`, then restart the worker). Those chats could not keep the copy current, so Claude Code now refreshes it too when a session starts.
- The CAD tools still need your PC, so those chats can read the rules and skills but not run the checks.
- To do: paste that text once, only if you use Cursor on the web or phone.

## 2026-12-23: Release a bent part with problems you accept by name

- A bent part that breaks a shape limit on purpose (a hole near a bend or an edge, a short flange, a narrow bend relief) can now get a release drawing once you accept each problem by name. Before, the only ways on were a draft or an override, and neither is a release drawing.
- Each accepted problem prints on the flat pattern sheet under `ACCEPTED AS DESIGNED`, with a number at its spot, your initials and the date. Your reason is kept in the drawing's check report.
- Any problem you did not accept still stops the drawing. If the part changes and an accepted problem gets a new size or place, it stops again until you accept the new one.
- A wrong bend angle, or a blank that does not fit its sheet or bar, cannot be accepted.
- Bend relief problems now print the relief's own size: how wide it is and how far it runs past the bend zone.
- Fixed: distances to a sharp corner of the blank could read up to .05 mm too long. They are now exact, so a hole right at its limit may be flagged where it was not before.
- Nothing to do on a PC.

## 2026-12-23: Clearer model problems on bent parts with saw slits

- When a narrow slit sits beside a bend, the drawing now says so and gives the slit's width: "slit at B1 top end is too narrow for a bend relief (0.50 wide)". Before, it said there was no bend relief at all and told you to add one.
- A hole too close to the inside corner of a slit or notch now says that, instead of "edge".
- Limits print in full on metric drawings: 6.00 and 4.00, where rounding used to show 5.99 and 3.99.
- A draft with many model problems now fits its flat pattern sheet: the list moves beside the notes when it is long. Before, five problems ran off the bottom and stopped the draft. The number flags no longer print on top of each other or on a hole size.
- No limit changed. A part that failed these checks before still fails them.
- Nothing to do on a PC.

## 2026-12-23: Title block and strip text stays inside its box

- Fixed: on sheets 2 and later, `AS SHOWN` ran over both lines of the SCALE box in the bottom strip (install-step sheets of an assembly drawing). The engine was guessing text widths, and the guess ran up to 20% short on capital letters. It now reads the real character widths from the font, bold included, everywhere it sizes text.
- The strip's SCALE box is wider (24 mm, was 18), so `AS SHOWN` prints near the standard size. The room came from the first box of the strip.
- Every title block and strip value now keeps 1 mm clear of each side of its box, and the layout check fails the build when a value or a label leaves its box (`layout_overlaps`, hit `its own box`). Before, the check said nothing.
- Fixed: a long first line of a two-line MATERIAL (for example `3.00 x 15.00 COPPER C110 FLAT BAR`) printed over the word MATERIAL. The value now moves under the label and shrinks to fit, and the layout check fails on any value that prints over its own label (hit `its own label`).
- Nothing to do on a PC. Regenerate a drawing to get the fix.

## 2026-12-22: Drawings for parts bent from flat bar, copper included

- A part bent from flat bar (a copper busbar, for example) now gets the same drawing as bent sheet metal: the formed part on sheet 1, then the FLAT PATTERN sheet with bend lines, bend table and hole sizes. Before, copper stopped the drawing, and there was no answer for a blank that is sawn and drilled.
- The bar's thickness and width come from the model. Nothing is checked against sheet sizes, and the material box reads, for example, `3.00 x 15.00 COPPER C110` / `FLAT BAR, UNS C11000, ASTM B187`. No stock tolerance is printed, because none has been read from the copper standard.
- Copper has no built-in bend values: the inside radius and the K factor (where the metal neither stretches nor shrinks in a bend) must come from the model, and the drawing stops and says so when they are missing.
- "Sawn and drilled" and "machined" are now answers to how a blank is cut, and "sawn" is an answer to how a part is made. They use the machined tolerance rows; no tolerance value changed.
- Fixed: a part whose top or right edge ends in a rounded corner could print its overall size a few hundredths short (39.96 on a 40 mm part). It now prints the real size.
- Fixed: a hole size on the flat pattern no longer sits on top of a bend line.
- Nothing to do on a PC.

## 2026-12-22: Balloon and note leaders all end in a small filled arrowhead

- Item number balloons on assembly drawings, label sheets, install-step sheets and weldment drawings now point at their part with a small closed filled arrowhead. Before, they ended in a tiny dot.
- Wire labels and the numbered model-problem flags on sheet metal drawings get the same arrowhead (before: a dot, or no end mark at all).
- Notes, hole, radius, diameter, chamfer and fillet callouts, note flags and weld symbol arrows already had arrowheads; they now all use the same size as the dimension arrows, so every arrowhead on a drawing matches.
- Dimension lines, section view arrows and the line from a detail circle to its detail view are unchanged.
- Nothing to do on a PC. Drawings already approved keep their old look until their next issue (rule 7a).

## 2026-12-22: Notes keep everything but the edge work, and personal projects drop the company logo

- A part drawing note that mixes edge work with other steps now loses only the edge sentence. Before, the whole note went: FB-114's "SAW TO LENGTH, DRILL. DEBURR EVERY HOLE AND EDGE. DO NOT REMOVE THE TIN." printed nothing; now it prints "SAW TO LENGTH, DRILL. DO NOT REMOVE THE TIN."
- Steps joined by a comma or AND are split too, when the next words start a new instruction ("DEBURR AND PAINT BLACK" keeps "PAINT BLACK"). Sizes and "TYP." stay with the edge step they belong to.
- The drawing's check report now lists every note that lost part of itself, with what was left off and what was kept, so it is not only a line in the log.
- A project can be marked once as the owner's personal project with a small settings file in that project's repo. Its drawings then show no Spark Robotic logo or name: a blank company box, or this PC's personal name and logo if those are set. A customer named on a drawing still wins.
- Nothing to do on a PC. To mark a personal project, its repo gets the settings file in its own pull request.

## 2026-12-23: Install guide and wiki pages brought up to date

- The front page is shorter: the PC setup details and the five-step Cursor fallback now live only in the install guide, with a link from the front page, so the two pages can no longer disagree. The install guide no longer repeats its Cursor steps twice.
- The wiki pages no longer describe this repo as a collection of parts, no longer list setup switches that do not exist, and point to the right place for the electrical rules. Links to a "3 steps" section that had moved now open the Install page.
- The wiki and How-To page now say the right command to check what is installed, the right Python versions and pinned-package files, and that part build scripts and run outputs live in the project repo and the parts home, not here.
- Nothing to do on a PC.

## 2026-12-22: Cursor sessions get the CAD rules pointer and the setup check

- In Cursor, a new chat is now pointed at the CAD and drawing rules, the same way a Claude Code chat is. Before, Cursor chats got no pointer at all.
- Cursor is also told when this PC's CAD setup is behind the plugin, and when a repo's copy of the drawing template is behind HB.
- The Cursor copy of the plugin now carries the rule files those notices read (the CAD rules, the drawing rules, the template log, the setup id). It still does not carry the tools or the drawing engine.
- Nothing to do on a PC: the Cursor copy picks this up by itself at the next Cursor start. Setup does not re-run.

## 2026-12-22: Every tolerance row is read from a standard, and locked

- Every row of every tolerance block is now a value from a general-tolerance standard's own table (DRAWING-RULES 58): ISO 2768-m for assemblies, machining, router, laser, punch and PCB; ISO 2768-c for waterjet, press brake, MJF / SLS / SLA, machined plastic or wood and thick metal cuts; ISO 2768-v for FDM and plasma; ISO 13920-B for weldments. The mm block prints the standard's values, the inch block prints them converted.
- Each process takes the general, looser class, with room for process variation. A tighter tolerance goes beside its dimension.
- New values, inch `.X / .XX / .XXX` (mm `X / X.X / X.XX`): ISO 2768-m `±.1 / ±.01 / ±.008` (`±2 / ±0.3 / ±0.20`); ISO 2768-c `±.2 / ±.03 / ±.020` (`±4 / ±0.8 / ±0.50`); ISO 2768-v `±.3 / ±.06 / ±.039` (`±8 / ±1.5 / ±1.00`); ISO 13920-B `±.2 / ±.08 / ±.039` (`±6 / ±2.0 / ±1.00`).
- The values are locked: a test fails on any changed value unless its standard changes with it.
- The harness block and the laser-engraving line keep their shop values; no readable standard was found for them, and the rules now say so.

## 2026-12-22: Repos that copy the drawing template are told when HB changes it

- HB's drawing template now has a version number, and a short list says what changed in each version.
- A repo that keeps its own copy of the template (SR Drawing in sr-tools) is told at the start of every chat when HB's template is newer than its copy, with the list of changes since. Its agent brings the copy up to date through that repo's own pull request, without asking you, and is reminded every chat until it does.
- sr-tools switches this on by itself in its next chat. Nothing is said in repos without a copy, or when other parts of HB change.

## 2026-12-22: The `.X ±.1` row names its real basis

- DRAWING-RULES 58 said the `.X ±.1` row came from "the owner's own block". That block was the toolkit's original default, not something the owner wrote. The row now names what it rounds to: ISO 2768-v, 120-400 mm (±2.5 mm = ±.098 in). No tolerance value changed.
- DRAWING-RULES 58 now says the block is the loose, general tolerance: a tighter one is written beside the dimension that needs it, never in the block.

## 2026-12-22: Tolerance rows: matching decimals, equal inch and mm, real basis

- A row's tolerance now always has the same number of decimals as the row: `.XX ±.01`, `.XXX ±.005`, `X.X ±0.3`, `X.XX ±0.13`. No two rows in a block share a value.
- The mm block is now the inch block converted, row for row: `X` / `X.X` / `X.XX` match `.X` / `.XX` / `.XXX`.
- Every value rounds to a real standard or a published shop number (DRAWING-RULES 58, last column). Changed values: press brake `.XX ±.03`, FDM `.XX ±.03`, plasma `.XX ±.04`, weldment `.XX ±.08` / `.XXX ±.040` (ISO 13920-B).

## 2026-12-22: No captions under standard assembly views, and a check for missing sizes

- Assembly sheets no longer print "FRONT / TOP / RIGHT VIEWS SCALE", "TRIMETRIC VIEW" or "EXPLODED VIEW" under the views. The sheet scale is in the title block; a scale is printed under a view only when it differs. Section and detail labels stay.
- The build now warns when a drawn step on an ordinate part drawing has no size (for example a base plate's thickness), and lists each one in the check report under `sizes_missing`.

## 2026-12-22: No edge notes, radius on a drawn corner, one dimension method, 2-place inches, BOM on the title block

- Edge-break and deburr notes are never added. A note like "BREAK SHARP EDGES" or "DEBURR ALL HOLES" is left off the drawing and listed in the check report. Modeled chamfers get their own callout (`4X .04 X 45°`) in the view that faces them; only when the user says they are a "break all edges" callout does one note in their words replace those callouts. Nothing that is not modeled is annotated.
- A radius callout now points at a rounded corner that is really drawn in that view. A corner covered by another feature (the bracket's base corners under its upright) is skipped; a radius with no drawn corner gets no leader and is listed in the check report.
- A drawing that uses ordinate dimensions uses only ordinates: the overall sizes and any typed linear dimension become ordinate lines. Horizontal ordinates now run along the bottom of the view, sharing the 0,0 corner with the vertical ones.
- Inch part and assembly drawings print 2 places (.XX). Holes marked as tight fits (`tight_holes`) print their size and locations to 3 places. Sheet metal and weldments keep 3.
- The assembly BOM sits on top of the title block and grows upward, item 1 at the bottom, so the rev log (top right) and the BOM each have room to grow.

## 2026-12-22: Cleaner dimensions, balloons off the first 3D view, DATE last, projection box under the tolerances

- Every dimension's value now sits in the middle of its line, with the line broken just around the text (a tolerance under the value counts as part of the text). A value too long for its dimension sits just past the end, with the arrows outside.
- Extension lines start 1 mm from the real edge they measure (not from the corner of the view's box) and stop 1 mm past the arrow. Ordinate lines use the same 1 mm gap.
- Overall dimensions try both sides of a view and take the side where the extension lines stay out of the part: a part with a wide top and a narrow base gets its width above. One that crosses a line on every side is listed in the check report.
- Assemblies: the first (assembled) 3D view gets no balloons when another view can show the part. Parts are ballooned on the exploded view or install steps first, then on a front, top or right view, and only what is left goes on the assembled view. A hand-set balloon list in the spec still wins.
- Title block bottom row now reads SCALE, UNITS, SIZE, SHEET, DRAWN BY, APPROVED BY, DATE, with the same widths as SR Drawing. SOURCE runs the full width.
- The projection symbol and 3RD ANGLE (or 1ST ANGLE) moved to an 8 mm box across the bottom of the tolerance block, at the normal value size. The tolerance text keeps above it.

## 2026-12-22: One simple tolerance block for every process

- Every drawing's tolerance block now looks like the one you liked: `TOLERANCES:`, `.X` / `.XX` / `.XXX` rows (mm: `X.X` / `X.XX`), `ANGLES ±1°`, `INTERPRET PER ASME Y14.5-2018`. No ISO 2768 or ISO 13920 tables, and no angles in minutes.
- Each process has its own values (DRAWING-RULES 58): machined metal, router, laser, punch and assemblies `±.1 / ±.01 / ±.005`; waterjet, MJF/SLS/SLA and machined plastic or wood `±.1 / ±.02 / ±.010`; press brake `.XXX ±.015`; FDM `±.020`; plasma `±.03 / ±.030`; weldments `±.1 / ±.06 / ±.030`; PCB `.XXX ±.008`.
- A part made by more than one process gets one block where each row takes the loosest value, so a laser-cut and bent part gets the press brake rows. The special "cut only, no bend rows" sheet metal block is gone.
- Harness blocks are three lines. Every block is 7 lines or fewer, so it fits the smaller space above the new 3RD ANGLE box.

## 2026-12-22: One rule for a crowded rev log

- The drawing rules no longer say a rev log that overlaps a view only gets a warning. Rule 13 now matches rule 13a and the engine: any overlap with the title block, tolerance block, rev log or border fails the build. The engine already worked this way; only the rule text changed.

## 2026-12-22: Your company logo is locked on your own designs

- A design is yours unless its spec names a `customer`. Your designs always show this PC's company name and logo (set in local.toml), on sheet 1 and every later sheet. A different company or logo typed in a spec no longer wins: it is ignored and the drawing's check report says so.
- If this PC has no logo set, the company name prints and the check report says "logo not set on this PC".
- A customer's design (`customer: ACME`) shows the customer's name, or their logo when the spec gives one, never yours.
- A blank company box is now `customer: False`. The old `company: False` in a spec is ignored on your own designs.

## 2026-12-22: A tolerance block for every process

- Drawings now pick the tolerance block from how the part is made: milling (3- to 5-axis), turning, CNC router, plasma, fiber laser, CO2 laser, waterjet, punch, press brake, hand welding, FDM, MJF, SLS, SLA, PCB and cable harness, with laser engraving adding one line for where marks go. Assemblies and anything that fits nothing get the general block.
- FDM prints get ±0.5% of size (never under ±.020 in), because the old printed block was tighter than FDM can hold on small features. MJF, SLS and SLA keep ISO 2768-c.
- Machined plastic and wood parts get the coarser ISO 2768-c block; machined metal parts keep the same block as before.
- New blocks: PCB (board outline, hole size, thickness) and harness (wire length never short, plus breakout and label positions; nothing else).

## 2026-12-22: Optional OpenFOAM and Elmer in CAD setup

- CAD setup can now also install OpenFOAM (air and fluid flow) and Elmer (heat and multiphysics) in WSL. It is off unless you ask for it, because it adds about 3 GB and Elmer takes about 15 minutes to build.
- The setup notes no longer claim the simulation part installs these two; it never did.
- Setup and the plugin installers no longer warn that handbuilt-cad is not added on claude.ai when the claude.ai copy is already on the PC. They only looked for the old command-line entry, which the cleanup part removes.

## 2026-12-22: No false countersinks, tighter "cut only" notes

- A plain hole through a boss with an outside chamfer no longer gets a countersink callout. Only a cone that faces into the hole counts as a countersink.
- Real countersinks print their true size and angle again. Before, a countersink whose cone opened the other way in the model printed as `⌵ ⌀0.0 X -90°` (seen on build123d's own countersink holes).
- A process note that cuts and also machines, or cuts a tube, now gets the machined tolerance block, not the flat "cut only" block: `LASER CUT, CNC MACHINED`, `CNC MACHINED, LASER ENGRAVED`, `TUBE LASER CUT`. `PLASMA CUT, A36` and `CNC PLASMA CUT` still get the plasma row, and printing words still win. Rule: DRAWING-RULES 58.

## 2026-12-22: Long material names wrap

- A long material name in the title block now wraps to two readable lines instead of shrinking to tiny print on one line. For example, `HP 3D HR CB PA 12 (with HP Jet Fusion 580 Color 3D Printer)` printed about 1.4 mm high; it now prints on two lines at 2.2 mm, the same size as the two-line sheet metal material. Short names are unchanged.

## 2026-12-22: Asked how a part is made before its first drawing

- Before a part's first drawing, you are asked how it is made: machined, 3D printed, cut only, cut and bent, or cut, bent and welded. Your answer picks the drawing template and the tolerance block, and it is saved with the part, so you are not asked again.
- If the answer and the drawing don't fit (a cut-and-bent part drawn without its flat pattern, or a welded part drawn as a single part), the build stops and names the right template.
- Assemblies are never asked. They always get the same generic tolerance block, because they mix part types; a tolerance block typed into an assembly's spec is no longer used. Parts whose process has no block of its own get that generic block too.
- Rule: DRAWING-RULES 58a.

## 2026-12-22: CAD setup installs FreeCAD and WSL, and offers Fusion

- CAD setup now installs FreeCAD for you when the PC has none (no admin needed), or uses the one already there, and tells Claude where it is. PCs set up earlier get it on their next automatic setup update.
- When WSL with Ubuntu is missing, setup installs it: Windows asks once for permission, Ubuntu asks for a Linux user name and password, and after a restart you double-click the setup shortcut to finish.
- When Autodesk Fusion is missing, setup asks whether to install it. It is never installed without a yes.
- Setup lists other CAD programs it finds (such as SolidWorks) and lets you type in more. Claude is told about them at the start of each session, so it knows what it might use.
- The **handbuilt-cad setup** shortcut is now always put on the Desktop.

## 2026-12-22: Features named by their shape

- Part drawings name each slot, hole or notch by its own shape (SLOT, NOTCH, POCKET, HOOK, SADDLE, TROUGH, TAB, LAND, RECESS, HOLE GROUP), never by the wire or part that goes in it (no COIL, WIRE, LUG, CABLE, RELAY, FUSE, GND and so on). Two of a kind are told apart by size or place (LONG / SHORT, END A / END B).
- Notes name only the part on the drawing: no other bar or mating part, faces named by place (TOP AND BOTTOM FACES) rather than use (CONTACT FACES), and never "check by fitting the mating part".
- An ordinate label sits beside its own feature, not on a line run across the part, and a size shown on one view is not repeated on another.
- The drawing build now warns when a label or note on a part sheet uses one of those banned words. It is a warning, not a failed build, and the word list can be changed per drawing or per repo.
- Rules: DRAWING-RULES 105-107 (from the owner's review of the FB-109 cover drawing).

## 2026-12-22: CAD setup updates itself

- When a PC's CAD setup falls behind the plugin, the agent now re-runs it right away with the same parts as last time and tells you in one line, instead of asking first. A PC that never had the CAD setup is still never set up this way, and the small laptop stays blocked.

## 2026-12-22: Drawing rules that were not followed

- Redlines are only for proposed changes now. A redline is the old drawing with light red-pen marks on just the items that would change (struck text, a ring, a short note with an arrow), never round whole views and never on the title block. After a change is made you get only the complete new PDF: no redline and no separate sheet images.
- A model change can no longer slip out without a new letter. Before a drawing is issued, its model is compared face by face with the last filed version; a moved notch, a deeper slot or a changed label shows up even when the weight is the same.
- Hole tables have a SIZE column with each hole's full callout (diameter or slot, depth or THRU, thread), not just its location.
- Part drawings are now checked for notes or text running off the sheet or onto the title block, like assembly drawings already were; the build stops on a hit.
- A detail view that has to print at a smaller scale than asked now says so instead of shrinking quietly.
- Questions about a model come with a picture of the real model, not a sketch.
- An approved drawing keeps its old template until its next issue; nobody reissues it just because the template changed, unless you ask.
- Smaller fixes: a clear message for a skipped revision letter (after K comes M), long hole table titles shrink to fit, a typo in the section rule.
- The plugin update line in chat now shows one plain item plus "(+N more)", with no repeats, and one line per update.

## 2026-12-22: Revision triangles out of tables, false hidden lines, blank company box

- Revision triangles never land inside a table any more. The whole BOM (and cut list, hole, bend and weld tables) counts as solid, empty cells too. A BOM-row triangle goes in the margin beside its own row, several side by side. If one ever ends up inside a table, the build fails (`rev_marks_in_table` in the checks file). Rule: DRAWING-RULES 33.
- A hidden edge that lines up exactly with a visible edge in front of it is no longer drawn as a solid line. After hidden-line removal, every visible line is checked with exact ray casts: a line that runs across a face nearer the viewer is dropped. Seen on the custom-pdm enclosure top view (an input-board edge under a lid slot).
- `company: False` leaves the title-block company box blank. Empty or missing still prints the neutral COMPANY. Rule: DRAWING-RULES 43.

## 2026-12-22: Weld table

- A weldment drawing can carry a weld table. Each weld gets a number (W1, W2 ...) boxed at the end of its symbol; identical welds share one number and one row, and the quantities add up. The table lists type, side, size, length, quantity, process, groove angle and root gap.
- Groove angle and root gap are in the table only for now. Drawing them on the symbol, plus convex/concave contours, staggered welds and rarer weld types, waits until the exact ISO 2553 text is at hand.
- Rule: DRAWING-RULES 103.

## 2026-12-22: Assembly size views can move to the parts-list sheet

- New assembly option `ortho_sheet: 'bom'`. When the parts list (BOM) runs onto a second sheet, the front / top / right views with their overall sizes move there, beside the list, drawn as large as fit. Sheet 1 then shows only the trimetric views, with more room. The default (`'main'`) is unchanged. If the whole BOM fits on sheet 1, the views stay there and a warning says so. The layout-overlap check still runs. Rule: DRAWING-RULES 13c.

## 2026-12-22: One tolerance block per part type

- DRAWING-RULES 58 now holds one table: which tolerance block each part type gets (machined or assembly, 3D printed, sheet metal, weldment, units not read). Rules 43, 77 and 92 point to it. A spec `tol` still wins.
- A 3D printed part is found from its process note: MJF, multi jet, FFF, FDM, SLS, SLA, 3D print / printed / printing, PA12 (also PA 12, PA-12) or printed, as whole words in any case. Before, only the exact word `printed` worked, so `PROCESS: MJF, PA12` got the tighter machined block.
- Flat parts that are only cut (process note says laser, plasma, waterjet or punch) get the sheet metal block without its bend rows: the cut row for how they were cut. A plasma-cut plate now shows ±.030 instead of the machined ±.005.
- Sheet metal and weldment blocks with no units read now say `UNITS NOT SET: SEE MODEL` and print no length rows, instead of guessing inches.

## 2026-12-21: Inch tolerance block for 3D printed parts

- Inch drawings of 3D printed parts now get their own tolerance block: ISO 2768-c (the coarse general-tolerance class), its rows converted to inches. Before, they got the machined .X/.XX/.XXX block. Metric printed parts already used ISO 2768-c. Rules: DRAWING-RULES 43, 58.

## 2026-12-21: Smaller center marks, plus three template gaps closed

- Center marks are now a small plain cross inside each hole or arc (thin solid lines, arms 0.6 x the radius and 2.5 mm at most). They never reach the circle and no longer stretch past it, so views are less cluttered. Bolt circle centerlines are unchanged.
- Tangent edges can no longer be turned off for one view; they show in every mode except Shaded.
- Weldment drawings can be first angle too.
- The inch weldment tolerance block prints all five rows (the 39.37-78.74 in, ±.16 row was missing).
- Rules: DRAWING-RULES 15, 16a, 46, 92.

## 2026-12-21: One drawing template (HB is the master)

- Units come from the model now, never assumed: the STEP file's length unit, or `model_units` (the unit the model was designed in, e.g. Fusion's design unit or an inch part built with build123d). A model whose unit can't be read gets a blank UNITS box and a warning. A spec `units` that disagrees with the model only warns.
- Title block: the top row is the company across the whole block (logo picture or company name, no project name, on sheet 1 and the later-sheet strip). TITLE is now DESCRIPTION and never repeats the part number.
- Every view has a display mode, as in SOLIDWORKS: hidden lines removed (default), hidden lines visible, wireframe, shaded with edges, shaded. Tangent edges show dashed in every view (thinner, shorter dashes than hidden lines); seams and mesh lines never.
- BOM columns: ITEM, QTY, PART NUMBER, DESCRIPTION, MFR P/N, MATERIAL / FINISH.
- Numbered note flags (flag pentagon with a leader to the feature, number from that sheet's notes).
- First-angle projection on request (top view below the front, right view to its left, `1ST ANGLE` symbol); third angle stays the default.
- A part in sparkCAD takes its sparkCAD approval date as the rev log date (release and approval are one event).
- Rules: DRAWING-RULES 12a, 14, 16, 43, 46, 98, 101, 102; CAD-RULES 5.

## 2026-12-21: More room for views on sheets 2 and later

- Sheet 1 is unchanged. Every later sheet now has one thin 10 mm strip at the bottom right in place of the full title block and tolerance block: drawing number, rev, project, size, scale, units, sheet, and "tolerances + notes: see sheet 1". That is the minimum ASME Y14.1 asks for on continuation sheets.
- Views, labels, install steps and BOM rows on later sheets use the freed room (about 42 mm more height). Rule: DRAWING-RULES 98.

## 2026-12-21: Sheet metal and weldment drawings

- Sheet metal parts: ask for the gauge (or let the agent pick it), standard stock only. Mild steel is the default; 5052-H32 aluminum is the other choice. The title block MATERIAL reads like `16 GA (.060 ±.0045) STEEL` / `HR, ASTM A1011 CS TYPE B`.
- Bent parts get a sheet metal tolerance block (cut ±.005, bend to feature ±.015, 3+ bends ±.030, angles ±1°), one standard inside radius per gauge, and a FLAT PATTERN sheet. The flat pattern has ordinates from 0,0, B1/B2 bend lines (phantom on inch sheets, thin solid on metric sheets), a bend table, a grain arrow and relief details. The drawing check report flags holes too near a bend or edge, short flanges, and blanks too big for a standard sheet.
- Weldments get ISO 2553 system B weld symbols (fillet sizes as leg z on inch sheets), a weld symbol key, a cut list and ISO 13920-BF tolerances.
- Gauge and material are read from the model when you draw an existing part. You are only asked when the thickness could be two gauges, is not a standard size (confirm it or fix the model), or no material or cutting method is set; the choices come as a pick list.
- Hot rolled mild steel is the default. Bend tables also cover cold rolled, galvanized, 304 stainless, 5052-H32 and 6061-T6 (flagged on bends).
- The tolerance block follows the cutting method: laser or punch ±.005, waterjet ±.010, plasma ±.030 (shop values; no standard is named for them).
- Every thickness tolerance in the gauge tables was checked against the material standard's own table (ASTM A568, A924, A480, ANSI H35.2) and several were corrected. Weldment ISO 13920 values were confirmed.
- Bend angles come from the model. The bend note says `ALL BENDS 90°` only when every bend really is 90°; mixed angles point to the bend table.
- A model you made that fails the sheet metal checks (missing or narrow bend reliefs, holes or flanges past the limits, a bend angle outside 0-180°, a nonstandard bend radius, a blank too big for a standard sheet) is never fixed by the drawing. You get the list of what to change and a choice: fix the model first, a **draft** drawing (stamped DRAFT - NOT FOR FABRICATION, problems numbered on the flat pattern), or an **override** drawn as modeled with no tolerance block and no standards named.
- The engine now checks bend reliefs itself.
- No checks tied to one shop's press-brake tooling: the minimum flange is a plain 4t, a model's own bend radius is drawn as modeled (not flagged), and the "limits checked on a V-die" note is gone.
- You can type your own notes and references into any generated notes block, and reword or drop a generated note; the engine keeps your typing on every redraw.
- Sample: `examples/sheetmetal/make_sample.py`. Rules: DRAWING-RULES 74-97, 99 and 100.

## 2026-12-19: Plugin updates are announced in the chat

- When the plugin updates while a chat is open, the agent ends its next reply with one plain line: `HB updated from <old> to <new>: <what changed>`. Once per change; nothing on an unchanged version. Works in Claude Code (desktop and cloud) and at the next chat start in Cursor.
- cnc-part-check no longer asks you to fill in a setting file; the agent finds the value or asks you for it.

## 2026-12-18: PC setup with no clone, every part optional

- Windows PC setup runs straight from the plugin copy (ask Claude to set up this PC for CAD, skill `cad-setup`) or from a one-line download (INSTALL.md). No clone needed. It moves itself into `%LOCALAPPDATA%\handbuilt-cad\package` and can add a **handbuilt-cad setup** Desktop shortcut.
- Every part is optional: venv, models, wsl, sim, cursor, shortcut, cleanup. A menu, or `-Pieces` / `-Skip`. `-WhatIf` is a dry run.
- claude.ai sync is the only plugin channel; part `cleanup` removes the old command-line copy where the claude.ai copy is already there.
- Setup refuses on a PC marked `%LOCALAPPDATA%\handbuilt-cad-no-install`, and a first setup with under 20 GB free.

## 2026-12-16: standard general tolerances, file-name-only SOURCE, part drawings allowed

- Metric drawings now say `GENERAL TOLERANCES ISO 2768-m` (machined parts and assemblies) or `ISO 2768-c` (printed parts, spec `process: 'printed'`) instead of mm decimal rows. Inch drawings keep `.X ±.1`, `.XX ±.01`, `.XXX ±.005`, angles ±1°. No surface-finish line.
- A spec `tol` that names other units than the sheet's now stops the build with `TolUnitsMismatch` instead of printing a wrong block.
- The SOURCE box shows only the model file name and extension. Folders are dropped; other text stops the build with `BadSource`. Part drawings fill it from their `file` when `source` is empty.
- CAD-RULES.md rule 26: machined and printed parts get their own part drawing as well as the assembly package. DRAWING-RULES 40 and 43.

## 2026-12-15: drawings are in inches by default, new title block

- New drawings are in inches. The UNITS box reads `inches` and the note starts `DIMENSIONS ARE IN INCHES`; every printed length is converted from the model's mm (3 decimals, no leading zero, e.g. `.250`). Set `units: 'mm'` in a spec for a metric drawing; it still says mm.
- Tolerance rows match their decimals: `.X ±.1`, `.XX ±.01`, `.XXX ±.005` (in) or `X.X ±0.2`, `X.XX ±0.05`, `X.XXX ±0.005` (mm). No whole-number row, angles ±1°, no surface-finish line. Metric values now print at least one decimal (`50.0`) so each falls in a row.
- `DRAWN` is now `DRAWN BY`. One standard value size in the title block, the source file name smaller, the part number always bold. DRAWING-RULES 43.

## 2026-12-15: drawings fail on missing old rev triangles and wrong rev-log dates

- With old triangles kept (the default), every full letter in the rev log after Rev A (and after `rev_marks_exempt_through`) now needs at least one triangle. A missing one, or a missing triangle for the drawing's own letter, used to print a warning; now `<pdf>.checks.json` lists it under `rev_marks_missing`, says `ok: false`, and the build stops with `RevRecordError`.
- Rev-log dates come from each letter's release record: the version folder's `SUMMARY.md` (or a `RELEASES.json` manifest beside the rev log). `revs.add_release` uses that date and refuses a typed date, or an older row, that differs. The drawing build lists every wrong date under `revlog_date_problems` and fails the same way.

## 2026-12-15: report plugin problems, don't fix them

- New CAD-RULES.md section "Problems with the handbuilt-cad plugin: report, don't fix": an agent using the plugin in another repo that finds a problem gives you a short paste-ready block for the "HB and WS Plugins" project instead of changing or pushing the plugin. The session hook repeats the rule in one line. `toolkit-patch-handoff` starts only when you ask for toolkit work.

## 2026-12-14: Claude Code skips the slash-command wrappers

- Claude Code no longer loads `commands/`: `.claude-plugin/plugin.json` sets `"commands": []`. There the wrapper had replaced the skill of the same name, so `/handbuilt-cad:<skill>` (and Claude picking a skill on its own) got only "Read and follow skills/<name>/SKILL.md" with no folder path. Each skill now loads in full again, once. Cursor is unchanged.

## 2026-12-14: slash commands

- New `commands/` folder: one `/` command per skill (`/cad-drawing`, `/cnc-part-check`, ...). Each one just points at its skill, so Cursor shows the skills in its `/` menu. Re-run install-plugins to get them in the Cursor copy; claude.ai picks them up on sync.

## 2026-12-14: SR CADLib joins handbuilt-cad

- The SR CADLib Fusion scripting helper (was the separate sr-cadlib repo) now lives in `fusion/sr-cadlib/` with its full history. Agents load it inside Fusion from the handbuilt-cad clone; import name `sr_cadlib` is unchanged. Its tests run with the repo's tests. No license or copyright line, same as the rest of this repo.

## 2026-12-14: setup marker and cad-doctor

- `SETUP-ID` (plugin) is compared with the stamp setup writes on this PC. A session-start check tells the agent when setup is behind, so it asks you and re-runs setup; it never installs by itself and stays silent on a machine where setup never ran. New skill `cad-doctor` (`scripts/doctor.py`) shows the plugin and PC-setup status in one table.

## 2026-12-10: cnc-part-check runs on Sonnet

- `cnc-part-check` frontmatter sets `model: sonnet` and `effort: medium` to cut its usage. Per the Claude Code docs, the model applies when the skill is started with `/handbuilt-cad:cnc-part-check`; when Claude starts it on its own, the session keeps its model. Skill text is unchanged.

## 2026-12-09: job pack

- `tools/job_pack.py` builds one zip that shares a whole part or design with anyone: model, drawings, test data, rebuild scripts, README and hashed file list. It replaces the Fairsolid zip builder that was written for one outside agent.

## 2026-12-09: sweep old CAD working files

- `tools/cad_sweep.py` and the `cad-cleanup` skill list old run folders (parts home, Fairsolid runs) with size, age and a keep/delete reason, and delete only on `--apply` plus a typed yes. Failed runs stay for a retry until stale; scans, unpublished passed results, links and git repos are never touched (a git-ignored runs folder is fine). Knobs in `local.toml` `[cleanup]`.

## 2026-12-09: freeform patches are real B-spline surfaces

- Fairsolid stage 30 stores each freeform patch as a Bezier B-spline (same fit, same stiff default, same pass check) and writes every patch, trimmed to its outline, to `30_freeform.step` as smooth faces. A patch that cannot be trimmed is listed, never replaced by triangles. The surface builder, outlines and trimming moved to `fairsolid.surfaces`, shared with reference scan mode (stage 40).

## 2026-12-08: Fairsolid solids only, heatmap rule, fewer failed builds

- A failed Fairsolid build never becomes `"primary"`: it writes `FAILED.md`, keeps the rejected build (`50_rejected_attempt_NOT_A_PART.step`) and a labelled faceted fallback (`80_part_faceted_NOT_EDITABLE.step`, mesh in STEP). The agent picks per part. `--mesh-fallback` adds an STL on request.
- Stage 50 tries all three build directions when Z does not pass and keeps the best; the hole finder no longer drops holes that a rejected phantom took.
- Deviation heatmaps: check reports only, for scan- or mesh-made parts, colour scale fixed to the tolerance (Fairsolid AGENTS.md, `skills/scan-to-parametric`).

## 2026-12-04: show the proposal

- `AGENTS.md` rule 33: every proposed new part or configuration comes with renders (a few trimetric, isometric or other clear views, modeled first if needed), never only words; the SessionStart hook points at rules 1-33.

## 2026-12-04: weldments, tube stock, show the problem

- `AGENTS.md` rules 31 (weldments and tube stock) and 32 (render the problem area); rule 26 and drawing rule 40 name the weldment exception; `skills/cad-drawing` notes it; the SessionStart hook points at rules 1-32.

## 2026-12-02: update plugins after every merge

- `AGENTS.md` item 6 and toolkit-patch-handoff step 9: whoever merges pulls the local clone, updates the installed plugins on that computer and restarts Claude Code; every other computer with the plugin gets a `[BKLG]` "update plugins" line on the PR branch.


## 2026-12-02: multi-solid parts are only flagged

- `tools/checks/release_structure.py` reports a made part with more than one solid as a WARN line and exits 0 when nothing else fails. A part with no solid, an invalid solid, and every other check still fail. `check_release(folder, warnings)` collects the warnings.


## 2026-11-23: retire skill zip tooling

- Removed `scripts/pack-skill-zips.sh` / `.ps1`, `scripts/pack_skill_zips.py`, `scripts/stage-skill-zips.sh`, `.github/workflows/skill-zips.yml`, and committed `skills/*.zip`. Skills install from the handbuilt-cad plugin only. The pre-commit guard now blocks skill zips like any other archive.


## 2026-11-20: keep two assembly versions

- Per-part revs are dropped. A models job holds version folders `rev<LETTER>/`; existing job folder names are kept. `tools/rev.py <job> --prune` lists versions beyond the 2 latest, `--apply` deletes them; a folder with a 3D scan is never deleted.
- `tools/checks/release_structure.py` checks each version folder: AP242 STEP only, one solid per made part, assemblies reference existing `Parts/` STEPs (bought maker STEPs too), no unused parts, no scripts or scans, at most two versions.
- Drawings are assembly-only with a one-page printed parts list (DRAWING-RULES 40-41). Working files default to the parts home.

## 2026-11-20: per-part AP242 STEP

- Revs are per designed part in `<subject>_<MMDD>/<part>-rev<LETTER>`. Keep that part's newest letter and the one before it.
- The models folder is AP242 STEP only, one file per part rev, plus drawings and a short card. An assembly STEP references `Parts/*.stp`. No .f3d, scripts, runs, or scans (those stay in ~/cad-parts). `tools/step_release.py` writes the assembly. `tools/checks/release_structure.py` checks it.

## 2026-11-19: install-plugins copies the Cursor plugin

- `install-plugins.ps1`, `install-plugins.cmd`, and `install-plugins.sh` copy `.cursor-plugin` and `skills` to `~/.cursor/plugins/local/handbuilt-cad` and replace that copy each time you run them. They still open the claude.ai Plugins page and print the clicks only when you run them. They do not turn the plugin on, and they do not schedule anything.
- They do not copy skills into `~/.claude/skills` or `~/.cursor/skills`. Setup still does not copy skills onto the machine.
- The missing-plugin line is: handbuilt-cad plugin not added on claude.ai yet: add catalog `living-relation/handbuilt-cad` and turn on handbuilt-cad.

## 2026-11-19: claude.ai is the only Claude install route

- Chat, Cowork, and Claude Code use one route: on claude.ai, Customize, Plugins, add catalog `living-relation/handbuilt-cad` (name `handbuilt-cad-plugins`) and turn on handbuilt-cad. Turn Sync automatically on. Updates arrive automatically after merges to main. Check for updates in the catalog forces it sooner. The Cursor local copy still updates by re-running the install-plugins script. Where that switch sits is unverified until someone clicks through Customize.
- `install-plugins.ps1`, `install-plugins.cmd`, and `install-plugins.sh` open that page and print the clicks only when you run them. They do not add the plugin, schedule anything, or copy skills.
- Claude Code command-line plugin install is not an install choice. The sections "Plugin (Claude Code shell)" and "Claude Code session" are gone.
- Setup no longer takes a skill switch. It does not copy skills onto the machine.
- Cursor individual accounts: copy the plugin to `~/.cursor/plugins/local/handbuilt-cad`.
- `docs/TOOLS.md` says those outside tools are pinned outside this repo.

## 2026-11-19: four install routes

- `INSTALL.md` and `SETUP-PROMPT.txt` document the shortcut (`install.cmd`), single-line README commands, an agent prompt, and Plugins-menu clicks. README points at the plugin. The catalog file in this repo is `.claude-plugin/marketplace.json`, named `handbuilt-cad-plugins`.
- Setup still does not copy skills onto the machine. There is still no zip-upload popup.

## 2026-11-19: plugin is the only skill delivery path

- Skills reach Claude Chat, Cowork and Claude Code through the handbuilt-cad plugin; no zip upload. `setup.ps1` / `setup.sh` no longer link skills into `~/.claude/skills`; `-LinkSkills` / `--link-skills` opt in (and `setup.ps1 -LinkSkills` passes `--link-skills` to WSL). Existing links are left alone.
- The Windows skill-zip upload popup and `scripts/skill-upload-popup.ps1` are removed. `-NoPopup` / `-Quiet` are accepted and ignored. CI still builds `skills/<name>.zip`.


## 2026-11-15: thread callouts are actual depths; in-repo Xometry guide text

- 1.5×D is the minimum thread engagement (flag if under). The guide's ≤ 2×D shop note is quoted with its page cite; the project never flags deeper threads. `drawing/part.py` no longer invents or caps a thread depth. Blind taps are called out at the actual `thread_depth` (or flagged if missing). When the hole is deeper than the thread, both depths are called out (`M4x0.7-6H ↧6` and `⌀3.3 ↧8`). Through holes, plain or tapped, are `THRU` with no depth.
- In-repo source for the 38-page Xometry guide: `docs/references/xometry-design-guide-cnc-machining-2025-04-16.md` (text conversion for agents; the PDF stays in the models folder).


## 2026-11-14: CNC rules for agents, cnc_check 1.3× and wall floors

- `docs/CNC-MACHINING-RULES.md` rebuilt for agents: quick-lookup table, project rules, page cites, unverified marks, and a script/skill checker map. Source is Xometry "Design Guide: CNC Machining" (38 pp, 16 Apr 2025) plus Daniel's 2026-11-14 decisions. The PDF stays out of the repo (1 MB guard) and lives in the models folder `references/`.
- Inside corners: 1.3× the nearest standard tool radius, never an exact standard tool size. `tools/cnc_check.py` now flags both (the 2026-11-04 "documented only" clause is superseded). The sample bracket inside corner is 6.5 mm (1.3× its 5 mm tool).
- CNC walls under 0.030" (0.762 mm) metal or 0.060" (1.52 mm) plastic **fail**. `cnc_check.py` defaults to the metal floor; `--process printed` keeps the never-assumed structural-only rule. DRAWING-RULES 21, How-To-Use, the cnc-part-check skill and AGENTS.md agree.
- Edge breaks are never auto-applied. Default title-block line `BREAK SHARP EDGES 0.2-0.4` removed. If breaks are modeled, dimension them; if not, prompt only for cut-risk sharp edges and add a leader (`BREAK ALL EDGES, STD` or a given length) only after approval. Chamfer tools run only on explicit request; `edge_break.py` defaults to 45° chamfers.
- Tapped holes: 1.5× screw diameter, matching holes the same depth, flag over 2×D. `drawing/part.py` will not invent a thread callout past 2×D.
- Inserts stay in the assembly model; the shop STEP omits them. Title-block tolerances stay the project default; the Xometry table is the shop default if silent (not ISO 2768).


## 2026-10-29: setup links skills by default; Windows skill-zip upload popup
- Setup always links each CAD skill into `~/.claude/skills` (Windows junctions and WSL/Linux symlinks). Cursor reads that folder too, so skills are not also linked into `~/.cursor/skills`; old links this repo made there are removed (the link only). `-LinkSkills` / `--link-skills` stay as no-ops.
- At the end of a Windows install (`setup.ps1`, including double-click `install.cmd`) a separate popup reminds you to upload new or changed CAD skill zips in the Claude desktop app for each Claude account (Skills settings), lists the zip names (or skill folders if there are no zips), and offers to open that folder in Explorer. `-NoPopup` / `-Quiet` skip it, as do CI env vars.
- Claude-app harness skills (`skills/EXCLUDE.txt` or `source: harness-design-app`) stay unlinked and are never moved, backed up, replaced or removed.

## 2026-10-29: the latest rev replaces the previous one (superseded 2026-11-20)
- Superseded 2026-11-20: keep the newest rev and the one before it. The text below is the rule as it stood on this date.
- Rule (AGENTS.md 19, `skills/publish-to-models` step 7, `skills/cnc-part-check`): The latest revision of a model always replaces the previous one. When a new rev is filed, delete the old rev's models and outputs (models folder and runs); keep only the latest rev. Never keep old revs side by side.
- Docs and skills text only. `tools/rev.py` is unchanged: it still creates the new `rev<LETTER>` folder beside the old ones; the old ones are deleted after the new rev is filed and checked.

## 2026-10-29: skill-zips CI git push auth
- Zip commits use HTTP basic `x-access-token` (same as actions/checkout). Bearer was ignored, so the bot could not push rebuilt `skills/*.zip` files.

## 2026-10-29: electrical plan, off-the-shelf CAD, questions to Dan
- Every design with electronics has a plan document (wiring tables, schematic, electronics BOM). Wiring tables list every required wire; unplanned GPIO/PCB pins are TBA. Electrical designs use real gauges, connectors, routing and device specs. Off-the-shelf parts use the supplier's official CAD model (the best-guess clause in this bullet was superseded 2026-11-20: a bought part needs the maker's model). Put the supplier's part number on the BOM and save every part model, purchased and fabricated, in a `parts/` folder inside the project.
- Questions to the maintainer are always multiple choice, labelled a1, a2, with a recommended answer when there is one.
- Docs and skills only (`AGENTS.md` "Electrical and design plans", not CAD rule 19 — that number is reserved for PR 49).

## 2026-10-28: one state file, decisions file and automation registry
- New `STATE.md` (goal, open items, last cleanup) and `DECISIONS.md` (dated decisions). `AGENTS.md` points to both.
- New `automation.yml` lists every hook, workflow and setup job; `scripts/registry-check.py` checks it.
- New `.githooks/commit-msg` runs `scripts/state-check.sh` in comment mode (`.state-check-mode`): it warns when code changes without a state/decisions update. `[no-state]` in the message skips one commit. It uses the first Python that actually runs and warns (never goes silent) if the registry check fails.
- Removed `docs/PRE-PUBLIC-CHECKLIST.md` (done when the repo went public). Fairsolid's surface-fit plan status updated.

## 2026-10-28: Claude skill zips next to each skill folder
- One import zip per skill at `skills/<name>.zip`, rebuilt by `scripts/pack_skill_zips.py` (optional wrappers: `scripts/pack-skill-zips.sh`, `scripts/pack-skill-zips.ps1`).
- GitHub Action `.github/workflows/skill-zips.yml` rebuilds on a same-repo PR whose head is not `main` and commits changed zips back to that branch, then runs the same pytest + zip-match checks as the verify job. On stale `main` it resets `chore/skill-zips` to `origin/main`, rebuilds the zips on that tree (`--force-with-lease` on that bot branch only), and opens a zip PR. It never pushes to `main`. GITHUB_TOKEN commits re-dispatch a verify run. Actor + `[skip ci]` prevent loops.
- Guard, gitignore and linkers treat only directories with `SKILL.md` as skills; zip files are not linked. `verify-install.sh` still does not scan `skills/`.

## 2026-10-26: skills are linked for Cursor too
- `setup.ps1 -LinkSkills` and `setup.sh --link-skills` now link each CAD skill into `~/.cursor/skills` as well as `~/.claude/skills` (Windows and WSL), so Cursor loads them from the repo. They no longer remove links in `~/.cursor/skills`; dead links there are pruned like in `~/.claude/skills`.

## 2026-10-23: setup installs the sim tools and checks itself
- `setup.sh` (and so `setup.ps1`) now installs the sim tools by default: `apt-sim.txt` (`setup.ps1` as root via `wsl -u root`, no password; `setup.sh` alone tries `sudo -n`, then a prompt in a terminal), the sim venv `~/simvenv` on the repo Python (3.13; an old 3.12 one is moved aside) with `SIM_VENV` in `~/.profile`, and uv in `~/.local/bin`. Opt out with `--no-sim` / `-NoSim`.
- Setup writes `~/.config/handbuilt-cad/env.sh` and loads it from the login file, so `CAD_HOME`, `CAD_PY`, `MODELS_DIR`, `HBCAD_PARTS_HOME`, `SIM_VENV` work in `bash -lc` (`--no-profile` skips).
- New `scripts/verify-install.sh`, run last by setup: exit 1 with a list of anything missing.
- AGENTS.md has a "Where every tool lives" table. Elmer and OpenFOAM are documented as optional, not installed by setup.

## 2026-10-23: setup.ps1 WSL step works in Windows PowerShell 5.1
- `setup.ps1` passes the WSL setup script to `wsl.exe` base64-encoded. Windows PowerShell 5.1 dropped the escaping of its double quotes, so bash failed with `syntax error near unexpected token`. Works the same in PowerShell 7.

## 2026-10-23: one clone on Windows + WSL
- Windows + WSL now uses one clone, in Windows (`<projects>\active\handbuilt-cad`). `setup.ps1` links it into WSL as `~/projects/handbuilt-cad` (`-WslLink`, `[paths] wsl_link`) and runs `setup.sh` through the link. It never clones in WSL. A correct link is left as is; a real folder or a link elsewhere stops setup with nothing changed. `-WslClone` and `wsl_clone` are gone.
- `setup.sh` on a Windows drive (`/mnt/<x>/`) puts the Linux venv outside the repo (`UV_PROJECT_ENVIRONMENT`, default `~/.venvs/handbuilt-cad`) so it doesn't clash with the Windows `.venv`, and prints the matching `CAD_PY`. `sim/env.sh` uses `CAD_PY` for `hbm-py`.
- Docs (README, AGENTS.md, CONTRIBUTING.md, wiki) describe the one-clone layout; git runs from the Windows clone.
- Review fixes: `setup.sh` always exports `UV_PROJECT_ENVIRONMENT`/`CAD_PY` and stops if it would point at the Windows `.venv`; new `scripts/hbcad-env.sh` gives the env to non-interactive shells (put it in `~/.profile`, not only `~/.bashrc`); `setup.ps1` single-quotes paths for bash and validates `wsl_link`; both setups stop clearly when the models path is a file; `--link-skills` prunes broken links left by old clones; line endings renormalized and `.sh` files made executable.

## 2026-10-22: setup no longer links skills by default; folder notes say who uses each folder
- `setup.sh` and `setup.ps1` no longer link `skills/` into `~/.claude/skills` and `~/.cursor/skills` unless asked: use `bash setup.sh --link-skills` (or `LINK_SKILLS=1`) or `setup.ps1 -LinkSkills`. `NO_SKILLS` and `-NoSkills` are gone. Existing links are left alone.
- Folder notes now say which tool uses the folder and that deleting or moving it breaks things, and name the repo and its GitHub link instead of a local clone path. `folder_notes.py --clone` is removed. Notes are strictly add-only (exclusive create).
- `setup.ps1` now also runs `setup.sh` in WSL (`-WslDistro`, default Ubuntu; superseded on 2026-10-23: there is no WSL clone any more, `setup.ps1` links the Windows clone to `~/projects/handbuilt-cad` and `-WslClone` / `wsl_clone` are gone), passing `-NoModels` / `-LinkSkills` through. It fails clearly if WSL or the distro is missing. `-NoWsl` opts out.
- `setup.sh` reads `parts_home` and `models_dir` only from the `[paths]` section of `local.toml`, like `tools/paths.py`.

## 2026-10-21: wall checker (`tools/checks/check_printed_walls.py`, #18)
New detection defaults that can change results for existing configs. Each one is a config key; set it to 0 to turn it off:
- `snap = 1e-4` mm: section segment ends closer than this are joined (fixes outlines dropped from a section).
- `despike = 0.02` mm: each section is opened and closed by this, which drops spikes and slits where two cut faces meet.
- `sliver = 0.01` mm: round-off slivers along the shared edges of a thin piece are dropped.
- `graze_sections = 4`: a spot seen by one axis family in fewer sections than this counts as planes grazing a square edge, and is dropped.
- `skin = 1.5` mm: a thin piece must stand at least this far out of the body to count as a cantilever.
These were tuned on a sweep of real printed parts, where the results matched the previous project-specific checker exactly.
Other configs may now report fewer spots. Re-run them and compare, or set the keys to 0 to get the old behaviour.
Also: `walls()` now uses `opts['step']` when `step` isn't passed (before, it silently used the 0.5 mm default).
