"""Redlines (DRAWING-RULES 61; the owner, 2026-12-17 and 2026-12-19).

A redline is a markup for approving a PROPOSED change before it is made: "A redline is good for approving a change or
suggestion, before you actually do it" (the owner, 2026-12-19). A redline of a finished change is "overkill": once a change is
made and the drawing regenerated, the owner gets only the complete new PDF, with no redline and no separate sheet images.

Default, the proposal markup (light mode):

    $CAD_PY drawing/redline.py OLD.pdf OUT.pdf --item "4X 6.6 THRU=>4X 7.0 THRU" --item "SP" --at "1:120:80:MOVE NOTCH 1.0 RIGHT"
        [--note "why"] [--png-prefix PATH]

writes OUT.pdf: the old (issued) drawing with light hand-style marks on ONLY the items that would change, like a red pen on a
print: each --item text is struck and ringed, with the proposed new text (after "=>") in a small note beside it; each --at
"SHEET:X:Y:NOTE" (page mm from the sheet's bottom-left, the engine's own coordinates) is a small ring with an arrow to its
note. Never clouds round whole views, never the border, title block, tolerance block or rev log: text found only there is
refused. Items match whole words; an item found on no sheet, or more than once, stops the run (give more of its text, or
the sheet as "N|TEXT=>NEW").

Agent-only check (never sent to the owner):

    $CAD_PY drawing/redline.py --compare OLD.pdf NEW.pdf OUT.pdf [--mark <new letter>] [--note "..."] [--png-prefix PATH]

compares every sheet of the old and new PDFs as pictures (100 dpi) and writes the old sheets with
  - red ink:            what the new drawing adds (lines, dimensions, text that are only on the new sheet),
  - pink ink, red X'd:  what the new drawing removes (only on the old sheet),
  - a red cloud with a number round each changed area; a big area (a whole view, over 2 % of the sheet) gets no cloud: each removed
    dimension or note in it is struck and clouded on its own, and
  - a red banner at the top of each sheet, plus a last sheet "REDLINE - CHANGE LIST": the notes given with --note, then one line per cloud
    (sheet, zone, the words removed and added inside it).
Sheets only in the new drawing are added after the old ones, all in red, each with its own cloud. When the views were redrawn (one
change area over 30 % of a sheet, e.g. the part turned or rescaled), the old views get a short note and no ink, and every new sheet
follows as a clean copy with each triangle of the --mark letter clouded. The agent uses it to see that a regenerated drawing
changed only what it meant to change. PyMuPDF is in the toolkit venv (pyproject.toml). Read-only on its inputs. From
st185-link-ecu-config cad/drawings/redline.py (Claude Code, 2026-12-17), moved into the engine 2026-12-18.
"""
import argparse
import os
import re
import sys

import numpy as np
import pymupdf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gate  # noqa: E402

DPI = 100
INK = 170            # grey level below which a pixel is ink
JITTER = 2           # px: ink that moved by less than this (anti-aliasing) is not a change
CELL = 8             # px: change cells grouped into clouds
GROW = 3             # cells: changed cells closer than this join one cloud
MIN_PX = 12          # a cloud needs at least this many changed pixels
RED = (0.85, 0.0, 0.0)
PINK = (1.0, 0.55, 0.55)


def raster(page):
    pm = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY, alpha=False)
    return np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width)


def dilate(mask, r):
    """Square dilation by r pixels (integral image; no scipy)."""
    if r <= 0:
        return mask
    h, w = mask.shape
    ii = np.zeros((h + 1, w + 1), np.int32)
    ii[1:, 1:] = mask.astype(np.int32).cumsum(0).cumsum(1)
    y0 = np.clip(np.arange(h) - r, 0, h)
    y1 = np.clip(np.arange(h) + r + 1, 0, h)
    x0 = np.clip(np.arange(w) - r, 0, w)
    x1 = np.clip(np.arange(w) + r + 1, 0, w)
    s = ii[y1][:, x1] - ii[y0][:, x1] - ii[y1][:, x0] + ii[y0][:, x0]
    return s > 0


def components(cells):
    """4-connected components of a small boolean grid: list of (row0, col0, row1, col1, cells)."""
    seen = np.zeros_like(cells, bool)
    out = []
    H, W = cells.shape
    for r, c in zip(*np.nonzero(cells)):
        if seen[r, c]:
            continue
        stack = [(r, c)]
        seen[r, c] = True
        r0, c0, r1, c1, n = r, c, r, c, 0
        while stack:
            y, x = stack.pop()
            n += 1
            r0, c0, r1, c1 = min(r0, y), min(c0, x), max(r1, y), max(c1, x)
            for yy, xx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= yy < H and 0 <= xx < W and cells[yy, xx] and not seen[yy, xx]:
                    seen[yy, xx] = True
                    stack.append((yy, xx))
        out.append((r0, c0, r1, c1, n))
    return out


def change_masks(a, b):
    """(added, removed) pixel masks between old picture a and new picture b (same size)."""
    ia, ib = a < INK, b < INK
    added = ib & ~dilate(ia, JITTER)
    removed = ia & ~dilate(ib, JITTER)
    return added, removed


def clouds(mask):
    h, w = mask.shape
    gh, gw = (h + CELL - 1) // CELL, (w + CELL - 1) // CELL
    pad = np.zeros((gh * CELL, gw * CELL), bool)
    pad[:h, :w] = mask
    cnt = pad.reshape(gh, CELL, gw, CELL).sum((1, 3))
    grown = dilate(cnt > 0, GROW)
    out = []
    for r0, c0, r1, c1, _ in components(grown):
        n = int(cnt[r0:r1 + 1, c0:c1 + 1].sum())
        if n >= MIN_PX:
            out.append(((c0 + GROW) * CELL, (r0 + GROW) * CELL, (c1 - GROW + 1) * CELL, (r1 - GROW + 1) * CELL))
    return out


def overlay_png(shape, added, removed):
    """RGBA picture: red where ink is added, pink where ink is removed; transparent elsewhere."""
    h, w = shape
    img = np.zeros((h, w, 4), np.uint8)
    img[removed] = (255, 140, 140, 255)
    img[added] = (215, 0, 0, 255)
    pm = pymupdf.Pixmap(pymupdf.csRGB, w, h, img.tobytes(), True)
    return pm.tobytes('png')


def cloud(shape, rect, s=6.0):
    """Revision cloud: outward arcs along the rectangle."""
    x0, y0, x1, y1 = rect
    pts = []
    for (ax, ay), (bx, by) in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
        L = max(abs(bx - ax), abs(by - ay))
        n = max(1, int(L / s))
        for i in range(n):
            pts.append(((ax + (bx - ax) * i / n, ay + (by - ay) * i / n), (ax + (bx - ax) * (i + 1) / n, ay + (by - ay) * (i + 1) / n)))
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    for p, q in pts:
        mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
        dx, dy = mx - cx, my - cy
        d = (dx * dx + dy * dy) ** 0.5 or 1
        bulge = 0.45 * s
        c = pymupdf.Point(mx + dx / d * bulge, my + dy / d * bulge)
        shape.draw_bezier(pymupdf.Point(*p), c, c, pymupdf.Point(*q))
    shape.finish(color=RED, width=1.1, fill=None, closePath=False)


def words_in(words, rect):
    x0, y0, x1, y1 = rect
    return [w for w in words if x0 - 2 <= (w[0] + w[2]) / 2 <= x1 + 2 and y0 - 2 <= (w[1] + w[3]) / 2 <= y1 + 2]


def zone(page, rect):
    """Drawing zone of a rectangle centre (8 columns 8..1 left to right, rows D..A top to bottom, the frame's own letters)."""
    W, H = page.rect.width, page.rect.height
    cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
    col = 8 - min(7, max(0, int(cx / W * 8)))
    row = 'DCBA'[min(3, max(0, int(cy / H * 4)))]
    return '%s%d' % (row, col)


RELAYOUT = 0.30      # a change area over this share of the sheet means the views were redrawn, not edited
BIG = 0.02           # a change area over this share of the sheet gets no cloud of its own (the owner 2026-12-17: no clouds round whole views)


def _word_groups(words, gap=14.0):
    """Words on one text line that sit close together, as groups (each a struck dimension or note line)."""
    out = []
    for w in sorted(words, key=lambda w: (round((w[1] + w[3]) / 2), w[0])):
        g = out[-1] if out else None
        if g and abs((g[-1][1] + g[-1][3]) / 2 - (w[1] + w[3]) / 2) < 3 and w[0] - g[-1][2] < gap:
            g.append(w)
        else:
            out.append([w])
    return out


def _is_relayout(old, new, i):
    if i >= old.page_count or i >= new.page_count:
        return False
    a, b = raster(old[i]), raster(new[i])
    hh, ww = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
    added, removed = change_masks(a[:hh, :ww], b[:hh, :ww])
    return any((c[2] - c[0]) * (c[3] - c[1]) > RELAYOUT * hh * ww for c in clouds(added | removed))


def redline(old_pdf, new_pdf, out_pdf, notes=(), png_prefix=None, mark=None):
    """mark: the new revision letter (e.g. 'AB'); on a redrawn sheet each of its triangles is clouded on the new copy."""
    old, new = pymupdf.open(old_pdf), pymupdf.open(new_pdf)
    out = pymupdf.open()
    out.insert_pdf(old)
    rows, k = [], 0
    relayout = [i for i in range(old.page_count) if _is_relayout(old, new, i)]
    for i in range(max(old.page_count, new.page_count)):
        if relayout and i >= old.page_count:
            break                         # the new sheets follow as clean copies (below)
        if i < old.page_count and i < new.page_count:
            po, pn = old[i], new[i]
            a, b = raster(po), raster(pn)
            if a.shape != b.shape:
                hh, ww = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
                a, b = a[:hh, :ww], b[:hh, :ww]
            added, removed = change_masks(a, b)
            page = out[i]
            wo, wn = po.get_text('words'), pn.get_text('words')
        elif i < new.page_count:          # a sheet only the new drawing has: the whole sheet is red
            pn = new[i]
            page = out.new_page(width=pn.rect.width, height=pn.rect.height)
            page.show_pdf_page(page.rect, new, i)
            b = raster(pn)
            added, removed = b < INK, np.zeros_like(b, bool)
            wo, wn = [], pn.get_text('words')
        else:                             # a sheet the new drawing dropped
            page = out[i]
            a = raster(old[i])
            added, removed = np.zeros_like(a, bool), a < INK
            wo, wn = old[i].get_text('words'), []
        f = page.rect.width / added.shape[1]
        ink_old = (raster(page) < INK) if i < old.page_count else np.zeros_like(added)
        sh = page.new_shape()
        found, labels, texts = [], [], []
        busy = []                                     # page rects already used by labels
        for c in clouds(added | removed):
            r = tuple(v * f for v in c)
            r = (r[0] - 3, r[1] - 3, r[2] + 3, r[3] + 3)
            so = {w[4] for w in words_in(wo, r)}
            sn = {w[4] for w in words_in(wn, r)}
            gone_w = [w for w in words_in(wo, r) if w[4] not in sn]
            gone = [w[4] for w in gone_w]
            new_ = [w[4] for w in words_in(wn, r) if w[4] not in so]
            area = (r[2] - r[0]) * (r[3] - r[1])
            if area > BIG * page.rect.width * page.rect.height:
                # the owner 2026-12-17: no cloud round a whole view or a big area; mark it like a red pen on a print: strike each removed
                # dimension / note and cloud just that text; geometry keeps its red / pink ink. A redrawn view (the sheet was
                # relaid) gets no ink at all, only a short note pointing to the new sheets.
                y0, y1, x0, x1 = int(r[1] / f), int(r[3] / f) + 1, int(r[0] / f), int(r[2] / f) + 1
                redrawn = i in relayout
                if redrawn:
                    added[y0:y1, x0:x1] = False
                    removed[y0:y1, x0:x1] = False
                for g in _word_groups(gone_w):
                    for w in g:
                        ym = (w[1] + w[3]) / 2
                        sh.draw_line(pymupdf.Point(w[0], ym), pymupdf.Point(w[2], ym))
                        sh.finish(color=RED, width=1.0)
                    gr = (min(w[0] for w in g) - 3, min(w[1] for w in g) - 3, max(w[2] for w in g) + 3, max(w[3] for w in g) + 3)
                    k += 1
                    cloud(sh, gr, s=4.0)
                    found.append((k, gr))
                    rows.append('%d. Sheet %d, zone %s: removed: %s' % (k, i + 1, zone(page, gr), ' '.join(w[4] for w in g)[:160]))
                if redrawn and not any(t.startswith('VIEWS REDRAWN') for _, t, _ in labels):
                    labels.append((r, 'VIEWS REDRAWN: SEE THE NEW SHEETS %s AFTER THIS REDLINE (EACH CHANGED FEATURE MARKED). '
                                      'STRUCK TEXT IS REMOVED.' % ', '.join(str(j + 1) for j in range(new.page_count)), True))
                elif new_:
                    labels.append((r, 'NEW: ' + ' '.join(new_)[:120], False))
                continue
            k += 1
            cloud(sh, r)
            found.append((k, r))
            big = False
            if gone or new_:
                # text change: strike the old words, write the new words in a red box beside the cloud (red ink drawn over old
                # text would be unreadable), and keep the picture overlay out of this cloud
                y0, y1, x0, x1 = int(r[1] / f), int(r[3] / f) + 1, int(r[0] / f), int(r[2] / f) + 1
                added[y0:y1, x0:x1] = False
                removed[y0:y1, x0:x1] = False
                for w in gone_w:
                    ym = (w[1] + w[3]) / 2
                    sh.draw_line(pymupdf.Point(w[0], ym), pymupdf.Point(w[2], ym))
                    sh.finish(color=RED, width=1.0)
                if new_:
                    labels.append((r, 'NEW: ' + ' '.join(new_), False))
            what = ['views redrawn, see the new sheets'] if big else []
            if gone:
                what.append('removed: ' + ' '.join(gone)[:160])
            if new_:
                what.append('added: ' + ' '.join(new_)[:160])
            if not what:
                what.append('lines / geometry changed' if removed[int(r[1] / f):int(r[3] / f), int(r[0] / f):int(r[2] / f)].any() or
                            added[int(r[1] / f):int(r[3] / f), int(r[0] / f):int(r[2] / f)].any() else 'changed')
            rows.append('%d. Sheet %d, zone %s: %s' % (k, i + 1, zone(page, r), '; '.join(what)))
        if added.any() or removed.any():
            page.insert_image(page.rect, stream=overlay_png(added.shape, added, removed), overlay=True)
        for r, text, inside in labels:
            _label(page, sh, ink_old, f, r, text, busy, texts, inside=inside)
        for n, r in found:
            cx, cy = r[2] + 6, r[1] - 6
            sh.draw_circle(pymupdf.Point(cx, cy), 6)
            sh.finish(color=RED, fill=(1, 1, 1), width=1.1)
            texts.append((pymupdf.Point(cx - (3.4 if n < 10 else 6.2), cy + 3.2), str(n), 9, 'hebo'))
        sh.commit()
        for pt, t, fs, fn in texts:
            page.insert_text(pt, t, fontsize=fs, color=RED, fontname=fn)
        banner = ('REDLINE OF THE OLD SHEET  -  RED = ADDED IN THE NEW DRAWING, PINK = REMOVED  -  %d CHANGE AREA(S) ON THIS SHEET, '
                  'LIST ON THE LAST SHEET' % len(found)) if found else 'REDLINE OF THE OLD SHEET  -  NO VISIBLE CHANGE ON THIS SHEET'
        page.insert_text(pymupdf.Point(40, 11), banner, fontsize=8, color=RED, fontname='hebo')
    if relayout:
        for j in range(new.page_count):
            pn = new[j]
            page = out.new_page(width=pn.rect.width, height=pn.rect.height)
            page.show_pdf_page(page.rect, new, j)
            sh = page.new_shape()
            texts, n_here = [], 0
            words = pn.get_text('words')
            # skip the letter where it is not a triangle: the rev log's REV column and the title block
            tb = min([w[1] for w in words if w[4] == 'COMPANY'] or [pn.rect.height])
            revcol = [w for w in words if w[4] == 'REV' and w[1] < tb]
            for w in (words if mark else []):
                if w[4] != mark or w[1] >= tb - 2 or any(abs((w[0] + w[2]) / 2 - (c[0] + c[2]) / 2) < 12 and w[1] > c[1] for c in revcol):
                    continue
                k += 1
                n_here += 1
                r = (w[0] - 9, w[1] - 9, w[2] + 9, w[3] + 7)
                cloud(sh, r, s=4.0)
                cx, cy = r[2] + 6, r[1] - 6
                sh.draw_circle(pymupdf.Point(cx, cy), 6)
                sh.finish(color=RED, fill=(1, 1, 1), width=1.1)
                texts.append((pymupdf.Point(cx - (3.4 if k < 10 else 6.2), cy + 3.2), str(k), 9, 'hebo'))
                rows.append('%d. New sheet %d, zone %s: revision %s triangle (changed feature beside it)' % (k, j + 1, zone(page, r), mark))
            sh.commit()
            for pt, t, fs, fn in texts:
                page.insert_text(pt, t, fontsize=fs, color=RED, fontname=fn)
            page.insert_text(pymupdf.Point(40, 11), 'NEW SHEET %d OF %d (CLEAN COPY)  -  %s' % (
                j + 1, new.page_count, ('%d CHANGED FEATURE(S) CLOUDED ON THIS SHEET' % n_here) if mark else 'VIEWS REDRAWN'),
                fontsize=8, color=RED, fontname='hebo')
    # change list sheet
    W, H = out[0].rect.width, out[0].rect.height
    pg = out.new_page(width=W, height=H)
    y = 40
    pg.insert_text(pymupdf.Point(40, y), 'REDLINE - CHANGE LIST', fontsize=16, color=RED, fontname='hebo')
    y += 18
    pg.insert_text(pymupdf.Point(40, y), 'Old: %s   New: %s' % (os.path.basename(old_pdf), os.path.basename(new_pdf)), fontsize=9, color=RED)
    y += 22
    lines = ['WHAT CHANGED AND WHY:'] + ['- ' + n for n in notes] + [''] + ['EACH CLOUD:'] + (rows or ['(no visible change)'])
    for ln in lines:
        for part in _wrap(ln, 150):
            if y > H - 30:
                pg = out.new_page(width=W, height=H)
                y = 40
            pg.insert_text(pymupdf.Point(40, y), part, fontsize=9, color=RED, fontname='hebo' if ln.endswith(':') else 'helv')
            y += 12.5
    out.set_metadata(dict(creator=gate.REDLINE))      # a redline is never taken for the drawing itself (DRAWING-RULES 111)
    out.save(out_pdf, garbage=3, deflate=True)
    if png_prefix:
        for i, p in enumerate(out):
            p.get_pixmap(dpi=110).save('%s_sheet-%d.png' % (png_prefix, i + 1))
    return rows


def _label(page, sh, ink, f, r, text, busy, texts, fs=7.5, inside=False, light=False):
    """A red boxed label with the new text, in the nearest empty spot round the cloud r, with a leader to the cloud (inside: the
    emptiest spot inside a large cloud, no leader)."""
    lines = _wrap(text, 70 if inside else 48)
    w = max(pymupdf.get_text_length(t, 'helv', fs) for t in lines) + 6
    h = 10 * len(lines) + 4
    W, H = page.rect.width, page.rect.height
    cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2

    def free(b):
        if b[0] < 30 or b[1] < 18 or b[2] > W - 30 or b[3] > H - 30:
            return False
        if any(not (b[2] < q[0] or b[0] > q[2] or b[3] < q[1] or b[1] > q[3]) for q in busy):
            return False
        if inside:
            if b[0] < r[0] + 8 or b[1] < r[1] + 8 or b[2] > r[2] - 8 or b[3] > r[3] - 8:
                return False
        elif not (b[2] < r[0] or b[0] > r[2] or b[3] < r[1] or b[1] > r[3]):
            return False
        y0, y1, x0, x1 = int(b[1] / f), int(b[3] / f) + 1, int(b[0] / f), int(b[2] / f) + 1
        return not ink[max(0, y0):y1, max(0, x0):x1].any()
    best = None
    if inside:                            # scan the cloud for an empty box, top-left first
        for by in range(int(r[1]) + 10, int(r[3] - h) - 8, 6):
            for bx in range(int(r[0]) + 10, int(r[2] - w) - 8, 6):
                if free((bx, by, bx + w, by + h)):
                    best = (bx, by, bx + w, by + h)
                    break
            if best:
                break
        if best is None:
            return
        busy.append(best)
        sh.draw_rect(pymupdf.Rect(*best))
        sh.finish(color=RED, fill=(1, 1, 1), width=1.2)
        for j, t in enumerate(lines):
            texts.append((pymupdf.Point(best[0] + 3, best[1] + 10 + 10 * j), t, fs, 'hebo'))
        return
    for d in range(8, 400, 8):
        for ox, oy in ((0, -1), (0, 1), (-1, 0), (1, 0), (-1, -1), (1, -1), (-1, 1), (1, 1)):
            bx = cx + ox * ((r[2] - r[0]) / 2 + d + w / 2) - w / 2
            by = cy + oy * ((r[3] - r[1]) / 2 + d + h / 2) - h / 2
            b = (bx, by, bx + w, by + h)
            if free(b):
                best = b
                break
        if best:
            break
    if best is None:                      # no free spot: the change list carries it
        return
    busy.append(best)
    if not light:
        sh.draw_rect(pymupdf.Rect(*best))
        sh.finish(color=RED, fill=(1, 1, 1), width=0.9)
    for j, t in enumerate(lines):
        texts.append((pymupdf.Point(best[0] + 3, best[1] + 10 + 10 * j), t, fs, 'helv'))
    bc = ((best[0] + best[2]) / 2, (best[1] + best[3]) / 2)
    ex = min(max(bc[0], r[0]), r[2])
    ey = min(max(bc[1], r[1]), r[3])
    sx = min(max(ex, best[0]), best[2])
    sy = min(max(ey, best[1]), best[3])
    sh.draw_line(pymupdf.Point(sx, sy), pymupdf.Point(ex, ey))
    sh.finish(color=RED, width=0.8)
    if light:                             # an arrowhead on the marked item, like a hand-drawn pointer
        dx, dy = ex - sx, ey - sy
        d = (dx * dx + dy * dy) ** 0.5 or 1.0
        ux, uy = dx / d, dy / d
        a = pymupdf.Point(ex, ey)
        sh.draw_polyline([pymupdf.Point(ex - 5 * ux - 2 * uy, ey - 5 * uy + 2 * ux), a,
                          pymupdf.Point(ex - 5 * ux + 2 * uy, ey - 5 * uy - 2 * ux)])
        sh.finish(color=RED, width=LIGHT_W, closePath=False)


def _wrap(s, n):
    out, cur = [], ''
    for w in s.split(' '):
        if len(cur) + len(w) + 1 > n:
            out.append(cur)
            cur = '   ' + w
        else:
            cur = (cur + ' ' + w) if cur else w
    return out + [cur]


PT = 72.0 / 25.4      # PDF points per page mm
LIGHT_W = 0.8        # pen width of the proposal marks


def protected_rects(sheet_index, page):
    """PDF rects (points, y down) of the frame's own blocks that a proposal markup never marks: the title block and tolerance
    block (sheet 1) or the continuation strip (sheets 2+), the rev log on sheet 1, and everything outside the border."""
    import dwg
    W, H = page.rect.width, page.rect.height
    sx, sy = W / (dwg.PW * PT), H / (dwg.PH * PT)

    def pdf(r):
        x0, y0, x1, y1 = r
        return (x0 * PT * sx, (dwg.PH - y1) * PT * sy, x1 * PT * sx, (dwg.PH - y0) * PT * sy)
    rs = [pdf(r) for _, r in dwg.keepouts(sheet_index + 1)]
    if sheet_index == 0:
        import revs
        rs.append(pdf(dwg.revlog_rect(revs.REVLOG_MAX_ROWS)))
    return rs, pdf((dwg.FRAME_M, dwg.FRAME_M, dwg.PW - dwg.FRAME_M, dwg.PH - dwg.FRAME_M))


def _inside(r, q):
    return not (r[2] <= q[0] or r[0] >= q[2] or r[3] <= q[1] or r[1] >= q[3])


def _ring(sh, r, pad=2.5):
    """a hand-style ring round a rect: a slightly loose oval, thin red pen."""
    x0, y0, x1, y1 = r[0] - pad, r[1] - pad, r[2] + pad, r[3] + pad
    sh.draw_oval(pymupdf.Rect(x0 - 2, y0 - 1, x1 + 2, y1 + 1))
    sh.finish(color=RED, width=LIGHT_W, fill=None)


def _note(page, sh, ink, f, r, text, busy, texts):
    """the proposed text in small red letters near r with a thin leader and an arrowhead on r's ring."""
    _label(page, sh, ink, f, r, text, busy, texts, fs=7.0, light=True)


def find_text(page, text):
    """rects of whole-word matches of text (one or more words on one line) on the page; '0.0' never matches inside '10.0'."""
    toks = text.split()
    if not toks:
        return []
    ws = page.get_text('words')
    out = []
    for k in range(len(ws) - len(toks) + 1):
        run = ws[k:k + len(toks)]
        if any(w[4] != t and w[4].rstrip('.,;:') != t for w, t in zip(run, toks)) or len({(w[5], w[6]) for w in run}) != 1:
            continue
        out.append((min(w[0] for w in run), min(w[1] for w in run), max(w[2] for w in run), max(w[3] for w in run)))
    return out


def propose(old_pdf, out_pdf, items=(), at=(), notes=(), png_prefix=None):
    """the proposal markup (DRAWING-RULES 61): the OLD drawing with light marks on only the given items.
    items: 'OLD TEXT' or 'OLD TEXT=>NEW TEXT' (struck and ringed, new text in a note beside it), optionally 'N|...' to look
    on sheet N only; whole words only, and text found more than once stops the run (name it more exactly);
    at: (sheet, x_mm, y_mm, note) rings at a page point (page mm from the bottom-left) with the note.
    Returns one line per mark. Raises ValueError for an item that is not on any sheet outside the frame's blocks."""
    old = pymupdf.open(old_pdf)
    out = pymupdf.open()
    out.insert_pdf(old)
    rows, missing, refused = [], [], []
    marks = {i: [] for i in range(out.page_count)}
    for it in items:
        raw = str(it)
        only = None
        m = re.match(r'^\s*(\d+)\|(.*)$', raw)               # "2|TEXT=>NEW": look on sheet 2 only
        if m:
            only, raw = int(m.group(1)) - 1, m.group(2)
        old_t, _, new_t = raw.partition('=>')
        old_t, new_t = old_t.strip(), new_t.strip()
        found = []
        for i in range(out.page_count):
            if only is not None and i != only:
                continue
            pg = out[i]
            prot, border = protected_rects(i, pg)
            for r in find_text(pg, old_t):
                if any(_inside(r, p) for p in prot) or not (r[0] >= border[0] and r[2] <= border[2] and r[1] >= border[1] and r[3] <= border[3]):
                    refused.append('%s (sheet %d)' % (old_t, i + 1))
                    continue
                found.append((i, r))
        if not found:
            missing.append(old_t)
        elif len(found) > 1:
            raise ValueError('%r is on the drawing %d times (%s): give more of its text, or the sheet as "N|%s"' % (
                old_t, len(found), ', '.join('sheet %d zone %s' % (i + 1, zone(out[i], r)) for i, r in found[:8]), raw.strip()))
        else:
            i, r = found[0]
            marks[i].append(('item', r, old_t, new_t))
    for sheet, x, y, note in at:
        i = int(sheet) - 1
        if not 0 <= i < out.page_count:
            raise ValueError('--at sheet %s: the drawing has %d sheet(s)' % (sheet, out.page_count))
        pg = out[i]
        W, H = pg.rect.width, pg.rect.height
        import dwg
        px, py = float(x) * PT * W / (dwg.PW * PT), (dwg.PH - float(y)) * PT * H / (dwg.PH * PT)
        r = (px - 8, py - 8, px + 8, py + 8)
        prot, _ = protected_rects(i, pg)
        if any(_inside(r, p) for p in prot):
            raise ValueError('--at %s:%s:%s is on the title block, tolerance block or rev log: a redline never marks them' % (sheet, x, y))
        marks[i].append(('at', r, '', str(note)))
    if missing:
        raise ValueError('not found on the drawing (outside the title block, tolerance block and rev log): %s' % '; '.join(missing))
    for i, ms in marks.items():
        page = out[i]
        ink = raster(page) < INK
        f = page.rect.width / ink.shape[1]
        sh = page.new_shape()
        busy, texts = [], []
        for kind, r, old_t, new_t in ms:
            if kind == 'item':                  # strike along the text: vertical text (rotated ordinates) gets a vertical stroke
                if (r[3] - r[1]) > 1.5 * (r[2] - r[0]):
                    xm = (r[0] + r[2]) / 2
                    sh.draw_line(pymupdf.Point(xm, r[1] - 1), pymupdf.Point(xm, r[3] + 1))
                else:
                    ym = (r[1] + r[3]) / 2
                    sh.draw_line(pymupdf.Point(r[0] - 1, ym), pymupdf.Point(r[2] + 1, ym))
                sh.finish(color=RED, width=LIGHT_W)
            _ring(sh, r, pad=2.5 if kind == 'item' else 0)
            if new_t:
                _note(page, sh, ink, f, r, new_t, busy, texts)
            rows.append('Sheet %d, zone %s: %s' % (i + 1, zone(page, r), (
                ('%s -> %s' % (old_t, new_t)) if (old_t and new_t) else ('%s: remove or change' % old_t) if old_t else new_t)))
        sh.commit()
        for pt, t, fs, fn in texts:
            page.insert_text(pt, t, fontsize=fs, color=RED, fontname=fn)
        if ms:
            head = 'PROPOSED CHANGE, NOT MADE YET' + ('  -  ' + '; '.join(notes) if notes else '')
            page.insert_text(pymupdf.Point(40, 11), head[:220], fontsize=7, color=RED, fontname='helv')
    out.set_metadata(dict(creator=gate.REDLINE))      # a redline is never taken for the drawing itself (DRAWING-RULES 111)
    out.save(out_pdf, garbage=3, deflate=True)
    if png_prefix:
        for i, p in enumerate(out):
            p.get_pixmap(dpi=110).save('%s_sheet-%d.png' % (png_prefix, i + 1))
    if refused:
        print('NOTE: not marked (title block, tolerance block, rev log or border): %s' % '; '.join(refused))
    return rows


compare = redline        # the full old / new overlay: an agent-only check


def _at(v):
    parts = v.split(':', 3)
    if len(parts) != 4:
        raise argparse.ArgumentTypeError('--at wants SHEET:X:Y:NOTE (page mm from the bottom-left)')
    return parts


def main():
    ap = argparse.ArgumentParser(description='Proposal redline (default) or the agent-only old/new compare (--compare). DRAWING-RULES 61.')
    ap.add_argument('files', nargs='+', help='OLD.pdf OUT.pdf, or with --compare OLD.pdf NEW.pdf OUT.pdf')
    ap.add_argument('--compare', action='store_true', help='agent-only check: full old / new overlay of every sheet')
    ap.add_argument('--item', action='append', default=[], help='text on the old drawing that would change: "OLD" or "OLD=>NEW"')
    ap.add_argument('--at', action='append', default=[], type=_at, help='SHEET:X:Y:NOTE, a ring at a page point (mm) with a note')
    ap.add_argument('--note', action='append', default=[])
    ap.add_argument('--png-prefix')
    ap.add_argument('--mark', help='--compare: new revision letter; on redrawn sheets, cloud each of its triangles on the new copy')
    a = ap.parse_args()
    if a.compare:
        if len(a.files) != 3:
            ap.error('--compare wants OLD.pdf NEW.pdf OUT.pdf')
        rows = redline(a.files[0], a.files[1], a.files[2], a.note, a.png_prefix, a.mark)
        print('%s: %d change area(s) (agent-only check, not for the owner)' % (a.files[2], len(rows)))
    else:
        if len(a.files) != 2:
            ap.error('a proposal redline wants OLD.pdf OUT.pdf (the old / new overlay is --compare OLD NEW OUT)')
        if not a.item and not a.at:
            ap.error('give the items that would change: --item "OLD=>NEW" or --at SHEET:X:Y:NOTE')
        try:
            rows = propose(a.files[0], a.files[1], a.item, a.at, a.note, a.png_prefix)
        except ValueError as e:
            print('STOP: %s' % e, file=sys.stderr)
            return 2
        print('%s: %d mark(s)' % (a.files[1], len(rows)))
    for r in rows:
        print('  ' + r)
    return 0


if __name__ == '__main__':
    sys.exit(main())
