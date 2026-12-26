"""hooks/drawing_ready.py: a drawing that is not ready is not handed over as finished (DRAWING-RULES 111)."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "drawing"))
import gate  # noqa: E402

HOOKS = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
SH = shutil.which("sh")
pytestmark = pytest.mark.skipif(not SH, reason="needs sh")


def _drawing(folder, bad=True, name="P-1.pdf"):
    f = folder / name
    f.write_bytes(b"%PDF " + gate.CREATOR.encode() + name.encode())
    ck = gate.add_verdict(dict(pn="P-1", ok=True, pdf_sha=hashlib.sha256(f.read_bytes()).hexdigest()[:16],
                               naming_warnings=[dict(sheet=1, word="FUSE", text="FUSE SLOT")] if bad else []))
    (folder / name.replace(".pdf", ".checks.json")).write_text(json.dumps(ck))
    return f, "\n".join(["WARNING: something", *gate.verdict(ck, str(f)), "done"])


class Session:
    """one session: the registered command, fed made-up calls."""
    def __init__(self, tmp):
        self.env = dict(os.environ, CLAUDE_CONFIG_DIR=str(tmp / "config"))
        self.cmd = next(h["command"] for g in HOOKS["Stop"] for h in g["hooks"] if "drawing_ready" in h["command"]).replace("${CLAUDE_PLUGIN_ROOT}", ROOT.as_posix())

    def __call__(self, event, **kw):
        r = subprocess.run([SH, "-c", self.cmd], input=json.dumps(dict(session_id="s1", hook_event_name=event, **kw), separators=(",", ":")),
                           capture_output=True, text=True, env=self.env, timeout=60)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout) if r.stdout.strip() else None

    def built(self, out):
        return self("PostToolUse", tool_name="Bash", tool_response=dict(stdout=out, stderr=""))

    def send(self, text, *files):
        r = self("PreToolUse", tool_name="mcp__x__post_message", tool_input=dict(text=text, attached_outputs=[dict(kind="file", ref=str(f)) for f in files]))
        return r and r["hookSpecificOutput"]["permissionDecisionReason"]


@pytest.fixture
def ses(tmp_path):
    return Session(tmp_path)


def test_a_bad_drawing_is_refused_and_a_good_one_goes(tmp_path, ses):
    f, out = _drawing(tmp_path)
    ses.built(out)
    assert "FUSE SLOT" in ses.send("Here is the drawing.", f)
    assert ses.send("NOT READY: the FUSE SLOT name is open, what should it be called?", f) is None
    f, out = _drawing(tmp_path, bad=False)
    ses.built(out)
    assert ses.send("Here is the drawing.", f) is None and ses("Stop") is None


def test_a_bad_drawing_is_caught_even_when_its_build_output_was_not_seen(tmp_path, ses):
    f, _ = _drawing(tmp_path)
    assert "FUSE SLOT" in ses.send(f"Done: [drawing]({f})")


def test_a_copy_without_its_report_is_known_by_its_content(tmp_path, ses):
    f, out = _drawing(tmp_path)
    ses.built(out)
    (tmp_path / "out").mkdir()
    assert "FUSE SLOT" in ses.send("Done.", shutil.copy(f, tmp_path / "out" / "frame.pdf"))


def test_other_pdfs_are_left_alone(tmp_path, ses):
    f = tmp_path / "datasheet.pdf"
    f.write_bytes(b"%PDF maker")
    assert ses.send("The datasheet.", f) is None and ses.send("see https://example.com/a.pdf") is None


def test_the_turn_is_held_once_per_set_of_open_items(tmp_path, ses):
    f, out = _drawing(tmp_path)
    ses.built(out)
    r = ses("Stop")
    assert r["decision"] == "block" and "FUSE SLOT" in r["reason"]
    assert ses("Stop") is None
    os.remove(f)
    assert ses("Stop") is None


def test_a_drawing_on_another_pc_goes_by_its_printed_line(ses):
    out = "DRAWING NOT READY: P-9: 1 open item(s): C:\\jobs\\P-9.pdf\n  - rule 49: text sits on the part -> move it\n  Fix each one"
    ses("PostToolUse", tool_name="mcp__pc__start_process", tool_response=[dict(type="text", text=out)])
    assert "text sits on the part" in ses.send("Done.", "/mnt/files/P-9.pdf")
    assert ses("Stop")["decision"] == "block"
    ses("PostToolUse", tool_name="mcp__pc__start_process", tool_response=[dict(type="text", text="DRAWING READY: P-9: no open items: C:\\jobs\\P-9.pdf")])
    assert ses.send("Done.", "/mnt/files/P-9.pdf") is None


@pytest.mark.parametrize("event,tool,caught", [
    ("PostToolUse", "Bash", True), ("PostToolUse", "mcp__Remote_Desktop_Commander__read_process_output", True), ("PostToolUse", "Read", False),
    ("PreToolUse", "SendUserFile", True), ("PreToolUse", "mcp__hearthbot__post_message", True), ("PreToolUse", "Bash", False)])
def test_which_tools_are_watched(event, tool, caught):
    m = next(g["matcher"] for g in HOOKS[event] if "drawing_ready" in g["hooks"][0]["command"])
    assert bool(re.search(m, tool)) is caught


def test_it_never_breaks_a_call(tmp_path):
    r = subprocess.run([sys.executable, str(ROOT / "hooks" / "drawing_ready.py")], input="not json .pdf", capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout == ""
