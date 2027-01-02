#!/usr/bin/env python3
"""The drawing gate: is this drawing ready to go out? (DRAWING-RULES 111; the owner, 2026-12-26: "We need to find a way to
make that enforced".)

The engine tests its rules while it draws and writes what it found into `<pdf minus .pdf>.checks.json`. This file turns
that report into one short list of OPEN items. A drawing with an open item is not ready: the engine prints
`DRAWING NOT READY`, the plugin's drawing_ready hook stops the agent from handing it over, and the release check
(tools/checks/release_structure.py) fails the version folder it is filed in.

    python drawing/gate.py <file.pdf | folder> [...] [--release]

Exit 1 when anything is open. An open item goes away in one of two ways:

- it is fixed in the spec or the model and the drawing is made again;
- a person accepts it as it is. Spec `accepted: [{'item': '<the printed line>', 'by': 'AB', 'why': '...'}]` (or `items`:
  a list of lines). `by` is the initials of the person who said yes, never an agent. The line is matched word for word,
  so a changed size or place has to be accepted again.

Items marked "before release" do not stop a drawing made for review; `--release` counts them too.
Standard library only, so a project's own gate can run it without the CAD stack.
"""
import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import settings  # noqa: E402

CREATOR = 'handbuilt-cad drawing engine'     # the PDF's Creator: tells an engine drawing from any other PDF
REDLINE = 'handbuilt-cad redline'            # a marked-up copy for approving a change (rule 61): never a drawing to release
REVIEW, RELEASE = 'review', 'release'


def _words(e):
    """one report entry as a line: its problem and names first, its fix left out (shown on its own)."""
    if not isinstance(e, dict):
        return str(e)
    if e.get('text') and not e.get('problem') and not e.get('word'):
        head = str(e['text'])
        rest = {k: v for k, v in e.items() if k in ('sheet', 'view')}
    else:
        head = str(e.get('problem') or '').replace('_', ' ')
        rest = {k: v for k, v in e.items() if k not in ('problem', 'fix', 'rule', 'points', 'kind')}
    more = ', '.join(f"{k.replace('_', ' ')} {v}" for k, v in rest.items() if v is not None and v != '' and v != [])
    return ' '.join(((head + ' (' + more + ')') if head and more else head or more).split())


# report key -> (rule, what is wrong, how to clear it, when it counts). A list that is empty is clean.
# Keys that are left out on purpose are in NOT_GATED with the reason; tests/test_drawing_gate.py keeps both lists complete.
GATED = {
    'layout_overlaps': ('13a', 'touches the title block, tolerance block, rev log or border', 'move it', REVIEW),
    'sheet_ref_problems': ('13b', 'sheet number that is wrong or typed', "use a sheet anchor ({sheet:...})", REVIEW),
    'typed_sheet_numbers': ('13b', 'typed sheet number this drawing does not have', 'correct it or leave it out', REVIEW),
    'covered_lines_unchecked': ('16', 'lines not checked for being behind a nearer face', 'look at that view; accept it when it reads right', REVIEW),
    'hole_flags': ('21a', 'thread or hole callout is not complete', "give what is missing in spec 'holes' or 'threads'", REVIEW),
    'not_ballooned': ('25', 'part has no balloon in any view', 'show it in an exploded or label view', REVIEW),
    'explode_problems': ('25a', 'exploded view does not follow the parts list', 'explode the rows of the BOM, not their pieces', REVIEW),
    'bom_order_problems': ('102a', 'parts list does not read from the bottom up, or is not snapped to a corner', 'give the items in number order, lowest first', REVIEW),
    'cut_list_order_problems': ('93', 'cut list does not read the way it is set to', "it reads from the bottom up; only spec 'cut_list_reads': 'down' turns one drawing's list around", REVIEW),
    'bom_row_problems': ('102b', 'sub-assembly is not one BOM row', 'list the sub-assembly as one row', REVIEW),
    'step_problems': ('31a', 'install step does not add up', 'fix that step in stage_sheets', REVIEW),
    'rev_change_problems': ('5', 'changed since the last issue', "take the next full letter, mark the BOM row, or name the change in spec 'rev_same_ok'", REVIEW),
    'rev_marks_missing': ('33', 'revision has no triangle', "mark what changed with spec 'rev_marks'", REVIEW),
    'rev_marks_in_table': ('33', 'revision triangle inside a table', 'move it', REVIEW),
    'rev_marks_unplaced': ('33', 'revision triangle could not be placed', "fix its anchor in spec 'rev_marks'", REVIEW),
    'revlog_date_problems': ('12a', 'rev log date differs from the release record', 'use the release date', REVIEW),
    'blank_materials': ('42', 'material is blank', "set it on the part in the model (spec 'model_material'; a BOM row's 'mat' comes from its part), or a person types it for this drawing (spec 'material')", REVIEW),
    'typed_sizes_unused': ('50a', 'typed sizes file', 'write it again with this STEP, or remove it', REVIEW),
    'units_warnings': ('43', 'units', 'check the model units', REVIEW),
    'unclear_dims': ('49', 'dimension in a view that does not show its feature clearly', 'move it to the view that shows the feature, or give it a clear name', REVIEW),
    'typed_decimals_differ': ('50a', 'same size typed with different decimals', 'type it once', REVIEW),
    'engraved_text_problems': ('50d', 'engraved text is not called out right', "fix its 'engraved' row", REVIEW),
    'sizes_missing': ('50b', 'step or overall size has no dimension', 'dimension it', REVIEW),
    'htable_problems': ('52', 'hole table row has no size', "give the row its size ('size_of')", REVIEW),
    'htable_tags_off': ('52', "hole table tag does not read as its own feature's", 'put it in or right beside its feature, or run a leader to it', REVIEW),
    'radii_not_shown': ('54', 'radius has no callout', "add it, or raise it with spec 'radii'", REVIEW),
    'dim_crossings': ('62', 'dimension line is crossed', 'put the dimension on another side', REVIEW),
    'detail_scale_changed': ('68', 'detail is printed at another scale than asked', "give a smaller 'min_pg_r' or 'radius', or ask for the printed scale", REVIEW),
    'details_empty': ('68', 'detail circle holds nothing small to enlarge', 'move its center onto the feature it is for, or leave the detail out', REVIEW),
    'typed_scale_problems': ('44b', 'typed scale is too large for its place', 'type a smaller one, give the view a sheet of its own, or leave the scale out', REVIEW),
    'added_tolerances': ('58', "tolerance beside a size", 'only the engineer gives one: take it off, or accept it with the initials of the engineer who gave it', REVIEW),
    'leaders_not_bent': ('108a', 'leader does not leave its feature at an angle and end level', 'move its text or balloon higher or lower, and off to one side', REVIEW),
    'note_flag_problems': ('101', 'note flag', 'fix the flag', REVIEW),
    'naming_warnings': ('105', "name says what goes in or beside a feature, not the feature's shape", 'name it by its shape (HOLE, SLOT, NOTCH ...)', REVIEW),
    'drafting_warnings': ('109', 'drafting practice', None, REVIEW),
    'standards_not_read': ('110', 'names a standard nobody has read', "read it and give its link in spec 'standards_read', or take the name off", REVIEW),
    'not_ballooned_items': ('97', 'weldment item has no balloon', "give the item a 'balloon' point", REVIEW),
    'checks_off': ('111', 'a whole check is switched off', 'switch it on and accept single items instead', REVIEW),
    'build_warnings': ('111', 'warning while drawing', None, REVIEW),
    'release_warnings': ('111', 'warning while drawing', None, RELEASE),
}
# what never counts on a bought part's drawing (40c; the owner, 2027-01-01: "There's no rules for dimension on them")
DIMENSION_RULES = ('hole_flags', 'unclear_dims', 'typed_decimals_differ', 'engraved_text_problems', 'sizes_missing', 'htable_problems', 'htable_tags_off', 'radii_not_shown', 'dim_crossings')
SHEET_METAL = {
    'flat_not_the_models': ('86a', 'flat pattern', "export the model's flat pattern with the part (Fusion: sr_cadlib.export_flat), or give sheet_metal 'model_flat': None when the model has none", REVIEW),
    'k_not_looked_for': ('83b', 'K factor', "read K in the CAD program (Fusion: the part's sheet metal rule; SOLIDWORKS: its Sheet-Metal feature) and give it as sheet_metal 'model_k', None when the model has none", REVIEW),
    'radius_not_read': ('78', 'bend radius', 'read it from the model', REVIEW),
    'holes_see_sheet': ('81', 'flat pattern cannot tell these holes apart', "say which is which in 'flat_notes_add'", REVIEW),
    'cutouts_not_sized': ('81a', 'cutout has no full size on the flat pattern', 'draw its curve as arcs, or accept that the 3D model gives it', REVIEW),
    'pockets_not_sized': ('81b', 'blind hole or pocket has no depth on the flat pattern', "give it a flat floor in the model, or say its depth in 'flat_notes_add'", REVIEW),
}
NOT_GATED = {
    'not_printed': "sizes a note leaves to the 3D model (64), and the radii spec 'hole_callouts': False leaves off (54): the engineer's choice, recorded only",
    'leaders_over_parts': 'the owner, 2027-01-01: a balloon leader keeps off other parts of an exploded view where a free place exists; where none does it is a note, never a stop (24a)',
    'htable_tags_moved': "tags that stood by another feature where the spec put them, moved to their own or given a leader; what is still wrong is in htable_tags_off (52)",
    'mesh_body_warnings': 'a curve that was cut into flats draws as the curve; a note, never a hold (16c; the owner, 2027-01-01: "No warnings")',
    'mesh_parts': "the owner, 2027-01-01: a mesh part in an assembly \"has to be there. Why would you hold it?\"; how each was drawn, or that it was left out (16g)",
    'thread_warnings': "a modeled thread that could not be made plain is drawn as it is modeled; the model is the engineer's (16b, 111a)",
    'typed_scales': 'the scales a person typed; one that does not fit is in typed_scale_problems (44b)',
    'material_notes': 'the owner, 2026-12-26: "model by default. User may overwrite in drawing editor"; a person\'s typed material prints and is only noted (42)',
    'view_follow_warnings': 'the view is drawn as its parent is; only the setting was not used (14)',
    'leader_crossings': "the owner, 2026-12-26: a leader over another annotation \"can't be a blocker\"; printed as a warning (27a)",
    'callouts_on_part': 'a callout whose words found no room off its view stands on the part; printed as a warning (108b)',
    'die_notes_missing': 'what the notes of a press brake punch or die do not say; the engineer has the values, printed as a warning (58d)',
    'rev_changes': 'every change since the last issue; the ones that need a letter or a triangle are in rev_change_problems (5)',
    'rev_changes_accepted': "named in spec 'rev_same_ok' with the reason (5)",
    'stock_notes': 'what the MATERIAL line leaves out because nobody said it (75)',
    'no_tolerance_row': "the owner, 2026-12-25: a size the block gives no tolerance \"isn't your concern\"; the engineer adds a tolerance as needed (50a)",
    'decimals_not_given': 'a STEP does not say how many decimals to show; sizes print as modeled (50a)',
    'shown_decimals_fewer': 'the CAD program shows fewer decimals; they print as shown (50a)',
    'repeated_views': 'allowed for a section, a detail or room (45)',
    'radius_leaders_over_part': 'a bend with no clear room in its open side: the inside radius is placed as any other callout; printed as a note (54a)',
    'notes_refused': 'already left off the drawing (19)', 'notes_trimmed': 'already left off the drawing (19)',
    'chamfers': 'what was called out', 'faceted_edges': 'what was left alone', 'aux_views': 'what was drawn',
    'ortho_warnings': 'the size views fell back to sheet 1 (13c)', 'asm_tol_ignored': "an assembly's block refers to its component drawings (58e)",
    'dims_made_ordinate': "counted below when a typed text was dropped",
    'typed_hidden_warnings': 'a typed size that runs to a point where its view draws no line: an engineer typed it, so it is printed as a warning and listed, never held (49)',
    'process_confirmed': 'a later drawing may go on with the last answer (58a)',
    'other_face': "where the view of the blank's other face went and what it sizes; a pocket with no depth is in pockets_not_sized (81b)",
    'pockets': 'how many blind holes and pockets the blank has in each face (81b)',
}


def _item(key, row, entry, fix=None):
    rule, what, how, when = row
    if isinstance(entry, dict):
        rule = str(entry.get('rule') or rule)
        fix = fix or entry.get('fix')
    line = _words(entry)
    text = line if what is None or key in ('drafting_warnings', 'build_warnings', 'release_warnings') else f"{what}: {line}"
    return dict(rule=rule, key=key, text=text, fix=fix or how, when=when)


def found(ck):
    """every open item of one checks report, accepted ones included."""
    out = []
    for src, table in ((ck, GATED), (ck.get('sheet_metal') or {}, SHEET_METAL)):
        for key, row in table.items():
            v = None if key in DIMENSION_RULES and ck.get('process_kind') == 'purchased' else src.get(key)
            out += [_item(key, row, e) for e in (v if isinstance(v, (list, tuple)) else [v] if v else [])]
    add = lambda rule, key, text, fix, when=REVIEW: out.append(dict(rule=rule, key=key, text=text, fix=fix, when=when))
    uf = (ck.get('sheet_metal') or {}).get('unfold') or {}
    for w in uf.get('warnings') or []:
        add('86a', 'unfold', f"flat pattern and model: {w}", 'look at that place on the flat pattern')
    if uf.get('reason') and not uf.get('model_has_none'):
        add('86a', 'unfold', f"the drawing has no flat pattern: {uf['reason']}", 'the formed part is drawn; the flat pattern follows once this is cleared')
    for e in ck.get('dims_made_ordinate') or []:
        if e.get('not_printed'):
            add('50', 'dims_made_ordinate', f"typed text {e['not_printed']} is not printed ({e.get('view')}, {e.get('dim')})", "put it on the ordinate's name")
    if ck.get('company_row'):
        for p in ck['company_row'].get('problems') or []:
            add('43', 'company_row', str(p), "set the logo on this PC", RELEASE)
    ap = ck.get('approval')
    if ap is not None:
        for p in ap.get('problems') or []:
            add('57', 'approval', f"approval stamp: {p}", 'initials and date go in together')
        if not ap.get('approved') and ap.get('process'):     # a job with no approval step is never held for one (57a)
            add('57', 'approval', 'not approved yet: REV, APPROVED BY and DATE are blank', 'the engineer approves it', RELEASE)
    if str(ck.get('bom_tree') or '').startswith('not checked') or 'not found among the BOM rows' in str(ck.get('bom_tree') or ''):
        add('102b', 'bom_tree', f"sub-assemblies and BOM rows: {ck['bom_tree']}", 'give the assembly STEP, so its sub-assemblies can be read')
    if ck.get('ok') is False and not out:
        add('30', 'ok', 'the engine says a drawing rule failed', 'read the WARNING lines of the build')
    if ck.get('ok') is False:        # crowded or hidden balloons have no list of their own
        for v in ck.get('balloon_views') or []:
            bad = [k for k in ('overlaps', 'crowded') if v.get(k)] + (['hidden'] if v.get('hidden') and str(v.get('view', '')).startswith('LABELS') else [])
            if bad:
                add('27', 'balloon_views', f"balloons in {v.get('view')}: " + ', '.join(f"{v[k]} {k}" for k in bad), 'split the view or spread its balloons')
    return out


def acceptances(entries):
    """({line: entry}, [what is wrong with an entry]). Each needs a person's initials and a reason."""
    ok, bad = {}, []
    for e in entries or []:
        lines = [str(x) for x in ([e['item']] if e.get('item') else []) + list(e.get('items') or [])] if isinstance(e, dict) else []
        why = ('it names no item' if not lines else settings.bad_initials(e.get('by')) and f"by: {settings.bad_initials(e.get('by'))}"
               or (not str(e.get('why') or '').strip() and 'no reason (why)'))
        if why:
            bad.append(f"acceptance not used, {why}: {lines[0] if lines else e}")
            continue
        ok.update({' '.join(x.split()): e for x in lines})
    return ok, bad


def judge(ck):
    """(open items, accepted items, notes) of one checks report."""
    ok, bad = acceptances(ck.get('accepted'))
    items, accepted, used = [], [], set()
    for it in found(ck):
        e = ok.get(' '.join(it['text'].split()))
        if e and it['key'] != 'approval':
            used.add(id(e))
            accepted.append(dict(it, by=e['by'], why=e['why']))
        else:
            items.append(it)
    notes = bad + [f"acceptance matches nothing on this drawing: {x}" for x, e in ok.items() if id(e) not in used]
    return items, accepted, notes


def from_spec(spec, kind, sheets=1):
    """what the gate needs from a spec, for the checks report. kind: 'part', 'assembly' or 'weldment'."""
    import textcheck
    off = [k for k in ('drafting_check', 'clear_view_check', 'sizes_check') if spec.get(k) is False]
    return dict(accepted=list(spec.get('accepted') or []), checks_off=off, typed_sizes_unused=list(spec.get('_typed_warn') or []),
                blank_materials=textcheck.blank_materials(spec, kind), standards_not_read=textcheck.standards_not_read(spec),
                typed_sheet_numbers=[] if kind == 'assembly' else textcheck.typed_sheet_numbers(spec, sheets))


def model_print(shape, file=''):
    """what tells one model from another wherever it sits: solids, volume and every face's area. The release check compares the
    drawn model with the STEP that is filed (rules 1, 6)."""
    return dict(file=os.path.basename(str(file or '')), solids=len(shape.solids()), volume_mm3=round(float(shape.volume), 2),
                face_areas_mm2=sorted(round(float(f.area), 2) for f in shape.faces()))


def same_model(a, b, tol=2e-4):
    """are two model_print the same shape? Areas and volume within .02 percent (a STEP written again)."""
    near = lambda x, y: abs(x - y) <= max(0.02, tol * max(abs(x), abs(y)))
    p, q = a['face_areas_mm2'], b['face_areas_mm2']
    return a['solids'] == b['solids'] and len(p) == len(q) and near(a['volume_mm3'], b['volume_mm3']) and all(map(near, p, q))


def add_verdict(ck):
    """write the verdict into the report: open_items, accepted_items, ready (for review), release_ready."""
    items, accepted, notes = judge(json.loads(json.dumps(ck)))      # as the file will read, so a check on disk finds the same lines
    ck.update(open_items=items, accepted_items=accepted, accept_notes=notes,
              ready=not any(i['when'] == REVIEW for i in items), release_ready=not items)
    return ck


def lines(items, limit=12):
    out = [f"  - rule {i['rule']}{' (before release)' if i['when'] == RELEASE else ''}: {i['text']}" + (f" -> {i['fix']}" if i['fix'] else '') for i in items[:limit]]
    return out + ([f"  - and {len(items) - limit} more, all in the checks file"] if len(items) > limit else [])


def verdict(ck, pdf):
    """the lines a build prints last; hooks/drawing_ready.py reads the first one."""
    now = [i for i in ck['open_items'] if i['when'] == REVIEW]
    later = [i for i in ck['open_items'] if i['when'] == RELEASE]
    pdf = os.path.abspath(pdf)
    if now:
        head = [f"DRAWING NOT READY: {ck.get('pn')}: {len(now)} open item(s): {pdf}"] + lines(now)
        head.append("  Fix each one and draw it again. Accepting one as it is takes a person's yes (spec 'accepted', DRAWING-RULES 111).")
    else:
        head = [f"DRAWING READY: {ck.get('pn')}: {'for review; ' + str(len(later)) + ' item(s) before release' if later else 'no open items'}: {pdf}"]
        head += lines(later)
    over = [f"sheet {c['sheet']}: {c['leader']} over {c['over']}" for c in ck.get('leader_crossings') or []]
    if over:
        head.append(f"  - warning, not an open item: leaders cross another annotation in {len(over)} place(s) (rule 27a): {'; '.join(over[:8])}" + ('; ...' if len(over) > 8 else '')
                    + ". Give the view more room or call the item out in another view if you can.")
    on = [f"sheet {c['sheet']}: {c['text']}" for c in ck.get('callouts_on_part') or []]
    if on:
        head.append(f"  - warning, not an open item: {len(on)} callout(s) found no room off the part and stand on it (rule 108b): {'; '.join(on[:8])}" + ('; ...' if len(on) > 8 else '')
                    + ". Give the view more room, or place the callout yourself.")
    die = ck.get('die_notes_missing') or []
    if die:
        head.append(f"  - warning, not an open item: this punch or die's notes do not say {', '.join(die)} (rule 58d). Ask the engineer; never fill one in yourself.")
    return head + [f"  - note: {n}" for n in ck.get('accept_notes') or []]


def creator(pdf):
    """who made the PDF, by its own Creator entry: 'drawing', 'redline' or None (not the engine's)."""
    data = open(pdf, 'rb').read()
    return 'redline' if REDLINE.encode() in data else 'drawing' if CREATOR.encode() in data else None


def report_path(pdf):
    return os.path.splitext(pdf)[0] + '.checks.json'


def check_pdf(pdf, release=False):
    """the open items of one drawing file on disk. A drawing with no report, or changed after its report, is open too."""
    rep = report_path(pdf)
    lone = lambda text, fix: [dict(rule='30', key='report', text=text, fix=fix, when=REVIEW)]
    if not os.path.isfile(rep):
        return lone('no check report beside the drawing', 'keep the .checks.json the engine writes beside the PDF')
    try:
        ck = json.load(open(rep, encoding='utf-8'))
        sha = str(ck['pdf_sha'])
    except (ValueError, KeyError, TypeError, OSError) as e:
        return lone(f"the check report cannot be read ({e.__class__.__name__})", 'draw it again')
    if hashlib.sha256(open(pdf, 'rb').read()).hexdigest()[:len(sha)] != sha:
        return [dict(rule='6', key='pdf_sha', text='the PDF is not the one the engine wrote', fix='never edit a drawing by hand: draw it again', when=REVIEW)]
    return [i for i in judge(ck)[0] if release or i['when'] == REVIEW]


def drawings(paths):
    """the engine's drawings among the given files and folders; a PDF named on its own always counts."""
    for p in paths:
        if os.path.isdir(p):
            for root, _, names in sorted(os.walk(p)):
                for n in sorted(names):
                    f = os.path.join(root, n)
                    if n.lower().endswith('.pdf') and (os.path.isfile(report_path(f)) or creator(f) == 'drawing'):
                        yield f
        else:
            yield p


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('path', nargs='+', help='a drawing PDF or a folder of them')
    ap.add_argument('--release', action='store_true', help='count what must be done before release too')
    a = ap.parse_args(argv)
    bad = n = 0
    for f in drawings(a.path):
        n += 1
        if not os.path.isfile(f):
            print(f"DRAWING NOT READY: no such file: {f}")
            bad += 1
            continue
        items = check_pdf(f, a.release)
        bad += bool(items)
        print(f"DRAWING {'NOT READY' if items else 'READY'}: {os.path.basename(f)}: {len(items)} open item(s): {os.path.abspath(f)}")
        print(*lines(items, 99), sep='\n', end='\n' if items else '')
    if not n:
        print('no drawings found')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
