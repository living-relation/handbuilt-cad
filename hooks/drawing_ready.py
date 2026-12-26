#!/usr/bin/env python3
"""A drawing with an open item does not go to the user as if it were finished (DRAWING-RULES 111; the owner, 2026-12-26:
"We need to find a way to make that enforced").

The engine ends every build with one line, `DRAWING READY: ...` or `DRAWING NOT READY: ...` and the open items under it
(drawing/gate.py). This hook reads that line and holds the agent to it:

- PostToolUse, a command's output: remembers each drawing that is not ready, forgets it once it is ready.
- PreToolUse, a tool that sends or publishes files: a PDF that is not ready is refused, unless the message itself says
  "not ready", which is how an open item is shown to the user for their decision.
- Stop: while a drawing made in this session is not ready, the turn is held once per set of open items.

A file on this machine is checked again from its own check report; one on another PC goes by its last printed line.
Run through hooks/drawing_ready.sh. Storage: <Claude config>/plugin-update-seen/<session id>.hb-drawings.json, never in a
repo; files older than 14 days are removed. Fails open: any error is exit 0 with no output.
"""
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "drawing"))

LINE = re.compile(r"^DRAWING (NOT )?READY: (.*?): ([^:\n]*): (.+\.pdf)\s*$", re.I)
PDF = re.compile(r"(?:[A-Za-z]:)?[^\s\"'<>|*?()\[\]]*?[^\s\"'<>|*?()\[\]/\\]\.pdf", re.I)
KEEP_DAYS = 14


def strings(v):
    """every text inside a tool's input or answer, whatever its shape."""
    if isinstance(v, str):
        return [v]
    if isinstance(v, dict):
        v = list(v.values())
    return [s for x in v for s in strings(x)] if isinstance(v, list) else []


def store(payload):
    sid = re.sub(r"[^\w.-]", "_", str(payload.get("session_id") or ""))
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "plugin-update-seen"
    return base / f"{sid}.hb-drawings.json" if sid else None


def load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"drawings": {}, "held": []}


def save(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    for old in path.parent.glob("*.hb-drawings.json"):
        if time.time() - old.stat().st_mtime > KEEP_DAYS * 86400:
            old.unlink()
    path.write_text(json.dumps(state), encoding="utf-8")


def sha(pdf):
    return hashlib.sha256(Path(pdf).read_bytes()).hexdigest()[:16]


def read_output(text, drawings):
    """update {pdf: {'pn', 'items', 'sha'}} from a command's output; a drawing that is ready is dropped."""
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        m = LINE.match(ln.strip())
        if not m:
            continue
        pdf = m[4].strip()
        if not m[1]:
            drawings.pop(pdf, None)
            continue
        items = []
        for nxt in lines[i + 1:]:
            if not nxt.startswith("  - "):
                break
            items.append(nxt.strip()[2:])
        drawings[pdf] = dict(pn=m[2], items=items, sha=sha(pdf) if os.path.isfile(pdf) else None)


def refresh(drawings):
    """check the files that are on this machine again: fixed or deleted ones drop out."""
    import gate
    for pdf in list(drawings):
        if os.path.isabs(pdf) and os.path.isdir(os.path.dirname(pdf)):
            items = gate.check_pdf(pdf) if os.path.isfile(pdf) else []
            if items:
                drawings[pdf].update(items=[ln.strip()[2:] for ln in gate.lines(items)], sha=sha(pdf))
            else:
                del drawings[pdf]


def not_ready(pdf, drawings, cwd):
    """the open items of a PDF about to be sent, [] when it is ready or no drawing of the engine."""
    import gate
    f = pdf if os.path.isabs(pdf) else os.path.join(cwd or os.getcwd(), pdf)
    if os.path.isfile(f):
        if os.path.isfile(gate.report_path(f)):
            return [ln.strip()[2:] for ln in gate.lines(gate.check_pdf(f))]
        s = sha(f)          # a copy without its report: the drawing it was copied from answers for it
        return next((d["items"] for d in drawings.values() if d.get("sha") == s), [])
    name = re.split(r"[/\\]", pdf)[-1].lower()
    return next((d["items"] for p, d in drawings.items() if re.split(r"[/\\]", p)[-1].lower() == name), [])


def handle(payload):
    path = store(payload)
    if path is None:
        return None
    event = payload.get("hook_event_name")
    state = load(path)
    drawings = state["drawings"]
    if event == "PostToolUse":
        read_output("\n".join(strings(payload.get("tool_response") or payload.get("tool_output") or payload.get("tool_result"))), drawings)
        save(path, state)
        return None
    if event == "PreToolUse":
        texts = strings(payload.get("tool_input") or {})
        if re.search(r"\bnot\s+ready\b", " ".join(texts), re.I):
            return None
        for pdf in dict.fromkeys(p for t in texts for p in ([t.strip()] if t.strip().lower().endswith(".pdf") and "\n" not in t else PDF.findall(t))):
            items = not_ready(pdf, drawings, payload.get("cwd"))
            if items:
                return dict(hookSpecificOutput=dict(
                    hookEventName="PreToolUse", permissionDecision="deny",
                    permissionDecisionReason=f"{os.path.basename(pdf)} is not ready to hand over (handbuilt-cad DRAWING-RULES 111). Open:\n- " + "\n- ".join(items)
                    + "\nFix these and draw it again, then send it. To show it for a decision on an open item, say in the message that the drawing is NOT READY and name the item."))
        return None
    if event == "Stop" and drawings and not payload.get("stop_hook_active"):
        refresh(drawings)
        key = hashlib.sha256(json.dumps(sorted((p, d["items"]) for p, d in drawings.items())).encode()).hexdigest()[:16]
        hold = bool(drawings) and key not in state["held"]
        if hold:
            state["held"].append(key)
        save(path, state)
        if hold:
            what = "\n".join(f"{d['pn']} ({p}):\n- " + "\n- ".join(d["items"]) for p, d in list(drawings.items())[:5])
            return dict(decision="block", reason="A drawing made here is not ready (handbuilt-cad DRAWING-RULES 111).\n" + what
                        + "\nFix each item and draw it again. If one needs the user's decision, ask them and say the drawing is NOT READY. "
                          "If it was only a trial, delete it or say so in one line. This is said once for these items.")
    return None


def main():
    try:
        out = handle(json.loads(sys.stdin.read() or "{}"))
        if out:
            print(json.dumps(out))
    except Exception:       # never in the way of the work
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
