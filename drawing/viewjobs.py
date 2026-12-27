"""Slow assembly drawings: draw several views at once, and draw again only the views whose parts changed.

Nearly all the time of a big assembly drawing goes into its views (which line hides which). The views do not depend on each other,
and a view of the same parts from the same side always gives the same lines, so both can be saved without changing the drawing.

    spec 'speed'   not set    views are drawn one after the other. When what is left would take over ASK_MINUTES, the build stops with
                              SpeedQuestion: ask the user, set the answer, run again (the views drawn so far are kept for a yes)
                   'fast'     the user said yes: several views at once, and views kept from an earlier build are used again
                   'normal'   the user said no: one after the other, nothing kept or reused, never asked again
    HBCAD_DRAW_SPEED          the same answer for a run whose spec does not say

How many at once is read from the computer before each start (tools/job_budget.py: free cores and free memory, a reserve left for other
programs; inside a tools/job_run.py job, that job's own share). Each view runs in its own process, which gives its memory back when it
is done. A view that fails there is drawn the ordinary way.

Kept views: one small file each, lines only, under ~/.cache/handbuilt-cad/views (Windows: %LOCALAPPDATA%\\handbuilt-cad\\views; or
HBCAD_VIEWS_HOME). The name is a fingerprint of the parts' exact shape and place, the side it is seen from, the display mode and the
engine itself, so a changed part or a changed engine never finds an old view. The oldest go when there are over KEEP_MB or KEEP_DAYS old.
"""
import contextlib
import hashlib
import importlib.metadata
import io
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASK_MINUTES = 10          # a drawing with less than this left is not worth a question
KEEP_MB, KEEP_DAYS = 1000, 60
GB = 1024 ** 3
WORKER_MB, MB_PER_FACE = 500, 0.15      # first guess of what one view's process takes; what finished views really took replaces it
CHECK_S = 15              # how often the computer is asked again what is free
SPEEDS = ('fast', 'normal')
_RUN = None               # the drawing being built (Run), None outside one


class SpeedQuestion(ValueError):
    """this drawing is slow and can be made faster: ask the user on a decision card, then run again with the answer in spec
    'speed'. .choices = the card's choices, .minutes = what is left at the ordinary speed."""
    def __init__(self, pn, minutes, workers):
        self.key, self.minutes, self.workers = 'speed', minutes, workers
        how = f"draw up to {workers} views at once and " if workers > 1 else ""
        self.choices = [f"fast ({how}keep the finished views, so next time only changed ones are drawn)", "normal (one view after the other, as always)"]
        super().__init__(f"{pn}: this drawing needs about {minutes:.0f} more minutes. It can go faster and comes out the same. Ask the user "
                         f"(decision card), then set spec 'speed' and run again; the views drawn so far are kept. Choices: {'; '.join(self.choices)}")


def answer(spec):
    """'fast', 'normal' or None (not asked yet)."""
    a = str(spec.get('speed') or os.environ.get('HBCAD_DRAW_SPEED') or '').strip().lower() or None
    if a not in (None, *SPEEDS): raise ValueError(f"speed {a!r}: use one of {', '.join(SPEEDS)}")
    return a


def home():
    h = os.environ.get('HBCAD_VIEWS_HOME')
    if h: return Path(h)
    local = os.environ.get('LOCALAPPDATA') if os.name == 'nt' else None
    return Path(local) / 'handbuilt-cad' / 'views' if local else Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache') / 'handbuilt-cad' / 'views'


# ---------------------------------------------------------------- one view: its fingerprint and its file
_ENGINE = None


def _engine():
    """a fingerprint of everything that turns a shape into lines."""
    global _ENGINE
    if _ENGINE is None:
        h = hashlib.sha256()
        for f in ('dwg.py', 'viewjobs.py'): h.update((HERE / f).read_bytes())
        for p in ('build123d', 'cadquery-ocp-novtk', 'cadquery-ocp', 'numpy', 'shapely'):
            try: h.update(f'{p} {importlib.metadata.version(p)};'.encode())
            except importlib.metadata.PackageNotFoundError: pass
        _ENGINE = h.hexdigest()
    return _ENGINE


def _brep(shape):
    """the exact shape as bytes, without any display mesh it may carry."""
    from OCP.BinTools import BinTools, BinTools_FormatVersion as V
    b = io.BytesIO(); BinTools.Write_s(shape.wrapped, b, False, False, V.BinTools_FormatVersion_VERSION_4)
    return b.getvalue()


def _how(view, defl, soft_deg, mode):
    import dwg
    cam, up = dwg.VIEWDIR[view] if isinstance(view, str) else view
    return dict(view=view if isinstance(view, str) else None, cam=[float(x) for x in cam], up=[float(x) for x in up], defl=float(defl), soft=float(soft_deg), mode=dwg.view_mode(mode), facets=bool(dwg.REAL_FACETS[0]))


def _name(brep, how):
    how = {k: v for k, v in how.items() if k != 'view'}      # what a view is called changes no line
    return hashlib.sha256((_engine() + json.dumps(how, sort_keys=True)).encode() + brep).hexdigest()[:40]


def _write(path, result, stats, said='', peak=0):
    import numpy as np
    vis, hid, _, tan = result; groups = (vis, hid, tan); every = [np.asarray(p, float).reshape(-1, 2) for g in groups for p in g]
    meta = dict(counts=[len(g) for g in groups], stats={k: v for k, v in stats.items() if k != 'view'}, said=said, peak=peak)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'{path.stem}.{os.getpid()}.tmp')
    with open(tmp, 'wb') as f:
        np.savez(f, points=np.vstack(every) if every else np.zeros((0, 2)), sizes=np.array([len(p) for p in every], int),
                 meta=np.array(json.dumps(meta, default=lambda v: v.item())))
    os.replace(tmp, path)


def _read(path):
    """((visible, hidden, tangent lines), meta), or None when there is no such file or it can't be read."""
    import numpy as np
    try:
        with np.load(path, allow_pickle=False) as z: pts, sizes, meta = z['points'], z['sizes'], json.loads(str(z['meta']))
        lines = [p.copy() for p in np.split(pts, np.cumsum(sizes)[:-1])] if len(sizes) else []
        a, b, c = meta['counts']
        if len(lines) != a + b + c: return None
        return (lines[:a], lines[a:a + b], lines[a + b:]), meta
    except (OSError, ValueError, KeyError, EOFError): return None
    except Exception as e:      # a damaged zip has its own error types; the view is simply drawn again
        print(f"NOTE: a kept view could not be read ({type(e).__name__}); drawn again"); return None


def prune(folder=None, now=None):
    """delete kept views that are old, and the oldest ones over the size limit. Only files this module writes."""
    folder = folder or home(); now = now or time.time(); left = KEEP_MB * 1e6
    try: files = sorted(((f.stat().st_mtime, f.stat().st_size, f) for p in ('*.view', '*.tmp') for f in folder.glob(p)), reverse=True)
    except OSError: return
    for when, size, f in files:
        left -= size
        if left < 0 or now - when > KEEP_DAYS * 86400 or (f.suffix == '.tmp' and now - when > 86400):
            with contextlib.suppress(OSError): f.unlink()


# ---------------------------------------------------------------- how many at once
def _budget(running=0, ram=0):
    """(views that may run at once, bytes of memory they may take together), from what the computer has free now."""
    tools = str(HERE.parent / 'tools')
    if tools not in sys.path: sys.path.append(tools)
    try: import job_budget
    except ImportError: return 1, 0
    job = os.environ.get('HBCAD_RUN_DIR')      # inside a job_run.py job: its share was handed out already
    if job and os.environ.get('OMP_NUM_THREADS', '').isdigit():
        try: return int(os.environ['OMP_NUM_THREADS']), int(json.loads((Path(job) / 'status.json').read_text())['ram_bytes'])
        except (OSError, ValueError, KeyError, TypeError): pass
    b = job_budget.compute(job_budget.snapshot(max(1, running)), running, ram)      # at least 1: this build itself, which waits meanwhile
    return b.threads_total, b.ram_free + ram


def _memory(p):
    """bytes a running process holds now, 0 when that can't be read."""
    try:
        import psutil
        return psutil.Process(p.pid).memory_info().rss
    except Exception: return 0


# ---------------------------------------------------------------- a drawing being built
class Run:
    def __init__(self, pn, speed, wanted):
        """wanted: [(shape, view, mode)] of every view the drawing will ask for."""
        self.pn, self.speed, self.wanted, self.folder = pn, speed, wanted, home()
        self.done, self.took, self.drawn, self.reused, self.at_once = [], 0.0, 0, 0, 0

    def prefetch(self):
        """draw the views that are not kept yet, several at once."""
        import dwg
        todo = {}
        for shape, view, mode in self.wanted:
            how = _how(view, dwg.view_defl(shape), dwg.SOFT_EDGE_DEG, mode); brep = _brep(shape); path = self.folder / (_name(brep, how) + '.view')
            if _read(path) is None: todo[path] = (brep, how, len(shape.faces()))
            else:
                self.reused += 1
                with contextlib.suppress(OSError): os.utime(path)      # used again: not the oldest any more
        if len(todo) > 1: self._draw(sorted(todo.items(), key=lambda t: -t[1][2]))

    def _draw(self, todo):
        """todo: [(file, (shape bytes, how, faces))], the biggest first. Never more at once than _budget allows; when the processes take more
        memory than it allows after all, the newest is stopped and its view waits. Without room for two: nothing is done here."""
        env = {**os.environ, 'PYTHONIOENCODING': 'utf-8', **{k: '1' for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS')}}
        quiet = dict(creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS) if os.name == 'nt' else {}
        seen = []; live = {}; most = len(todo)      # seen: (faces, memory it took) of the views done; live: process -> (view, memory set aside)
        need = lambda faces: max(p * max(1.0, faces / max(f, 1)) for f, p in seen) if seen else (WORKER_MB + MB_PER_FACE * faces) * 1e6
        held = lambda: int(sum(max(mb, _memory(p)) for p, (_, mb) in live.items()))
        n, ram = _budget(); asked = time.monotonic()
        if n < 2 or need(todo[0][1][2]) + need(todo[1][1][2]) > ram: return
        with tempfile.TemporaryDirectory(prefix='hb-views-') as tmp:
            try:
                while todo or live:
                    while todo and len(live) < min(n, most) and (not live or held() + need(todo[0][1][2]) <= ram):
                        view = todo.pop(0); path, (brep, how, faces) = view; job = Path(tmp) / path.stem
                        job.with_suffix('.brep').write_bytes(brep); job.with_suffix('.json').write_text(json.dumps(dict(how, out=str(path))))
                        p = subprocess.Popen([sys.executable, str(HERE / 'viewjobs.py'), str(job)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **quiet)
                        live[p] = (view, need(faces)); self.at_once = max(self.at_once, len(live))
                    if not live: return      # the computer got busy meanwhile: the ordinary way for the rest
                    time.sleep(0.1)
                    for p in [p for p in live if p.poll() is not None]:
                        (path, (_, _, faces)), _ = live.pop(p); (Path(tmp) / path.stem).with_suffix('.brep').unlink(missing_ok=True)
                        got = _read(path) if p.returncode == 0 else None
                        if got: self.drawn += 1; seen.append((faces, got[1]['peak']))
                        else: print(f"NOTE: {self.pn}: a view did not finish in its own process (exit {p.returncode}); drawn the ordinary way")
                    if time.monotonic() - asked > CHECK_S and live: n, ram = _budget(len(live), held()); asked = time.monotonic()
                    if len(live) > 1 and sum(map(_memory, live)) > ram:
                        p = list(live)[-1]; view, _ = live.pop(p); p.kill(); p.wait(); todo.insert(0, view); most = len(live)
            finally:
                for p in live: p.kill(); p.wait()

    def project(self, shape, view, hidden, defl, soft_deg, mode):
        import dwg
        if self.speed == 'fast':
            how = _how(view, defl, soft_deg, mode); path = self.folder / (_name(_brep(shape), how) + '.view'); got = _read(path)
            if got:
                (vis, hid, tan), meta = got
                if meta['said']: print(meta['said'], end='')
                dwg.LAST_PROJECT_STATS.clear(); dwg.LAST_PROJECT_STATS.update(view=view, **meta['stats'])
                return vis, hid, dwg.basis(how['cam'], how['up']), tan
            self.drawn += 1
            return _drawn_and_kept(path, shape, view, defl, soft_deg, mode)
        t = time.monotonic(); r = dwg.project(shape, view, hidden, defl, soft_deg, return_tangent=True, mode=mode)
        if self.speed is None:
            self.took += time.monotonic() - t; self.done.append((shape, view, defl, soft_deg, mode, r, dict(dwg.LAST_PROJECT_STATS)))
            left = (len(self.wanted) - len(self.done)) * self.took / len(self.done) / 60
            if left > ASK_MINUTES:
                for shp, vw, de, so, mo, res, stats in self.done:
                    with contextlib.suppress(OSError): _write(self.folder / (_name(_brep(shp), _how(vw, de, so, mo)) + '.view'), res, stats)
                raise SpeedQuestion(self.pn, left, _budget()[0])
        return r


def _drawn_and_kept(path, shape, view, defl, soft_deg, mode, peak=None):
    import dwg
    said = io.StringIO()
    with contextlib.redirect_stdout(said): r = dwg.project(shape, view, False, defl, soft_deg, return_tangent=True, mode=mode)
    print(said.getvalue(), end='')
    try: _write(path, r, dwg.LAST_PROJECT_STATS, said.getvalue(), peak() if peak else 0)
    except OSError as e:
        if peak: raise
        print(f"NOTE: a view could not be kept for next time ({e})")
    return r


@contextlib.contextmanager
def session():
    """round one drawing: what start() set is over when the drawing is, also when it stops half way."""
    global _RUN
    before, _RUN = _RUN, None
    try: yield
    finally: _RUN = before


def start(spec, wanted):
    """from here on the drawing's views go the way spec 'speed' says. wanted: a call that lists them, [(shape, view, mode)]."""
    global _RUN
    speed = answer(spec)
    if speed == 'normal': return
    _RUN = Run(spec.get('pn'), speed, wanted())
    if speed == 'fast':
        prune(); _RUN.prefetch()
        print(f"NOTE: {_RUN.pn}: {_RUN.reused} view(s) kept from an earlier build, {_RUN.drawn} drawn ahead, up to {_RUN.at_once} at once")


def project(shape, view, hidden, defl, soft_deg, mode):
    """dwg.project for a View: (visible, hidden, basis, tangent lines)."""
    if _RUN: return _RUN.project(shape, view, hidden, defl, soft_deg, mode)
    import dwg
    return dwg.project(shape, view, hidden, defl, soft_deg, return_tangent=True, mode=mode)


# ---------------------------------------------------------------- the process that draws one view
def _peak():
    try:
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == 'darwin' else 1024)
    except ImportError:
        import psutil
        return psutil.Process().memory_info().peak_wset


def main(job):
    if hasattr(os, 'nice'): os.nice(5)      # the user's own programs first
    sys.path.insert(0, str(HERE))
    import dwg
    from build123d import Compound
    from OCP.BinTools import BinTools
    from OCP.TopoDS import TopoDS_Shape
    job = Path(job); how = json.loads(job.with_suffix('.json').read_text()); s = TopoDS_Shape()
    if not BinTools.Read_s(s, str(job.with_suffix('.brep'))): return 1
    dwg.REAL_FACETS[0] = how['facets']
    _drawn_and_kept(Path(how['out']), Compound(s), how['view'] or (how['cam'], how['up']), how['defl'], how['soft'], how['mode'], _peak)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1]))
