# Fairsolid plan: scans to smooth solids

App name: **Fairsolid** (chosen by the user 2026-10-08; "fairing" is the CAD word for smoothing
curves and surfaces). It replaces the project's original working name, which is already taken elsewhere. Web check
found no software, company, package or CAD add-on using it (not a legal trademark search).

Status: all parts decided; the code is in `pipelines/fairsolid/`. The old `surface-fit` branch is
archived (see `docs/FAIRSOLID.md`).

**Finished 2026-12-24 (the owner):** no more development of the fitting; PROPOSED and "not yet" items below are
not planned. The tool stays as it is, and a part it can't close is modeled by hand from the scan. Known limits
that stay: small bumps at tight corners (fuel pump: up to 2.7 mm off the scan, 28 mm2 in all), minutes to hours
per curved casting, and one weak face and 17 sharp tips on the bezel's ragged rim.

## Why
Scanned meshes carry scan texture and noise. A workable model must be a smooth solid that
never inherits that texture. Instead of copying the mesh, Fairsolid will fit clean surfaces
(planes, cylinders, cones, spheres and smooth freeform patches) to the scan, then trim and
knit them into one closed solid.

## Plan outline
1. Goal and pass test - DECIDED (below)
2. Splitting the scan into faces (walls, holes, shells, curved areas) - DECIDED (below)
3. Fitting flat and round surfaces (planes, cylinders, cones, spheres) - DECIDED (below)
4. Fitting curved freeform surfaces (smooth patches) - DECIDED (below)
5. Slices: section cuts to measure curvature and guide the patches - DECIDED (below)
6. Trim and knit into one closed smooth solid - DECIDED (below)
7. Output: STEP, optionally pushed into Fusion as editable surfaces - DECIDED (below)
8. User interface and workflow - DECIDED (below, the user left the UI to Grok Bot)
9. Test parts and order - DECIDED (below, the user left the order to Grok Bot)
10. Reference scan mode (open surfaces for designing new parts) - DECIDED (below)
11. Assistant (built-in helper, MCP server for agent apps, optional chat) - DECIDED (below)
- Auto-sketch and starter script (hard-point table, sketch fitter, feature list) - DECIDED (below)

## 1. Goal and pass test (decided 2026-10-08)
A result passes when all of these hold:
- It is one closed, smooth solid. No scan texture or faceting is carried into the model.
- Every fitted surface is within the size-based tolerance below.
- Overall dimensions match the scan within the same tolerance.

Tolerance by part size (starting values, to be tuned on real scans):

| Part type | Tolerance |
|---|---|
| Small machined parts | 0.02 to 0.1 mm |
| Large objects | 0.1 to 0.2 mm |

Notes:
- Small machined parts are rarely scanned; they are usually measured with calipers and modeled
  by hand. The tight band applies when one is scanned.
- These bands are targets, not hard limits. If real scans can't reach them, loosen them as needed and record the value actually used per part.
- The old pass bar (0.5 mm against raw scan points) is retired.
- Tolerance is measured as the fitted surface against the averaged scan surface, not against
  every raw scan point (confirmed in part 3). The user can set and adjust the range.

## 2. Splitting the scan into faces (decided 2026-10-08)
- Automatic by default. When it guesses wrong, the user can fix areas by hand (merge two areas,
  split one, or change an area's label). Manual fixes are saved with the run so a re-run keeps them.
- The mesh is grouped into areas by surface direction and how sharply it bends.
- Each area is labeled flat, round (hole, boss, shaft) or freeform. Outer walls, inner walls,
  shells and holes are all found this way.
- A colored preview image shows every area before fitting, for a quick visual check.
- Small details (fillets, chamfers, text, logos) are ignored at first. They are bridged over
  by the neighbouring surfaces, and can be added in a later pass.

## 3. Fitting flat and round surfaces (decided 2026-10-08)
- Snapping is on: angles and hole sizes snap to clean values when within tolerance.
- Hole sizes can snap to metric or inch standard sizes. Which one is an option: the process
  makes a guess, but the user makes the final pick based on the model's units and the CAD
  space they are working in.
- Concern raised by the user: the unit choice must not rescale the scan. It should only decide
  which standard sizes are used for snapping.
- Non-planar faces (cylinders, cones, spheres) that are nearly concentric or nearly collinear
  are made exactly concentric or collinear, or otherwise constrained to each other.
- Planar faces that are nearly parallel or nearly square are made exactly parallel or square.
- Guards against rescaling:
  - The scan is read once at its true size and that scale is locked, separate from the unit
    choice. (Scan files like STL carry no units, so this is where a 25.4x error would start.)
  - The unit choice only changes which standard sizes are used for snapping and how numbers
    are shown. It never scales geometry.
  - The finished model's overall size is checked against the scan. If it is off, especially
    by about 25.4x, the run stops with a warning.
- Each area is fitted with a best-fit regression. The user decides how many points, or which
  regression settings, to use per surface, based on how noisy the scan is or where the
  trouble spots are.
- Tolerance is measured against the averaged scan surface, not raw points.
- The user sets the tolerance range and can adjust it as needed if a fit doesn't resolve or
  work out well.

## 4. Fitting curved freeform surfaces (decided 2026-10-08)
Approach: each freeform area gets a smooth spline patch fitted to the averaged scan. The patch
has a limited number of control points, so it cannot follow scan bumps, which keeps texture out.

- Patch stiffness is user selectable, as a slider or a range.
- Joints between patches that are more than a certain distance from a good fit are flagged.
  For flagged joints, the user picks the joint type (tangent: no crease, may show a faint
  line in reflections; curvature: no visible line, harder to fit).
- Joints that are not flagged start with the suggested default (tangent). After seeing the
  model and how the patches fit, the user can switch any joint individually as needed, or
  leave them as is.
- The flag distance is tied to the user's tolerance range: a joint is flagged when its gap is
  bigger than that range. The user can still change it.

Built, phase A (2026-12-08): every freeform patch is a real B-spline surface.
- The fit is unchanged in shape: the same charts, the same stiff default and the same pass
  check. The patch is now stored as a Bezier B-spline (the standard CAD surface) instead of a
  polynomial that only Fairsolid could read. A degree-2 patch has 3 by 3 control points.
- Each patch is trimmed to its own outline on the scan and written to `30_freeform.step` as
  smooth surfaces, one face per patch. A patch whose trim fails is left out and listed; it is
  never replaced by triangles. The surface under each face reaches at least 5 mm past the
  patch, so the solid step can cut it against its neighbours.
- The B-spline builder, trimming and outline tools are shared with reference scan mode
  (`fairsolid.surfaces`), so both modes make surfaces the same way.
- These patches are still a height over one plane, so they cannot fold, and they are not
  trimmed to their neighbours. Phase B does both, inside stage 60.

Built, phase B (2026-12-23): each patch is filled between its neighbours' edges.
- **Every scan face has one owner.** Each face belongs to a fitted flat or round or to one
  patch. Where two owners meet is one border, drawn once and used by both, so there is
  nothing to knit and no gap to close.
- **Where the borders go.** Two fitted surfaces meet in their exact crossing. A patch meets a
  fitted surface on that surface. Two patches that blend into each other share a line and a
  slope read from the scan itself, averaged over both sides. A real edge stays an edge.
- **The fill.** The patch is unrolled flat first, so it can bend back over itself. It is then a
  stiff cubic B-spline through the scan points, followed by the smallest local change that puts
  it on its border, with its neighbour's slope where the joint is smooth. Texture up to about
  3 mm wide is left out; a 6 mm radius is followed to 0.03 mm.
- **A patch that misses the scan is cut in two, never made softer.** Patches still off after the
  last round are listed with their distance (`patches_off_scan`).
- **Patch size follows the scan** (2026-12-24). A patch is about 23 scan edges across, so a coarse
  scan is not cut into crumbs. A narrow rounded strip that lies more than one scan edge off every
  flat and round beside it becomes a patch of its own; before, a flat could be given scan up to
  15 mm away from it. A piece that would lie over itself when unrolled is cut before the fill.
- **Bad scan is smoothed, only where it is, and listed.** False pinholes through thin walls are
  closed. A burr on a short stem is drawn flat (`burrs_flattened`). Where a patch keeps failing in
  the same place, the scan there is crumpled or torn: it is smoothed over about four scan edges, and
  wider and harder each time trouble comes back (`ground_smoothed`: how many, where, their area, the
  farthest a point moved). Smoothing a bump away draws hundreds of points into one spot, where no
  patch lies flat, so those are joined. A slit up to two scan edges wide counts as a pinhole. All of
  it is in `scan_repairs`. The grade is always taken against the scan as it came.
- **Tight corners.** Where a patch would fold over at a corner, its borders there go back to where
  the scan has them and the slope is not forced. A crumple under 0.25 mm2 that is still left is
  listed in `tight_corners`; a bigger fold, a bulge over scan-free ground or a gap over 0.02 mm is
  refused and the patch is cut.
- **Sharp tips.** Two borders that leave a corner side by side can cross again a hair further on.
  CAD calls such a face valid, yet a program that turns it into triangles (a viewer, an STL export)
  can leave it out. Border curves get enough knots not to hook at their ends, and a tip that still
  crosses goes to the patch beside it. The grade counts a face it could not sample as a miss
  (`not_sampled_mm2`).
- **The solid is tested the way another program sees it** (2026-12-24). A STEP file carries no
  tolerances, and opening one mends borders that meet at a sharp tip, sometimes badly. So once the
  solid is valid it is saved, opened again, and every face is turned into triangles; one that cannot
  be loses its sharpest corner like a tip. After up to five such rounds the best solid is kept;
  `weak_faces_left` counts what is still like that.
- **A border is looked at 24 times as closely as it is drawn** (2026-12-24). A patch held only at its
  points can swing off its border between two of them: 22 of the pump hanger's 491 patches did, one by
  0.9 mm right at a corner, and CAD called them valid. Such a patch is held at more points; one that
  still strays over 0.02 mm fails and is cured like any other.
- **The STEP file states that 0.02 mm** (2026-12-24). It claimed 0.005 mm, and a program that opens
  a file redraws every border looser than the file claims: three of the pump hanger's 1,612 came
  back up to 0.46 mm wrong. Opened now, its loosest border is 0.03 mm.
- **Fillets beside patches** are tried one at a time, each in its own process with a time limit:
  OCC can work on one of them without end. OCC can also leave a corner of a fillet open and hide the
  gap (1.8 mm on the knuckle) in that corner's tolerance, which a STEP file does not carry; a fillet
  that leaves more than 0.05 mm is refused. Both are listed with the rest that were skipped.
- **Checked:** `60_assemble.json` gives the largest gap and the largest crease over all smooth
  joints, and `60_borders.json` gives both for every border.
- The scan-to-parametric skill still asks the user before any freeform surface is used.

## 5. Slices (decided 2026-10-08)
Approach: the scan is cut into thin cross sections. Each one is smoothed into a clean 2D
curve, and those curves are used to estimate overall curvature and guide the part 4 patches.

- Slice direction and spacing are set with sliders. The starting values are the tool's own
  best-fit choice; the user approves them or adjusts.
- The smoothed slice curves guide the patch fitting and are also kept as editable sketches.
  In Fusion they are hidden at first.

## 6. Trim and knit (decided 2026-10-08)
Approach: each fitted surface is trimmed where it meets its neighbours, and the pieces are
stitched into one closed solid.

- Gaps are filled automatically first. The user can choose how a gap is filled afterwards,
  or when it can't be filled automatically.
- If the solid still won't close, the user gets the open surface body plus a list of problem
  spots, with several options to rough-fill the gaps before modifying it.
- the user's idea for finishing in Fusion: use Fusion's newer sketch-based surface fitting tool.
  Likely candidates are Create Mesh Section Sketch with Fit Curves To Mesh Section (built in),
  to be confirmed.

Method chosen 2026-12-08 (stage 60, `s60_assemble`; owner approved the C1 b plan). This
replaces the open-body and rough-fill bullets above:
- **Pick cells, not faces.** Each fitted surface is grown a margin past its own scan points so
  neighbours cross. OCC's volume maker (`BOPAlgo_MakerVolume`) cuts space into closed cells
  along those surfaces. Each cell is voted part or air by sampling points inside it against the
  cleaned scan. The part cells are fused and same-surface faces merged. A union of closed cells
  is closed, so the result is always watertight. This replaces a PolyFit-style face choice
  (GPL, needs a solver).
- **Small margins.** Each surface grows only a small margin (plus the setback of any fillet on
  it), so in practice only areas that touch on the scan cross. The area graph (`30_labels.npy`
  plus face adjacency, across thin unlabelled bands) is reported with the result so gaps show.
- **Fillets last.** The sharp solid is built from flats and rounds first. Fitted fillets are
  then added on the edge between their two flats; a fillet that fails is skipped and listed.
  On this route level blends and freeform areas are listed, not filled.
- **A failed part.** If no route passes the deviation check there is no primary result and no
  open body. The failed solids are kept, renamed `*_rejected_attempt_NOT_A_PART.step`, for a retry
  (M1 a, 2026-12-09), beside `FAILED.md` and the labelled faceted fallback (owner, 2026-12-09).
  Gaps the scan never saw are never guessed: they show up as a failed or flagged run.
- **First real-scan check (2026-12-09).** Five archived castings (pedal adapter, bezel, fuel pump,
  knuckle, dash housing) were all refused: about 60% of their areas are freeform, so the flats and
  rounds alone enclose only scraps. That is why
  curved areas are now filled between shared edges (part 4, phase B).
- **Second real-scan check (2026-12-23).** The archived fuel pump (338 patches) and pedal
  adapter (456 patches) each close as one valid solid. Fuel pump: 94.9% within 0.2 mm, median
  0.03 mm, worst spot 2.2 mm. Pedal adapter: 92.6% within 0.18 mm where the scan has data, worst
  spot 1.7 mm; 86.6% counting one flat opening the scan never saw. Both grade MARGINAL.
- **Third real-scan check (2026-12-24).** The knuckle closes for the first time: one valid
  solid, 470 patches, 91.7% within 0.2 mm, median 0.05 mm, volume within 0.01% of the scan. So does
  the pump hanger: 488 patches, 91.1%, median 0.05 mm, volume 0.3% off. Fuel pump: 223 patches (was
  338), 93.4%. Pedal adapter: 258 patches (was 456), 85.2%, about 6% of it one opening the scan never
  saw. No sharp tips left on any of
  them, and every face could be sampled. The bezel closed for the first time too: 618 patches, 83.4%,
  median 0.07 mm, volume 1.5% under the scan, one weak face and 17 sharp tips left at its ragged rim.
  From the raw scan it closes in round 32 (about 2.5 hours in a busy cloud session). The limit was
  30 rounds, which refused it with one face open, so it is 60 now.
  On the owner's PC the fuel pump took 4 min (12.5 before) and the pump hanger 19 min, both from the
  raw scan (93.4% and 90.9%). FreeCAD opens each as one valid solid, loosest border 0.034 mm, and a
  6 mm hole at five places cuts cleanly.
- **Dents are not curves.** A part with under 15% curved ground, most of which not even its own smooth
  surface fits, tries cells first: those spots are where the scan saw nothing, and patches would copy
  them (the simulated plate came out 6.4% too small that way, 0.03% off with cells).

## 7. Output (decided 2026-10-08)
- A STEP file of the solid, always.
- Optionally, an STL of the smooth result (for printing).
- Optionally, a push into Fusion as editable bodies, with the slice sketches hidden.
- A short report: the user's settings, every snap, flagged joints, and how far each surface
  ended up from the scan.

## 8. User interface and workflow (decided 2026-10-08, UI design left to Grok Bot)
- Runs locally on the PC as a page in the browser with a 3D view, started from a desktop
  shortcut. No internet needed.
- One screen per step, with Back and Next, in this order:
  1. Load scan (true size locked).
  2. Units and tolerance (tool suggests, user confirms or changes).
  3. Split check (colored 3D preview; click areas to merge, split or relabel).
  4. Slices (direction and spacing sliders, starting at the tool's best guess).
  5. Fit (points, regression settings and stiffness per surface; trouble spots highlighted).
  6. Joints and gaps (flagged items listed and highlighted; pick joint type or fill method).
  7. Export (STEP, optional STL, optional Fusion push, report).
- Every setting and manual fix is saved with the run, so reopening or re-running keeps them.
- A color map on the model shows how far each surface is from the scan at every step.
- Mockup approved by the user on 2026-10-08: `docs/ui-mockup/` (open `index.html`, or see the PNGs).
  The app name in the mockup is a placeholder; the app is now named Fairsolid.

## 9. Test parts and order (decided 2026-10-08, order left to Grok Bot)
Picked from earlier Fairsolid runs (made under the original name), simplest first, so each step adds one new challenge:
1. Pedal adapter: lots of flat faces and holes (about 23 flat, 9 round). Tests flat and round
   fitting, snapping, concentric holes and knitting. Its earlier crash must be fixed first.
2. Knuckle: many round features (about 35) mixed with cast curves. Tests round faces together
   with freeform patches.
3. Bezel: large and mostly curved. Tests freeform patches, slices and joints.
4. Oil catch bracket scan: not a part. It is a scan of the space between the firewall and
   engine, used to design a bracket. It is the test for reference scan mode (part 10).
Dash housing and fuel pump are extra tests once these pass.

## 10. Reference scan mode (decided 2026-10-08)
Some scans are not parts. Example: the oil catch bracket scan is the volume of space between
the firewall and engine, scanned so a new bracket can be modeled to fit that space.

- A setting picks how the scan is processed: solid part (parts 1 to 7) or reference scan.
- In reference scan mode the result stays an open surface or separate (fractured) surfaces.
  It is not forced into a closed solid.
- It still gets reference geometry for modeling: planes, origin, orientation, points, and
  similar datums.
- It offers to knit or patch surfaces in a region, to make modeling there easier.
- Orientation of the scan is part of the process every time, in both modes. It is automatic
  (for example, the biggest flat face to the ground and the main directions to X, Y and Z),
  and the user can edit it by hand, such as picking a face like the firewall as the
  reference plane or moving the origin.

Built (2026-10-09), stage 40, `fairsolid refscan --run DIR`:
- Runs after orientation. The scan is moved into the frame by rotation and translation only and
  the stage checks edge lengths to prove nothing was scaled.
- Floating scraps are dropped. The surface is split into smooth patches (a face joins when it
  bends less than 12 deg from its neighbour and stays within 50 deg of the patch's mean
  direction). Patches under 1.5% of the area (hoses, clips, clutter) are left out on purpose.
- Each patch becomes one smooth B-spline surface (smoothing cubic spline over a 2.5 mm grid on
  the patch's own plane, written out exactly as an OpenCascade surface), trimmed to the patch
  outline. Outlines are resampled and smoothed so the edges are tidy, not grid stair steps.
- Reference geometry: origin and X/Y/Z axes from the frame, a datum plane for each patch flat
  within 0.5 mm rms, and a point plus direction for every curved patch.
- `--knit` sews the surfaces into one open shell; `--patch-box x0,y0,z0,x1,y1,z1` fits one
  bridging surface over everything in a box, to model across a gap.
- Writes 40_ref_surfaces.step (+ .stl), 40_ref_datums.step, 40_ref.json and 40_ref_render.png
  (grey scan above, shaded surfaces below, same cameras).
- oil_catch: 9 surfaces from 9 patches, 72% of the area. On the panels (77% of scan points)
  median 0.07 mm, p95 0.79 mm, 92% within 0.5 mm. Outline turning fell from 12.1 to 2.0 full
  turns per patch (1.0 = a smooth convex loop).
- Not yet: picking a face (such as the firewall) as the reference plane from the UI. The frame
  can already be edited by hand in 20_frame.json.

## 11. Assistant (decided 2026-10-08)
Fairsolid gets an assistant in three parts. All three are built. AI is optional: the app works
fully without it, offline, and every step can be done by hand.

Decided:
1. Built-in helper (no AI, works offline).
   - Hints and one-click fixes that come from the app's own geometry checks, for example
     "these two areas are nearly the same plane, merge them?" or "this patch is 0.3 mm off,
     add points or lower the stiffness?".
   - Every fix shows a preview first, needs the user to confirm, and can be undone.
   - Tutorials for each of the 7 steps.
2. MCP server on the same internal action API.
   - The UI buttons, the helper's fixes and the MCP tools all call one internal action API,
     so they behave the same.
   - Installed agent apps (Claude Code, Cursor agent, Gemini CLI, Copilot CLI) can drive
     Fairsolid through it. The user confirms each action.
3. Optional in-app chat.
   - Local Ollama is the primary option.
   - Free API keys (Groq, OpenRouter, Gemini) are options when the user's GPU can't run a local
     model or the user simply prefers them. Gemini is shown with a warning: its free tier may
     use prompts and answers to improve Google products, and people may read them.
- The old WSL neural AI stage (stage 40: CADReasoner, cadrille, CAD-Recode run in WSL from
  `~/cadenv`) is removed from the code. It measured worse than the deterministic path on every
  real scan tested (the research report is in git history), and it does not fit
  the surface-fitting approach in this plan.

PROPOSED (suggested by Grok Bot, not decided yet):
- One OpenAI-compatible client for the chat, which covers Ollama, Groq and OpenRouter (Gemini
  also offers an OpenAI-compatible endpoint).
- API keys are entered by the user and stored outside the repo (Windows Credential Manager, or
  a settings file under `%APPDATA%\Fairsolid`). Never committed, never written to run folders
  or reports.
- The chat gets summaries (area list, settings, deviation numbers, flagged joints), not the
  scan mesh.
- Example local model: `qwen3:8b` in Ollama (about 5 GB at 4-bit, supports tool calling; fits a
  12 GB GPU such as an RTX 3060 with a larger context than Ollama's default).
- A GPU check on first use of the chat: if the GPU is too small for a local model, suggest a
  free API key instead.

## Auto-sketch and starter script (decided 2026-12-08)
Approach: turn the stage 30 fits and the scan's slice outlines into the inputs a person or agent
needs to write a clean build123d model, instead of having the agent rebuild every feature by hand.
Plan: the project's `c1a-auto-sketch-plan.md`. Built in four steps, each its own PR.

1. **Hard-point table (`fits/fits.csv`).** Every fitted area from `30_fit.json` becomes one row:
   a working name, what it is, measured size, the snapped size if any, where it sits, and its fit
   error. A size snapped to a drill table is a guess, not a cited source, so its source stays
   `TBD` until someone cites a primary source (primary-source-spec-check). Rows outside the
   tolerance are flagged. The fit stage writes it into the run folder; the job copies it into the
   working project repo.
2. **Sketch fitter.** A slice outline is redrawn as the fewest true lines, arcs and circles that
   stay within tolerance, snapped square, parallel, tangent and onto measured holes.
3. **Three-axis survey and feature list.** Slicing runs along each part axis, not Z only. The
   result is an ordered, named list of extrudes, cuts, revolves and holes (`55_features.json`)
   that links back to the stage 30 area ids. Constraints are kept as shared named sizes and
   centres (same centre, same size, mirrored). Each layer is sketched from its fullest slice,
   which can miss a thin flange at the layer's end and leave an island floating loose (the
   real pedal adapter built as two solids). So after the main axis is picked, the stacked
   islands are checked for pieces: for each loose island the survey slices into the next layer
   from their shared face, and where the scan joins the island to the main piece that band
   becomes its own thin layer, sketched from the scan and ended on a measured flat when one is
   near (follow-up, 2026-12-10). Islands the scan never joins stay apart and are flagged.
4. **Starter script and check.** The feature list becomes a build123d script with every size as
   a named number and no fillets (fillets come last). It runs in the CAD toolkit's environment,
   never Fairsolid's, and its STEP is graded against the cleaned scan. A passing solid competes
   with the stage 50 and 60 solids for the run's result (best passing wins). A failing one is
   kept, marked NOT_A_PART, for retrying (M1 a); the shared FAILED.md names it and points at
   the script as the draft for the hand build. Pinholes a cleaned scan keeps are capped before
   slicing; a large opening is capped only when flat (where the scan was cut off, flagged as an
   open item), otherwise refused.

Shared with the closed-solid and freeform work: the stage 30 area ids are the common name for
every surface, the hard-point table has one writer, and one rule decides which result is the
run's primary STEP.
