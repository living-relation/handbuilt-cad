"""Does this change alter how a drawing looks? Then the owner's own words must be on record.

    .venv/bin/python scripts/drawing_look.py                       compare with origin/main
    .venv/bin/python scripts/drawing_look.py --out DIR             also write before / after pictures, to show the owner
    .venv/bin/python scripts/drawing_look.py --base REF --head REF compare any two commits

Draws the samples in tests/look/samples.py with the drawing engine of the base and with this one, on the same machine, and
compares the pages point by point. Pages that differ, or a sample one of the two refuses, fail the run unless this change adds
a DECISIONS.md entry with a line part like:

    Drawing look: <what looks different>. The owner, 2026-12-26: "<their own words>"

The owner, 2026-12-26, about a drawing change nobody asked them about: "Never make a change like that without my permission".
A script can see that a quote is there, not that it is true: never write a quote you have not seen in the owner's own message.
It sees only what the samples show (a new kind of sheet needs a new sample), and not a newer matplotlib or build123d in uv.lock,
because both sides are drawn with the same one.
"""
import argparse
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = 'tests/look/samples.py'
NEEDS = ['drawing', 'examples/sheetmetal', 'tests/look']      # what a sample drawing is made from
DPI = 150
OK = re.compile(r'Drawing look: \S.*?[Tt]he owner,? \(?20\d\d-\d\d-\d\d[^"\n]*"[^"\n]{2,}"')


def git(*a):
    return subprocess.run(['git', *a], cwd=ROOT, check=True, capture_output=True).stdout


def tree(ref, to):
    """the drawing engine and samples of a commit (None: the files as they are now), unpacked in a folder. Never this PC's local.toml:
    a company name only one side has would look like a change."""
    if ref is None:
        for p in NEEDS: shutil.copytree(ROOT / p, Path(to) / p, ignore=shutil.ignore_patterns('__pycache__', 'out'))
        return Path(to)
    have = git('ls-tree', '-r', '--name-only', ref, '--', *NEEDS).decode().split('\n')
    paths = [p for p in NEEDS if any(f.startswith(p + '/') for f in have)]
    with tarfile.open(fileobj=io.BytesIO(git('archive', ref, *paths))) as t: t.extractall(to, filter='data')
    return Path(to)


def draw(samples, engine, out, names=()):
    r = subprocess.run([sys.executable, str(samples), str(engine), str(out), *names], capture_output=True, text=True)
    try: return json.loads(r.stdout.strip().split('\n')[-1])
    except ValueError: raise SystemExit(f'the samples did not run with {engine}:\n{r.stderr[-2000:]}')


def pages(pdf):
    import numpy as np
    import pymupdf
    with pymupdf.open(pdf) as d:
        for p in d:
            m = p.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
            yield np.frombuffer(m.samples, np.uint8).reshape(m.height, m.width)


def differences(name, old, new, out=None):
    """what differs between two PDFs, as lines to read; pictures of each changed page go to `out` (red: gone, blue: new)."""
    a, b = list(pages(old)), list(pages(new)); say = []
    if len(a) != len(b): say.append(f'{name}: {len(a)} sheets before, {len(b)} now')
    for i, (p, q) in enumerate(zip(a, b), 1):
        if p.shape == q.shape and (p == q).all(): continue
        if p.shape != q.shape: say.append(f'{name} sheet {i}: the sheet size changed'); continue
        y, x = (p != q).nonzero(); mm = lambda v: round(int(v) * 25.4 / DPI)
        say.append(f'{name} sheet {i}: differs between {mm(x.min())} and {mm(x.max())} mm from the left, {mm(y.min())} and {mm(y.max())} mm from the top')
        if out: picture(p, q, Path(out) / f'{name}_sheet{i}')
    return say


def picture(p, q, to):
    import numpy as np
    from PIL import Image
    to.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(p).save(f'{to}_before.png'); Image.fromarray(q).save(f'{to}_after.png')
    Image.fromarray(np.dstack([q, np.minimum(p, q), p])).save(f'{to}_marked.png')      # ink only before: red; only after: blue


def compare(base, head, out=None, names=()):
    """the lines that say how the samples of two trees differ. The base's samples are used, so a change to a sample is not a change of look."""
    use = lambda t: t / SAMPLES
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp); first = next(use(t) for t in (base, head, ROOT) if use(t).is_file())
        old, new = draw(first, base, tmp / 'old', names), draw(first, head, tmp / 'new', names)
        both = sorted(set(old['failed']) & set(new['failed']))
        if both and first == use(base) != use(head):      # a sample the base itself refuses: this change may have mended the sample
            for r, engine, d in ((old, base, 'old'), (new, head, 'new')):
                again = draw(use(head), engine, tmp / d, both)
                r['failed'] = {k: v for k, v in r['failed'].items() if k not in both} | again['failed']; r['built'] += again['built']
        say = []
        for n in sorted({*old['built'], *old['failed'], *new['built'], *new['failed']}):
            if n in old['failed'] and n in new['failed']: raise SystemExit(f"sample {n} can't be drawn, so nothing is compared; mend it in {SAMPLES}: {new['failed'][n]}")
            if n in new['failed']: say.append(f"{n}: was drawn before, is refused now ({new['failed'][n]})")
            elif n in old['failed']: say.append(f"{n}: was refused before ({old['failed'][n]}), is drawn now")
            else: say += differences(n, tmp / 'old' / f'{n}.pdf', tmp / 'new' / f'{n}.pdf', out)
    return say


def allowed(base, head=None):
    """the added DECISIONS.md lines that name the change of look and quote the owner."""
    diff = git('diff', '--unified=0', base, *([head] if head else []), '--', 'DECISIONS.md').decode('utf-8')
    return [ln[1:] for ln in diff.split('\n') if ln.startswith('+') and OK.search(ln)]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--base', default='origin/main'); ap.add_argument('--head', help='a commit; else the files as they are now')
    ap.add_argument('--out', help='folder for before, after and marked pictures')
    ap.add_argument('--only', nargs='+', default=(), metavar='SAMPLE', help='these samples only, for a quick look')
    a = ap.parse_args(argv)
    base = git('merge-base', a.base, a.head or 'HEAD').decode().strip()
    changed = git('diff', '--name-only', base, *([a.head] if a.head else []), '--', *NEEDS).decode().split()
    if not a.head: changed += git('ls-files', '-o', '--exclude-standard', '--', *NEEDS).decode().split()
    if all(f.endswith('.md') for f in changed): print('drawing look: no drawing code changed'); return 0
    with tempfile.TemporaryDirectory() as t:
        say = compare(tree(base, Path(t) / 'base'), tree(a.head, Path(t) / 'head'), a.out, a.only)
    if not say: print('drawing look: every sample drawing comes out the same'); return 0
    print('drawing look: these sample drawings come out different:\n  ' + '\n  '.join(say))
    ok = allowed(base, a.head)
    if ok: print('the owner asked for it or said yes:\n  ' + '\n  '.join(s[:300] for s in ok)); return 0
    print('\nNo entry in DECISIONS.md quotes the owner for this. Ask the owner first, with before and after pictures (--out DIR). After '
          'their yes, add to the decision:\n  Drawing look: <what looks different>. The owner, <YYYY-MM-DD>: "<their own words>"\n'
          'Did not mean to change the look? Then mend the change.')
    return 1


if __name__ == '__main__':
    sys.exit(main())
