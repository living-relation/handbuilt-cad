import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "drawing"))
import revs as R, dwg as D

LONG = "Lug machined integral with the flange (N6 option 2), M5 screws + dowels deleted; first drawing issued (#279)"

def _texts(sh): return [it[3] for it in sh.items if it[0] == "tx"]

def test_long_text_wraps_never_truncates():
    rows = [R.RevEntry("A", "Initial", "DG", "14/10/26"), R.RevEntry("G", LONG, "DG", "17/10/26")]
    sh = D.Sheet(); x0, y0, x1, y1 = D.revlog_table(sh, rows)
    tx = _texts(sh)
    assert not any("..." in t for t in tx)
    assert " ".join(tx).replace("  ", " ").count("dowels") == 1
    assert round(x1 - x0, 6) == sum(D.REVLOG_COLS) and x1 == D.PW - 10 and y1 == D.PH - 10
    assert (y1 - y0) > D.REVLOG_RH * 4          # the long row grew
    assert D.revlog_rect(rows) == (x0, y0, x1, y1)

def test_cap_counts_releases_and_font_shrinks_before_growing():
    rows = [R.RevEntry(l, LONG * 2, "DG", "17/10/26") for l in "BCDEFG"]
    cells, hts, (hd, ho), tot = D.revlog_layout(rows)
    assert len(cells) == 6
    assert hd < D.REVLOG_H[0]                    # shrank
    assert tot <= D.REVLOG_MAX_H or hd == D.REVLOG_HMIN

def test_short_rows_keep_old_height():
    rows = [R.RevEntry("A", "Initial", "DG", "17/10/26")]
    assert D.revlog_rect(rows)[1] == D.PH - 10 - 3 * D.REVLOG_RH


def test_table_dates_print_month_day_year_on_one_line():
    """the owner, 2026-12-26: "revision table month day year. Two digits two digits four digits always. So it must include zeros
    for single digit days and months. So the column for date on the Rev table has to be an appropriate length so that nothing
    runs over or wraps" (DRAWING-RULES 8)."""
    import revs
    assert revs.to_mmddyyyy('03/04/26') == '04/03/2026'            # the log file's dd/mm/yy is read as before: 3 April
    assert revs.to_mmddyyyy('2026-04-03') == '04/03/2026' and revs.to_mmddyyyy('') == '' and revs.to_mmddyyyy('TBD') == 'TBD'
    rows = revs.table_rows(revs.from_spec_revs([('A', 'Initial', '2026-01-05', 'DG'), ('B', 'Longer slot', '2026-12-26', 'DG')]))
    cells = D.revlog_layout(rows)[0]
    assert [c[3] for c in cells] == [['01/05/2026'], ['12/26/2026']]                       # one line each, zeros kept
    assert D._tw('12/28/2028', D.REVLOG_H[1]) < D.REVLOG_COLS[3] - 1.5 and sum(D.REVLOG_COLS) == 108


def test_a_four_digit_slash_date_that_reads_two_ways_stops():
    """old rows keep their reading (two-digit year = day/month); a four-digit slash date is read the one way it can be,
    and stops with a plain message when it can be read both ways."""
    import pytest
    assert R.to_ddmmyy('03/04/26') == '03/04/26' and R.to_mmddyyyy('03/04/26') == '04/03/2026'
    assert R.to_mmddyyyy('2026-04-03') == '04/03/2026'
    assert R.to_ddmmyy('25/03/2026') == '25/03/26' and R.to_ddmmyy('03/25/2026') == '25/03/26'
    assert R.to_ddmmyy('05/05/2026') == '05/05/26'
    for f in (R.to_ddmmyy, R.to_mmddyyyy):
        with pytest.raises(R.AmbiguousDate, match='write the date as year-month-day'):
            f('03/04/2026')
    assert not issubclass(R.AmbiguousDate, ValueError)
