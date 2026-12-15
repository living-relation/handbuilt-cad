"""Rev-log dates come from each letter's release record (version folder SUMMARY.md or RELEASES.json), never a typed guess."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "drawing"))
import revs as R  # noqa: E402

REAL = {"A": "2026-11-19", "B": "2026-11-20", "C": "2026-11-20", "D": "2026-11-21", "E": "2026-11-21", "F": "2026-11-22"}


def _job(tmp_path, letters="ABCDEF", released=None):
    job = tmp_path / "job"
    for L in letters:
        (job / f"rev{L}").mkdir(parents=True)
        extra = f"- Released: {released[L]}\n" if released and L in released else ""
        (job / f"rev{L}" / "SUMMARY.md").write_text(f"# job / rev{L}\n\n- Created: {REAL[L]}\n{extra}- Rev: {L}\n")
    (job / "revF.01").mkdir()
    (job / "revF.01" / "SUMMARY.md").write_text("- Created: 2026-12-01\n")             # clerical: not a release
    return job


def test_records_from_version_folders(tmp_path):
    job = _job(tmp_path, released={"F": "2026-11-23"})
    rec = R.release_records(str(job / "revF" / "REVLOG.md"))
    assert {k: v[0] for k, v in rec.items()} == {"A": "19/11/26", "B": "20/11/26", "C": "20/11/26", "D": "21/11/26",
                                                  "E": "21/11/26", "F": "23/11/26"}   # Released wins over Created
    assert R.release_records(str(job / "REVLOG.md"))["B"][0] == "20/11/26"            # rev log kept at the job level
    assert R.release_records(None) == {}


def test_records_from_manifest(tmp_path):
    (tmp_path / "P-1.RELEASES.json").write_text(json.dumps({"A": "2026-11-19", "B": "20/11/26", "B.01": "2026-12-01"}))
    rec = R.release_records(str(tmp_path / "P-1.REVLOG.md"))
    assert {k: v[0] for k, v in rec.items()} == {"A": "19/11/26", "B": "20/11/26"}


def test_add_release_takes_the_record_date(tmp_path):
    job = _job(tmp_path)
    p = str(job / "revF" / "REVLOG.md")
    for L in "ABCDEF":
        R.add_release(p, L, f"change {L}", "DG")
    assert [e.date for e in R.read_revlog(p)] == ["19/11/26", "20/11/26", "20/11/26", "21/11/26", "21/11/26", "22/11/26"]
    R.add_release(p, "F", "same release, retyped", "DG", date="2026-11-22")             # matching typed date is fine


def test_add_release_refuses_a_typed_date_that_differs(tmp_path):
    job = _job(tmp_path)
    p = str(job / "revF" / "REVLOG.md")
    R.add_release(p, "A", "x", "DG")
    with pytest.raises(R.ReleaseDateError, match=r"rev B: typed date 22/11/26, release record says 20/11/26"):
        R.add_release(p, "B", "x", "DG", date="2026-11-22")


def test_add_release_refuses_a_log_with_wrong_old_dates(tmp_path):
    """One RELEASED date stamped on B..E (the custom-pdm case) is caught at the next release."""
    job = _job(tmp_path)
    p = job / "revF" / "REVLOG.md"
    rows = "| A | Initial | DG | 19/11/26 |\n" + "".join(f"| {L} | x | DG | 22/11/26 |\n" for L in "BCDE")
    p.write_text("| Rev | Description | By | Date |\n|---|---|---|---|\n" + rows)
    with pytest.raises(R.ReleaseDateError) as e:
        R.add_release(str(p), "F", "x", "DG")
    msg = str(e.value)
    for L, d in (("B", "20/11/26"), ("C", "20/11/26"), ("D", "21/11/26"), ("E", "21/11/26")):
        assert f"rev {L}: rev log says 22/11/26, release record says {d}" in msg


def test_no_record_keeps_the_typed_date(tmp_path):
    p = str(tmp_path / "REVLOG.md")
    R.add_release(p, "A", "x", "DG", "2026-10-14")
    R.add_release(p, "B", "x", "DG", "2026-10-15")
    assert [e.date for e in R.read_revlog(p)] == ["14/10/26", "15/10/26"]
    with pytest.raises(R.ReleaseDateError):
        R.add_release(p, "C", "x", "DG", "2026-10-16", records={"C": "2026-10-17"})
    R.add_release(p, "C", "x", "DG", records={"C": "2026-10-17"})
    assert R.read_revlog(p)[-1].date == "17/10/26"


def test_date_problems():
    ent = [R.RevEntry("A", "Initial", "DG", "19/11/26"), R.RevEntry("B", "x", "DG", "22/11/26"), R.RevEntry("C.01", "x", "DG", "")]
    rec = {"A": ("19/11/26", "s"), "B": ("20/11/26", "s"), "C": ("21/11/26", "s")}
    assert R.date_problems(ent, rec) == ["rev B: rev log says 22/11/26, release record says 20/11/26 (s)"]
