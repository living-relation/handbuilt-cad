"""What takes a full revision letter, checked against the drawing's last issue (DRAWING-RULES 4, 5, 33; CAD-RULES 2, 18).

Every check report keeps `rev_record`: the material, finish, tolerances, threads, process, welds and BOM rows that revision
was issued with. The next build compares itself with the last issue it can find:
  same letter (C -> C.01, or C built again after it was filed) with any of those changed    the drawing is refused,
      unless the job has no approval step and that letter was made today: one letter a day (DRAWING-RULES 4a)
  a new letter, and a BOM row changed with no triangle beside it                            the drawing is refused
The owner, 2026-12-19, on what a clerical rev is: "no model changes, no bom part number, qty, material, or finish changes, no
physical properties of the design changing, no changes to fit, form, or function of the design".
Faces are compared by tools/checks/step_diff.py, not here.

The last issue is the newest of: spec `previous_checks` (a path; always wins), the report this build replaces, and the reports
in the version folders beside this one (rev<LETTER>[.NN]/, also their drawings/). None found: listed, nothing is guessed.
spec `rev_same_ok: [{'what': 'finish', 'item': 3, 'why': 'color only'}]` accepts one difference, with the reason; it is
printed in the report. A color on its own takes no letter.
"""
import datetime
import json
import os
import re

import revs as R
from bomcheck import words

SAME_DAY = 'same day: one letter a day where nobody approves (DRAWING-RULES 4a)'
FOLDER = re.compile(r'rev[A-Z]+(\.\d{2})?$')
FIELDS = ('material', 'finish', 'tolerances', 'threads', 'process', 'welds')
WELD_KEYS = ('kind', 'side', 'size', 'other_size', 'length', 'all_around', 'field', 'places', 'process', 'contour', 'angle', 'gap', 'other_angle')


class RevLetterError(ValueError):
    """the drawing keeps its letter though something changed that takes the next one, or a changed BOM row has no triangle."""


def finish_of(spec, notes=None):
    """the finish: spec 'finish', else the note that starts with FINISH."""
    if spec.get('finish'):
        import finishes
        return finishes.text(spec['finish'])
    return '; '.join(m.group(1) for n in notes or [] if (m := re.match(r'(?is)\s*FINISH\b\s*[:\-]?\s*(.+)', str(n))))


def _plain(v):
    """a value as text that compares the same whatever order its keys or tuples came in."""
    return words(json.dumps(v, sort_keys=True, default=str)) if v else ''


def record(spec, rev, tol=None, added=(), notes=None, items=None):
    """what this revision is issued with. items: the BOM rows (assembly) or cut list rows (weldment)."""
    d = dict(rev=str(rev), material='' if items is not None else str(spec.get('material') or ''), finish=finish_of(spec, notes),
             tolerances=[_plain(tol), sorted(str(a.get('text')) for a in added or []), _plain(spec.get('add_zeros'))],
             threads=_plain(spec.get('threads')), process=str(spec.get('process') or spec.get('weld_process') or ''),
             welds=sorted(_plain({k: w[k] for k in WELD_KEYS if w.get(k)}) for w in spec.get('welds') or []))
    if items is not None:
        d['bom'] = [dict(item=str(it.get('item')), pn=str(it.get('pn') or it.get('desc') or ''), qty=str(it.get('qty', 1)),
                         mfr=str(it.get('mfr') or ''), mat=str(it.get('mat') or it.get('stock') or '')) for it in items]
    return d


def differences(old, new):
    """[dict(what, was, now, item?)] between two records; a field only one of them has is not compared."""
    out = []
    for k in FIELDS:
        if k in old and k in new and _plain(old[k]) != _plain(new[k]):
            out.append(dict(what=k, was=old[k], now=new[k]))
    if 'bom' in old and 'bom' in new:
        a, b = ({words(r['pn']): r for r in d['bom']} for d in (old, new))
        gone = {r['item']: r for k, r in a.items() if k not in b}
        for k, r in b.items():
            if k not in a:
                was = gone.pop(r['item'], None)
                out.append(dict(what='part number', item=r['item'], was=was['pn'] if was else None, now=r['pn']))
                continue
            for f, what in (('qty', 'quantity'), ('mat', 'material or finish'), ('mfr', "maker's part number")):
                if words(a[k][f]) != words(r[f]):
                    out.append(dict(what=what, item=r['item'], was=a[k][f], now=r[f]))
        out += [dict(what='part removed', was=r['pn'], now=None) for r in gone.values()]
    return out


def _load(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _key(rev):
    try:
        letter, dec = R.parse_rev(rev)
    except ValueError:
        return None
    return R.letter_to_index(letter), dec


def _issues(ck, path):
    """the issue a report stands for: its own record, or the one it was compared with when it was itself refused."""
    if ck.get('rev_record') and not ck.get('rev_change_problems'):
        yield dict(record=ck['rev_record'], file=path)
    if (ck.get('rev_previous') or {}).get('record'):
        yield ck['rev_previous']


def previous(out_pdf, spec, rev, places=()):
    """the last issue to compare with: dict(record, file) or None."""
    own = os.path.abspath(os.path.splitext(out_pdf)[0] + '.checks.json')
    if spec.get('previous_checks'):
        ck = _load(spec['previous_checks'])
        if not ck.get('rev_record'):
            raise RevLetterError(f"{spec.get('pn')}: spec 'previous_checks' {os.path.basename(str(spec['previous_checks']))} has no "
                                 "revision record (it is missing, or was made before 2026-12-26)")
        return dict(record=ck['rev_record'], file=os.path.basename(str(spec['previous_checks'])))
    now, found = _key(rev), []
    for q in _issues(_load(own), os.path.basename(own)):
        if _key(q['record'].get('rev')) not in (None, now):      # its own letter again: a rebuild, not an earlier issue
            found.append(q)
    seen = set()
    for p in [out_pdf, *places]:
        d = os.path.dirname(os.path.abspath(str(p))) if p else ''
        for _ in range(4):
            if FOLDER.match(os.path.basename(d)) and os.path.dirname(d) not in seen and os.path.isdir(os.path.dirname(d)):
                job = os.path.dirname(d); seen.add(job)
                for ver in sorted(os.listdir(job)):
                    for sub in ('', 'drawings') if FOLDER.match(ver) else ():
                        at = os.path.join(job, ver, sub)
                        for f in sorted(os.listdir(at)) if os.path.isdir(at) else ():
                            full = os.path.join(at, f)
                            if f.endswith('.checks.json') and full != own:
                                ck = _load(full)
                                if words(ck.get('pn')) == words(spec.get('pn')) and ck.get('rev_record') and not ck.get('rev_change_problems'):
                                    found.append(dict(record=ck['rev_record'], file='/'.join(filter(None, (ver, sub, f)))))
            d = os.path.dirname(d)
    found = [q for q in found if (k := _key(q['record'].get('rev'))) is not None and k <= now]
    return max(found, key=lambda q: _key(q['record']['rev']), default=None)


def _accepted(spec, diff):
    for a in spec.get('rev_same_ok') or []:
        if words(a.get('what')) == words(diff['what']) and ('item' not in a or str(a['item']) == diff.get('item')):
            if not str(a.get('why') or '').strip():
                raise RevLetterError(f"{spec.get('pn')}: rev_same_ok {a}: say why this change takes no letter ('why')")
            return a['why']


def _say(d):
    short = lambda v: 'nothing' if v in (None, '', []) else repr(v if len(str(v)) < 60 else str(v)[:57] + '...')
    at = f"item {d['item']} " if d.get('item') else ''
    return f"{at}{d['what']}" + ('' if d['what'] in ('tolerances', 'welds', 'threads') else f" {short(d['was'])} -> {short(d['now'])}")


def report(out_pdf, spec, rev, tol=None, added=(), notes=None, items=None, revlog=None, triangles=True):
    """the checks.json entries: rev_record, rev_previous, rev_changes, rev_changes_accepted, rev_change_problems."""
    if _key(rev) is None:
        return {}
    pn = spec.get('pn'); new = record(spec, rev, tol, added, notes, items)
    prev = previous(out_pdf, spec, rev, (spec.get('file'), revlog))
    out = dict(rev_record=new, rev_previous=prev, rev_changes=[], rev_changes_accepted=[], rev_change_problems=[])
    if prev is None:
        if _key(rev) != (0, 0):
            print(f"NOTE: {pn}: rev {rev}: no earlier check report found, so nobody checked whether a material, quantity, finish, tolerance, "
                  "thread, process or weld changed since the last issue: give it in spec 'previous_checks' (DRAWING-RULES 5)")
        return out
    was = prev['record']['rev']; diffs = differences(prev['record'], new); out['rev_changes'] = diffs
    if not diffs:
        return out
    if R.base_letter(was) == R.base_letter(rev):
        ap = spec.get('_approval') or {}       # one letter a day where nobody approves (DRAWING-RULES 4a): today's letter takes today's changes
        today = (not ap.get('process') and not R.is_clerical(rev) and ap.get('revlog_date') == datetime.date.today().isoformat()) and SAME_DAY
        for d in diffs:
            why = _accepted(spec, d) or today
            if why: out['rev_changes_accepted'].append(dict(d, why=why))
            else: out['rev_change_problems'].append(f"{_say(d)}: takes the next full letter, {R.next_letter(R.base_letter(rev))}, on the model and the "
                                                    f"drawing (rev {was} was issued without it)")
        return out
    if not triangles:
        return out
    import revmarks as RM
    marks, _ = RM.load(spec, revlog)
    old, now = R.letter_to_index(R.base_letter(was)), R.letter_to_index(R.base_letter(rev))
    have = {str(m['bom']) for m in marks if 'bom' in m and old < R.letter_to_index(str(m['rev'])) <= now}
    for d in diffs:
        if d.get('item') and not have:      # one triangle beside the parts list stands for every row the letter changed (33)
            why = _accepted(spec, d)
            if why: out['rev_changes_accepted'].append(dict(d, why=why))
            else: out['rev_change_problems'].append(f"{_say(d)}: the parts list needs its triangle: rev_marks {{'rev': '{R.base_letter(rev)}', 'bom': {d['item']}}}")
    return out


def raise_if_problems(pn, ck):
    """stop after checks.json is written, like the other revision checks."""
    bad = ck.get('rev_change_problems') or []
    if bad:
        raise RevLetterError(f"{pn}: since rev {ck['rev_previous']['record']['rev']} (DRAWING-RULES 4, 5, 33): " + '; '.join(bad))
