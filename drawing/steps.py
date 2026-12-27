"""Install steps must add up (DRAWING-RULES 31a). A step view shows the parts already fitted (`base`), the parts this step
fits (`move`, `custom`) and nothing else, so a part that an earlier step fitted and a later step leaves out has vanished: the
package would pass with a lid nobody can fit. Each step is compared with what the steps before it fitted.

A step dict: no, title, base=[items in place], move=[(item, vec)], custom=[(item, shape, vec)], and now
  hide=[items]   fitted parts left out of this view on purpose; the cell prints NOT SHOWN: ITEM n, ...
  hide='rest'    every fitted part not in base is left out; the cell prints OTHER FITTED PARTS NOT SHOWN
  A row whose copies go in at different steps (four screws, two now and two later) names each copy in `custom`; the later
  step keeps the row in `base`, which draws the copies already fitted in their place (DRAWING-RULES 25a, 31a).
  restart=True   this step starts a new sequence (BOM rows put together apart), so nothing is carried into it. A sub-assembly
                 that is one BOM row is never built up here: its steps are on its own drawing (DRAWING-RULES 25a).

`<pdf>.checks.json`: `step_parts` (each step's fitted, new and hidden items) and `step_problems`:
  vanished         fitted by an earlier step, not shown here and not named in `hide`      (the drawing is refused)
  not_fitted_yet   shown in place here though no earlier step fitted it                  (the drawing is refused)
  fitted_again     this step fits a part an earlier step already fitted: a whole row (`move`) twice, or the same copy
                   (`custom`: the same solid, or one of the same size at the same place) twice. Copies of one row fitted
                   at different steps are not a problem                                   (listed)
  more_than_qty    the copies of a row fitted one by one come to more than the row holds  (listed)
  hidden_not_fitted `hide` names a part no earlier step fitted                            (listed)
"""
REFUSED = ('vanished', 'not_fitted_yet')
REST = 'rest'


class StepOrderError(ValueError):
    """the install steps cannot be built in the order drawn (DRAWING-RULES 31a)."""


def _new(st):
    return list(dict.fromkeys([i for i, _ in st.get('move', [])] + [i for i, _, _ in st.get('custom', [])]))


def _hide(st):
    h = st.get('hide')
    if h is None or h == []:
        return []
    if isinstance(h, str):
        if h.strip().lower() != REST:
            raise ValueError(f"step {st.get('no')}: 'hide' is {h!r}: use a list of items or '{REST}' (DRAWING-RULES 31a)")
        return REST
    return list(dict.fromkeys(h))


def hidden_line(st):
    """the words a step cell prints for the fitted parts it leaves out, or None."""
    h = _hide(st)
    if h == REST:
        return 'OTHER FITTED PARTS NOT SHOWN'
    return 'NOT SHOWN: ITEM ' + ', '.join(str(i) for i in h) if h else None


def _copy(s):
    """what makes a copy of a row the same copy: its size and place, else the object itself."""
    try:
        c = s.center()
        return (round(c.X, 2), round(c.Y, 2), round(c.Z, 2), round(s.volume, 1))
    except Exception:
        return ('id', id(s))


def _holds(items):
    """{item: how many copies its row holds}: the larger of its qty and its modeled solids; rows that say neither are left out."""
    out = {}
    for it in items or []:
        try:
            q = int(it.get('qty'))
        except (TypeError, ValueError):
            q = 0
        n = max(q, len(it.get('shapes') or []))
        if n > 0:
            out[it.get('item')] = n
    return out


def check(groups, items=None):
    """(step_parts, step_problems) for a spec's stage_sheets groups, steps in the order drawn. `items` (the BOM rows) lets
    the copies of a row fitted one by one be counted against what the row holds."""
    parts = []; probs = []; fitted = []; first = True
    holds = _holds(items); whole = set(); copies = {}      # rows fitted as a row (`move`); {item: copies fitted one by one}
    for st in (s for g in groups or [] for s in g):
        no = st.get('no'); base = list(dict.fromkeys(st.get('base', []))); new = _new(st); hide = _hide(st)
        moves = [i for i, _ in st.get('move', [])]; cust = list(st.get('custom', []))
        if st.get('restart'):
            fitted = []; first = True; whole = set(); copies = {}
        add = lambda kind, items: probs.append(dict(step=no, problem=kind, items=items)) if items else None
        if not first:
            shown = set(base) | set(new)
            # a row with copies already fitted that only gets one more copy here is drawn as that one copy: the rest vanish
            left = {i for i, _, _ in cust if i in fitted and i not in base and i not in moves}
            if hide != REST:
                add('vanished', [i for i in fitted if (i not in shown or i in left) and i not in hide])
            add('not_fitted_yet', [i for i in base if i not in fitted])
            add('hidden_not_fitted', [i for i in (hide if hide != REST else []) if i not in fitted])
        again = {i for i in moves if i in fitted or i in base or any(i == c[0] for c in cust)}; over = set()
        for i, s, _ in cust:
            k = _copy(s); got = copies.setdefault(i, set())
            if i in whole or k in got:
                again.add(i)
            else:
                got.add(k)
                if i in holds and len(got) > holds[i]:
                    over.add(i)
        add('fitted_again', [i for i in new if i in again])
        add('more_than_qty', [i for i in new if i in over])
        whole.update(moves)
        hidden = [i for i in fitted if i not in base and i not in new] if hide == REST else [i for i in hide if i in fitted]
        parts.append(dict(step=no, fitted=base, new=new, hidden=hidden))
        fitted = list(dict.fromkeys(fitted + base + new)); first = False
    return parts, probs


def report(pn, groups, items=None):
    """the check-report fields, with a WARNING line for each problem."""
    parts, probs = check(groups, items)
    for p in probs:
        print(f"WARNING: {pn}: step {p['step']}: {p['problem']} item(s) {p['items']} (DRAWING-RULES 31a)")
    return dict(step_parts=parts, step_problems=probs)


def raise_if_problems(pn, ck):
    bad = [p for p in ck.get('step_problems', []) if p['problem'] in REFUSED]
    if bad:
        p = bad[0]
        why = ("an earlier step fitted them and this step neither shows them nor names them in 'hide'" if p['problem'] == 'vanished'
               else "this step shows them in place but no earlier step fitted them")
        raise StepOrderError(f"{pn}: the install steps do not add up ({len(bad)} problem(s)). First: step {p['step']}, item(s) "
                             f"{p['items']}: {why}. Add them to the step's 'base', name them in its 'hide' (the sheet then says "
                             "NOT SHOWN), fit them in an earlier step, or mark the first step of rows put together apart "
                             "'restart': True (DRAWING-RULES 31a)")
