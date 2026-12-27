"""Rev letters, clerical decimals and the per-model rev log (REVLOG.md).

Rules, see DRAWING-RULES.md:
- Letters run A..Z skipping I, L, O, Q, then AA, AB ... (same skips), like spreadsheet columns.
- A model change bumps the letter and resets the decimal (C.02 -> D).
- A drawing-only change that doesn't affect fit, form or function is a clerical rev: C -> C.01 -> C.02.
- The rev log lists one row per PR / release. Clerical revs are never listed. Rev A is always "Initial".
- Dates are dd/mm/yy.
"""
import os, re, datetime
from collections import namedtuple

LETTERS = [c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if c not in "ILOQ"]   # 22 usable letters
_IDX = {c: i for i, c in enumerate(LETTERS)}
N = len(LETTERS)

RevEntry = namedtuple("RevEntry", "rev desc by date ecr", defaults=("",))
# ecr: the engineering change request number that asked for this letter (the owner, 2026-12-26: "Add to the Rev table in
# the drawing template. First column ECR number"). '' where there is none (a personal project): the cell stays blank.
REVLOG_NAME = "REVLOG.md"
REVLOG_MAX_ROWS = 6          # rows shown on the drawing; oldest dropped first


# ---------------- letters ----------------
def index_to_letter(n):
    """0 -> A, 21 -> Z, 22 -> AA, 23 -> AB ... (bijective base 22 over the allowed letters)."""
    if n < 0: raise ValueError("rev index must be >= 0")
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, N)
        s = LETTERS[r] + s
    return s

def letter_to_index(s):
    s = s.strip().upper()
    if not is_valid_letter(s): raise ValueError(f"not a valid rev letter: {s!r} (A-Z, no I/L/O/Q)")
    n = 0
    for c in s: n = n * N + _IDX[c] + 1
    return n - 1

def is_valid_letter(s):
    return bool(s) and all(c in _IDX for c in s.strip().upper())

def next_letter(s):
    return index_to_letter(letter_to_index(s) + 1)

def letter_from_release_count(n):
    """1 release -> A, 2 -> B ... (for back-filling letters by counting past releases)."""
    if n < 1: raise ValueError("release count must be >= 1")
    return index_to_letter(n - 1)


# ---------------- full revs (letter + clerical decimal) ----------------
_REV_RE = re.compile(r"^\s*([A-Za-z]+)(?:\.(\d{1,3}))?\s*$")

def parse_rev(rev):
    """'C' -> ('C', 0); 'C.01' -> ('C', 1)."""
    m = _REV_RE.match(str(rev))
    if not m: raise ValueError(f"bad rev {rev!r}: a revision is letters, optionally with a clerical decimal (C, C.01)")
    if not is_valid_letter(m.group(1)): raise ValueError(skipped_letter_message(m.group(1)))
    return m.group(1).upper(), int(m.group(2) or 0)

_PREV_OF_SKIPPED = {'I': 'H', 'L': 'K', 'O': 'N', 'Q': 'P'}

def skipped_letter_message(s):
    """plain error for a letter that is never used: 'L is not a revision letter (I, L, O and Q are skipped); after K comes M'."""
    s = str(s).strip().upper()
    msg = f"{s} is not a revision letter (I, L, O and Q are skipped)"
    bad = [i for i, c in enumerate(s) if c in _PREV_OF_SKIPPED]
    if bad == [len(s) - 1] and is_valid_letter(s[:-1] or 'A'):
        before = s[:-1] + _PREV_OF_SKIPPED[s[-1]]
        msg += f"; after {before} comes {next_letter(before)}"
    return msg

def format_rev(letter, clerical=0):
    return letter.upper() if not clerical else f"{letter.upper()}.{clerical:02d}"

def is_clerical(rev):
    try: return parse_rev(rev)[1] > 0
    except ValueError: return False

def base_letter(rev):
    return parse_rev(rev)[0]

def bump_clerical(rev):
    """Drawing-only change (no fit/form/function impact): C -> C.01, C.01 -> C.02."""
    l, c = parse_rev(rev); return format_rev(l, c + 1)

def bump_model(rev):
    """Model change: next letter, decimal reset. C.02 -> D, Z -> AA."""
    return next_letter(parse_rev(rev)[0])

def rev_key(rev):
    l, c = parse_rev(rev); return (letter_to_index(l), c)


# ---------------- dates ----------------
class AmbiguousDate(Exception):
    """a slash date with a four-digit year whose first two numbers can each be the day or the month. Not a ValueError on
    purpose: the places that pass over an unreadable date must not pass over this one, it stops the run."""


def to_ddmmyy(d):
    """date / datetime / 'YYYY-MM-DD' / 'dd/mm/yy' / 'dd/mm/yyyy' -> 'dd/mm/yy'. A two-digit year is always
    day/month, as every old log is. A four-digit year is read the one way it can be (25/03/2026, 03/25/2026); when both
    numbers are 12 or less and differ it raises AmbiguousDate."""
    if d is None or d == "": return ""
    if isinstance(d, (datetime.date, datetime.datetime)): return d.strftime("%d/%m/%y")
    s = str(d).strip()
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", s)
    if m: return datetime.date(int(m[1]), int(m[2]), int(m[3])).strftime("%d/%m/%y")
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})$", s)
    if m:
        y = int(m[3]); y = y + 2000 if y < 100 else y
        a, b = int(m[1]), int(m[2])
        if len(m[3]) == 4:
            # the sheet now prints month first with a four-digit year (to_mmddyyyy), so a typed nn/nn/yyyy may be
            # either order. One that reads only one way is read that way; one that reads both ways stops.
            if a <= 12 and b <= 12 and a != b:
                raise AmbiguousDate(f"the date {s} can be read two ways ({a} is the day or the month): "
                                    f"write the date as year-month-day, like {y:04d}-{b:02d}-{a:02d} or {y:04d}-{a:02d}-{b:02d}")
            if b > 12 and a <= 12: a, b = b, a
        return datetime.date(y, b, a).strftime("%d/%m/%y")
    raise ValueError(f"unrecognised date {d!r} (use dd/mm/yy)")


def to_mmddyyyy(d):
    """a rev log date as the drawing's revision table prints it: MM/DD/YYYY, always two digits, two digits, four digits
    (the owner, 2026-12-26: "revision table month day year. Two digits two digits four digits always. So it must include zeros
    for single digit days and months"; DRAWING-RULES 8). The rev log file itself keeps its dd/mm/yy (or YYYY-MM-DD) dates, read
    as before, so no old row changes its day. '' stays ''; text that is no date is printed as it stands."""
    try: s = to_ddmmyy(d)
    except ValueError: return str(d)
    return datetime.datetime.strptime(s, "%d/%m/%y").strftime("%m/%d/%Y") if s else ""


# ---------------- REVLOG.md ----------------
HEADER = """# REVLOG{title}

Rev log for this model and its drawing. One row per PR or release, never per edit.
Clerical revs (C.01, C.02 ...) are not listed. Rev A is always "Initial". Date is dd/mm/yy.
The drawing's rev log table (sheet 1, top right) is generated from this file.

| Rev | Description | By | Date | ECR |
|-----|-------------|----|------|-----|
"""

def revlog_candidates(step_path, pn=None):
    """Where a model's rev log may live, in order: <step stem>.REVLOG.md, <part no>.REVLOG.md
    (both work in folders holding several models), then REVLOG.md when the folder holds only this one STEP."""
    d = os.path.dirname(os.path.abspath(step_path)); stem = os.path.splitext(os.path.basename(step_path))[0]
    c = [os.path.join(d, f"{stem}.{REVLOG_NAME}")]
    if pn: c.append(os.path.join(d, f"{pn}.{REVLOG_NAME}"))
    steps = [f for f in os.listdir(d) if f.lower().endswith((".step", ".stp"))] if os.path.isdir(d) else []
    if len(steps) <= 1: c.append(os.path.join(d, REVLOG_NAME))
    return c

def find_revlog(step_path, explicit=None, pn=None):
    """Explicit path, else the first existing revlog_candidates(). Returns path or None."""
    if explicit: return explicit if os.path.exists(explicit) else None
    if not step_path: return None
    for p in revlog_candidates(step_path, pn):
        if os.path.exists(p): return p
    return None

def read_revlog(path):
    """All rows in file order (oldest first). Example/header/separator rows are skipped."""
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s.startswith("|"): continue
            cells = [c.strip() for c in s.strip("|").split("|")]
            if len(cells) < 4: continue
            if cells[0].lower() == "rev" or set(cells[0]) <= set("-: "): continue
            out.append(RevEntry(cells[0].upper(), cells[1], cells[2], cells[3], cells[4] if len(cells) > 4 else ""))
    return out

def write_revlog(path, entries, title=""):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(HEADER.format(title=f" - {title}" if title else ""))
        for e in entries:
            f.write(f"| {e.rev} | {e.desc.replace('|', '/')} | {e.by} | {to_ddmmyy(e.date)} | {e.ecr} |\n")

# ---------------- release records (where a letter's date comes from) ----------------
class ReleaseDateError(ValueError):
    """A rev-log date does not match that letter's release record."""

_REVDIR_RE = re.compile(r"^rev([A-Z]+)(?:\.\d{2})?$")
_SUMMARY_DATE_RE = re.compile(r"^\s*-\s*(Released|Created):\s*(\S+)", re.I | re.M)
RELEASES_NAME = "RELEASES.json"
APPROVALS_NAME = "APPROVALS.json"   # sparkCAD approval dates, {"B": "2026-11-20"}: release and approval are one event

def _summary_date(summary):
    """The release date in a version folder's SUMMARY.md: a '- Released:' line wins over the '- Created:' line
    that tools/rev.py writes when it files the version. None when neither holds a date."""
    try: txt = open(summary, encoding="utf-8").read()
    except OSError: return None
    found = {k.lower(): v for k, v in _SUMMARY_DATE_RE.findall(txt)}
    for k in ("released", "created"):
        if k in found:
            try: return to_ddmmyy(found[k])
            except ValueError: continue
    return None

def release_records(revlog_path, pn=None, approvals=None):
    """{letter: (dd/mm/yy, source)}: each full letter's release date from its release record.
    - A part in sparkCAD: release and approval are one event, so the sparkCAD approval date IS the release record
      (DRAWING-RULES 12a; the owner 2026-12-21). It comes from `approvals` ({letter: date}, spec 'approval_dates', passed
      on by SR Drawing or the agent from sparkCAD) or an approvals file beside the rev log, `<part no>.APPROVALS.json` /
      `APPROVALS.json`. An approval date wins over every other record for its letter.
    - Version folders (publish-to-models layout): rev<LETTER>/SUMMARY.md in the job folder that holds the rev log's
      version folder (or in the rev log's own folder). Clerical rev<LETTER>.NN folders are not releases.
    - A release manifest beside the rev log, `<part no>.RELEASES.json` or `RELEASES.json`: {"B": "2026-11-20", ...},
      for projects whose release register lives elsewhere (a repo, a PDM). A version folder wins over the manifest.
    Letters with no record are left out (they cannot be checked)."""
    out = {}
    if not revlog_path:
        for k, v in (approvals or {}).items():
            l, c = parse_rev(k)
            if not c: out[l] = (to_ddmmyy(v), "sparkCAD approval")
        return out
    d = os.path.dirname(os.path.abspath(revlog_path))
    base = os.path.basename(revlog_path)
    if pn is None and base.endswith(f".{REVLOG_NAME}"): pn = base[:-len(REVLOG_NAME) - 1]
    for name in ([f"{pn}.{RELEASES_NAME}"] if pn else []) + [RELEASES_NAME]:
        mp = os.path.join(d, name)
        if os.path.isfile(mp):
            import json
            for k, v in (json.load(open(mp, encoding="utf-8")) or {}).items():
                l, c = parse_rev(k)
                if not c: out[l] = (to_ddmmyy(v), mp)
            break
    roots = [d]
    if _REVDIR_RE.match(os.path.basename(d)): roots.insert(0, os.path.dirname(d))
    for root in roots:
        try: kids = os.listdir(root)
        except OSError: continue
        for k in kids:
            m = re.match(r"^rev([A-Z]+)$", k)
            if not m or not is_valid_letter(m.group(1)): continue
            sm = os.path.join(root, k, "SUMMARY.md")
            dt = _summary_date(sm) if os.path.isfile(sm) else None
            if dt: out[m.group(1)] = (dt, sm)
    for name in ([f"{pn}.{APPROVALS_NAME}"] if pn else []) + [APPROVALS_NAME]:      # sparkCAD approvals win
        ap = os.path.join(d, name)
        if os.path.isfile(ap):
            import json
            for k, v in (json.load(open(ap, encoding="utf-8")) or {}).items():
                l, c = parse_rev(k)
                if not c: out[l] = (to_ddmmyy(v), ap)
            break
    for k, v in (approvals or {}).items():
        l, c = parse_rev(k)
        if not c: out[l] = (to_ddmmyy(v), "sparkCAD approval")
    return out

def date_problems(entries, records):
    """One line per logged full letter whose date differs from its release record (empty = clean)."""
    out = []
    for e in entries:
        try: l, c = parse_rev(e.rev)
        except ValueError: continue
        if c or l not in records: continue
        try: got = to_ddmmyy(e.date)
        except ValueError: got = str(e.date)
        want, src = records[l]
        if got != want:
            out.append(f"rev {l}: rev log says {got or 'no date'}, release record says {want} ({src})")
    return out

def add_release(path, rev, desc, by=None, date=None, title="", records=None, ecr=None):
    """Record one release. Clerical revs are refused (not logged). If the letter is already logged
    (several edits in one PR / session), the existing row is updated instead of adding a new one.
    `by` = the initials of the person who REQUESTED the change (never an agent or tool name); None = the
    requester's initials from settings (env DRAWING_INITIALS / ~/.drawing-initials; prompts a human, stops an agent).
    Date: the letter's release record (`release_records`, or `records` = {letter: date}) when it has one, and a typed
    `date` that differs from it raises ReleaseDateError; with no record, the typed date or today. Older rows whose
    dates differ from their records raise too, so one date can never be stamped on a run of letters.
    `ecr`: the change request number for this letter; None keeps the number the letter's row already has."""
    import settings as _S
    by = _S.check_initials(by) if by else _S.requester_initials()
    l, c = parse_rev(rev)
    if c: raise ValueError(f"{rev} is a clerical rev; clerical revs are not listed in the rev log")
    entries = read_revlog(path) if os.path.exists(path) else []
    if l == "A": desc = "Initial"
    if records is None:
        rec = release_records(path)
    else:
        rec = {}
        for k, v in records.items():
            kl, kc = parse_rev(k)
            if not kc: rec[kl] = (to_ddmmyy(v), "records")
    bad = date_problems([x for x in entries if x.rev != l], rec)     # this letter's own row is rewritten below
    if l in rec:
        if date not in (None, "") and to_ddmmyy(date) != rec[l][0]:
            bad.append(f"rev {l}: typed date {to_ddmmyy(date)}, release record says {rec[l][0]} ({rec[l][1]})")
        date = rec[l][0]
    if bad:
        raise ReleaseDateError(f"{path}: rev log dates must come from each letter's release record: " + "; ".join(bad))
    date = to_ddmmyy(date or datetime.date.today())
    if ecr is None: ecr = next((x.ecr for x in reversed(entries) if x.rev == l), "")
    e = RevEntry(l, desc, by, date, str(ecr).strip())
    logged = [x.rev for x in entries if not is_clerical(x.rev)]
    latest = max(logged, key=letter_to_index) if logged else None
    if latest and letter_to_index(l) < letter_to_index(latest):
        raise ValueError(f"rev {l} is older than the latest logged rev {latest}")
    if l == latest:                       # same release (several edits in one PR / session): update its row
        i = max(k for k, x in enumerate(entries) if x.rev == l); entries[i] = e
    else:
        entries.append(e)
    write_revlog(path, entries, title)
    return entries

def table_rows(entries, max_rows=REVLOG_MAX_ROWS):
    """Rows for the drawing table: clerical revs dropped, one row per letter (latest wins),
    sorted oldest -> newest, Rev A forced to 'Initial', dates normalised, only the newest max_rows kept."""
    by_letter = {}
    for e in entries:
        try: l, c = parse_rev(e.rev)
        except ValueError: continue
        if c: continue
        by_letter[l] = RevEntry(l, "Initial" if l == "A" else e.desc, e.by, to_ddmmyy(e.date), e.ecr)
    rows = sorted(by_letter.values(), key=lambda e: letter_to_index(e.rev))
    return rows[-max_rows:] if max_rows else rows

def drawn_by(entries):
    """DRAWN = the BY of Rev A (never changes). None when the log has no Rev A row."""
    a = [e for e in entries if e.rev.strip().upper() == "A"]
    return a[0].by.strip() if a else None

def initials_problems(entries):
    """Rule violations in a full rev log (oldest first): blank / agent-or-tool names in BY, and no Rev A row.
    Returns a list of strings; empty = clean."""
    import settings as _S
    out = []
    for e in entries:
        why = _S.bad_initials(e.by)
        if why:
            out.append(f"rev {e.rev}: BY {why}")
    if entries and drawn_by(entries) is None:
        out.append("no Rev A row, so DRAWN is unknown")
    return out

def from_spec_revs(revs):
    """Legacy spec 'revs' tuples (rev, desc, date, by) -> RevEntry list."""
    return [RevEntry(r[0], r[1], r[3] if len(r) > 3 else "", r[2] if len(r) > 2 else "") for r in (revs or [])]

def check_letter_matches(drawing_rev, rows):
    """The model drives the letter and the drawing matches: the title-block rev letter (ignoring any
    clerical decimal) must equal the newest rev-log letter."""
    if not rows or drawing_rev in (None, ""): return
    dl = base_letter(drawing_rev); ml = rows[-1].rev
    if dl != ml:
        raise ValueError(f"title block rev {drawing_rev} does not match the newest rev log entry {ml}; "
                         "the model drives the letter - update REVLOG.md or the spec rev")
