"""window-cleanup: a session closes the windows, tabs and terminals its own tests opened, and nothing else
(DECISIONS 2026-12-23). A pretend desktop runs everywhere; the Desktop class at the end needs Windows and
uses a real browser."""
from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOK = next(p for p in (ROOT / "hooks" / "window-cleanup.py", ROOT / "hooks" / "window_cleanup.py") if p.is_file())
ME, OTHER = "sess-me", "sess-other"


def load():
    spec = importlib.util.spec_from_file_location("window_cleanup_under_test", HOOK)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Pretend:
    """A desktop with an owner's Edge (pid 10) already open on one page."""
    ok = True

    def __init__(self):
        self.procs = {1: ("explorer", 0, None, ""), 10: ("msedge", 1, None, "msedge.exe")}
        self.wins = {100: (10, "Owner mail", "https://mail.example.com/")}
        self.ports, self.stubborn, self.ended, self.tabs = {}, set(), [], {}

    def add(self, hwnd, pid, title, url=""):
        self.wins[hwnd] = (pid, title, url)

    def proc(self, pid, exe, mark=None, line="", parent=99, var="CLAUDE_CODE_SESSION_ID"):
        self.procs[pid] = (exe, parent, {var: mark} if mark else {}, line)

    def windows(self):
        return {h: {"pid": p, "title": t} for h, (p, t, _) in self.wins.items()}

    def page(self, h):
        return self.wins[h][2], self.tabs.get(h, 0)

    def exe(self, pid):
        return self.procs.get(pid, ("",))[0]

    def env(self, pid):
        return (self.procs[pid][2] or {}) if pid in self.procs else {}

    def cmdline(self, pid):
        return self.procs[pid][3] if pid in self.procs else ""

    def born(self, pid):
        return pid * 7 if pid in self.procs else 0

    def processes(self):
        return {p: v[1] for p, v in self.procs.items()}

    def listeners(self):
        return dict(self.ports)

    def close_window(self, h):
        if h not in self.stubborn:
            self.wins.pop(h, None)

    def end_process(self, pid):
        self.ended.append(pid)
        self.procs.pop(pid, None)
        self.wins = {h: w for h, w in self.wins.items() if w[0] != pid}


@pytest.fixture
def pc(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AGENT_WINDOW_CLEANUP_DIR", str(tmp_path / "shared"))
    for v in ("AGENT_WINDOW_CLEANUP", "CURSOR_VERSION", "WSL_DISTRO_NAME"):
        monkeypatch.delenv(v, raising=False)
    m = load()
    m.DESK = Pretend()
    monkeypatch.setattr(m, "background", lambda *a: None)
    monkeypatch.setattr(m, "on_a_desktop", lambda: True)
    n = [0]

    def fire(event, session=ME, **p):
        n[0] += 1
        body = json.dumps(dict({"session_id": session, "n": n[0]}, **p)).encode()
        monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(body)))
        capsys.readouterr()
        assert m.main([event]) == 0
        got = capsys.readouterr()
        assert "skipped" not in got.err, got.err
        return json.loads(got.out) if got.out.strip() else None

    def command(text, act=lambda: None, session=ME, tool="Bash"):
        n[0] += 1
        use = "tu%d" % n[0]
        out = fire("pre", session, tool_name=tool, tool_input={"command": text}, tool_use_id=use)
        if out:
            return out
        act()
        return fire("post", session, tool_name=tool, tool_input={"command": text}, tool_response="ok", tool_use_id=use)

    def tool(name, response="ok", session=ME, **i):
        n[0] += 1
        return fire("post", session, tool_name=name, tool_input=i, tool_response=response, tool_use_id="t%d" % n[0])

    def cli(*a):
        capsys.readouterr()
        code = m.main(list(a))
        return code, capsys.readouterr().out

    return SimpleNamespace(m=m, desk=m.DESK, fire=fire, command=command, tool=tool, cli=cli)


def denied(out):
    return bool(out) and out["hookSpecificOutput"]["permissionDecision"] == "deny"


def editor_test(pc, port=8770, stop_server=True):
    """The leftover from the report: the test's server is ours, the window is in the owner's own Edge."""
    d = pc.desk
    d.proc(50, "python", ME)
    d.ports[port] = 50
    d.add(200, 10, "SR Drawing Editor", "http://127.0.0.1:%d/" % port)


# ---------- the reported case ----------

def test_app_window_in_the_owners_browser_is_closed_and_the_browser_is_not(pc):
    pc.fire("start")
    pc.command("python run_editor_test.py", lambda: editor_test(pc))
    pc.desk.procs.pop(50), pc.desk.ports.clear()                  # the test stops its server, the window stays
    held = pc.fire("stop")
    assert held["decision"] == "block" and "SR Drawing Editor" in held["reason"] and "Owner mail" not in held["reason"]
    code, out = pc.cli("close", ME)
    assert code == 0 and "Closed 1" in out
    assert list(pc.desk.wins) == [100] and not pc.desk.ended      # only that window, never the process
    assert pc.fire("stop") is None


def test_a_hold_that_is_ignored_closes_the_proven_window(pc):
    pc.fire("start")
    pc.command("python t.py", lambda: editor_test(pc))
    assert pc.fire("stop")
    assert pc.fire("stop", stop_hook_active=True) is None
    assert list(pc.desk.wins) == [100]


def test_kept_window_stays_and_is_not_asked_again(pc):
    pc.fire("start")
    pc.command("python t.py", lambda: editor_test(pc))
    assert pc.fire("stop")
    assert pc.cli("keep", ME, "w200", "--why", "the owner is looking at it")[0] == 0
    assert pc.fire("stop") is None and pc.fire("stop") is None
    pc.m.finish(ME)
    assert 200 in pc.desk.wins


def test_window_that_shows_after_the_command_is_found_by_its_page(pc):
    pc.fire("start")
    pc.command("python t.py", lambda: (pc.desk.proc(50, "python", ME), pc.desk.ports.update({9001: 50})))
    pc.desk.add(201, 10, "Late", "http://localhost:9001/x")
    assert "Late" in pc.fire("stop")["reason"]


# ---------- never the owner's, never another session's ----------

def test_windows_from_before_and_between_commands_are_never_listed(pc):
    pc.fire("start")
    pc.command("echo hi")
    pc.desk.add(101, 10, "Owner opened this", "https://news.example.com/")
    pc.desk.proc(30, "calc", parent=1)
    pc.desk.add(102, 30, "Calculator")
    pc.command("echo again")
    assert pc.fire("stop") is None
    assert pc.cli("close", ME, "w101", "--sure")[0] == 2 and 101 in pc.desk.wins


def test_owner_opens_things_while_a_test_runs(pc):
    pc.fire("start")

    def during():
        pc.desk.proc(30, "calc", parent=1)
        pc.desk.add(102, 30, "Calculator")                          # from the desktop
        pc.desk.add(101, 10, "News", "https://news.example.com/")   # his own page
        pc.desk.proc(31, "calc", OTHER)
        pc.desk.add(103, 31, "Another session's test")
    pc.command("python -m pytest", during)
    assert pc.fire("stop") is None


def test_owners_own_editor_during_a_test_is_only_listed_as_not_proven(pc):
    pc.fire("start")

    def during():
        pc.desk.proc(40, "fusion360", parent=1)
        pc.desk.proc(41, "python", parent=40)
        pc.desk.ports[8771] = 41
        pc.desk.add(210, 10, "SR Drawing Editor", "http://127.0.0.1:8771/")
    pc.command("python t.py", during)
    reason = pc.fire("stop")["reason"]
    assert "NOT PROVEN" in reason and "python, started by fusion360" in reason
    code, out = pc.cli("close", ME)
    assert 210 in pc.desk.wins
    assert pc.cli("close", ME, "w210")[0] == 1 and 210 in pc.desk.wins
    pc.fire("stop"), pc.fire("stop"), pc.m.finish(ME)
    assert 210 in pc.desk.wins                                    # never without --sure
    assert pc.cli("close", ME, "w210", "--sure")[0] == 0 and 210 not in pc.desk.wins


def test_reused_port_of_the_owners_server_is_not_ours(pc):
    pc.fire("start")
    pc.command("python t.py", lambda: (pc.desk.proc(50, "python", ME), pc.desk.ports.update({8770: 50})))
    pc.desk.proc(60, "python", parent=1)
    pc.desk.ports[8770] = 60
    pc.desk.add(220, 10, "Owner's editor", "http://127.0.0.1:8770/")
    assert pc.fire("stop") is None


def test_window_with_the_owners_tabs_is_not_closed(pc):
    pc.fire("start")
    pc.command("python t.py", lambda: editor_test(pc))
    pc.desk.tabs[200] = 2                                          # the owner added a tab after it was proven
    assert pc.fire("stop")
    code, out = pc.cli("close", ME)
    assert code == 1 and "other tabs" in out and 200 in pc.desk.wins
    pc.fire("stop"), pc.m.finish(ME)
    assert 200 in pc.desk.wins
    pc.command("python t.py", lambda: (editor_test(pc, 8780), pc.desk.add(201, 10, "New window", "http://127.0.0.1:8780/"),
                                       pc.desk.tabs.update({201: 3})))
    assert "it has 3 tabs" in pc.fire("stop")["reason"]


def test_a_shared_program_started_by_the_session_is_not_proven(pc):
    pc.fire("start")
    pc.command("start excel test.xlsx", lambda: (pc.desk.proc(70, "excel", ME), pc.desk.add(230, 70, "test.xlsx - Excel")))
    assert "NOT PROVEN" in pc.fire("stop")["reason"]
    pc.fire("stop"), pc.m.finish(ME)
    assert 230 in pc.desk.wins


def test_handle_given_to_another_process_is_not_closed(pc):
    pc.fire("start")
    pc.command("app", lambda: (pc.desk.proc(80, "myapp", ME), pc.desk.add(240, 80, "My app")))
    pc.desk.wins[240] = (10, "Owner's new window", "https://x.example/")
    pc.cli("close", ME)
    assert 240 in pc.desk.wins


# ---------- test apps and terminals of its own ----------

def test_own_app_that_ignores_close_is_ended(pc, monkeypatch):
    pc.fire("start")
    pc.command("app", lambda: (pc.desk.proc(80, "myapp", ME), pc.desk.add(240, 80, "My app"), pc.desk.stubborn.add(240)))
    pc.fire("stop")
    assert pc.cli("close", ME)[0] == 0 and pc.desk.ended == [80]


def test_own_profile_browser_and_terminal_are_proven(pc):
    pc.fire("start")

    def act():
        pc.desk.proc(81, "chrome", ME, "chrome.exe --user-data-dir=C:/t")
        pc.desk.add(241, 81, "Test page", "https://staging.example.com/")
        pc.desk.proc(82, "powershell", ME)
        pc.desk.add(242, 82, "Windows PowerShell")
    pc.command("node e2e.js", act)
    assert pc.fire("stop")["reason"].count("opened by this session") == 2
    assert "Closed 2" in pc.cli("close", ME)[1]


def test_dead_session_is_cleaned_up_at_the_next_start(pc):
    pc.fire("start")
    pc.command("python t.py", lambda: editor_test(pc))
    with pc.m.Ledger(ME) as d:
        d["agent"] = [555, 1]                                      # that program is gone
    with pc.m.Ledger(OTHER) as d:
        d["agent"] = [10, 70]                                      # alive
        d["items"]["w100"] = {"kind": "window", "hwnd": 100, "pid": 10, "born": 70, "state": "open", "proven": True,
                              "asked": 0, "at": 0, "title": "x", "exe": "msedge"}
    pc.m.sweep()
    assert list(pc.desk.wins) == [100]


# ---------- commands that would leave a window ----------

@pytest.mark.parametrize("text", [
    'start http://localhost:3000', 'Start-Process "https://127.0.0.1:8770/"', "python -m webbrowser http://x",
    r'& "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --app=http://127.0.0.1:8770/',
    "msedge http://localhost:1", "cd app && chrome.exe http://localhost:1", "npx playwright test --headed",
    "python SRDrawing/drawing_editor/server.py --drawing a.srdrawing --open", "python -c \"import webbrowser; webbrowser.open('x')\""])
def test_opening_in_the_owners_browser_is_refused(pc, text):
    assert denied(pc.command(text))
    remote = pc.fire("pre", tool_name="mcp__Remote_Desktop_Commander__start_process", tool_input={"command": text}, tool_use_id=text)
    assert denied(remote) and "LOCALAPPDATA" in remote["hookSpecificOutput"]["permissionDecisionReason"]


@pytest.mark.parametrize("text", [
    "taskkill /im chrome.exe", "Get-Process msedge", "tasklist | findstr chrome", 'git commit -m "start http://x --open"',
    "chrome --headless=new --dump-dom http://localhost:1", "chrome --user-data-dir=/tmp/p http://localhost:1", "ls C:/x/chrome",
    "python -m pytest -q", "start http://localhost:3000  # for the owner", "npx playwright test", "curl http://127.0.0.1:1/ --open-timeout 3",
    'python "x/window_cleanup.py" run t1 -- python server.py --open', "cat docs/open.md"])
def test_other_commands_pass(pc, text):
    assert not denied(pc.command(text))


@pytest.mark.parametrize("text", [
    "msedge --headless --dump-dom http://localhost:1", "msedge --user-data-dir=C:/t http://localhost:1",
    'Start-Process "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe" -ArgumentList "--headless"',
    '$e = "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe"; & $e http://localhost:1',
    'python "x/window_cleanup.py" run t1 -- msedge --app=http://localhost:1', "start msedge http://localhost:1  # for the owner",
    'python "x/window_cleanup.py" run t1 --ps "msedge http://localhost:1"', "start microsoft-edge:http://localhost:1",
    "python -c \"import subprocess; subprocess.Popen(['msedge', 'http://localhost:1'])\"  # closes its own",
    "node -e \"chromium.launch({ channel: 'msedge', headless: true })\"", "npx playwright test --browser=msedge"])
def test_edge_is_refused_for_every_test(pc, text):
    out = pc.command(text)
    assert denied(out) and "never Edge" in json.dumps(out)
    assert "never Edge" not in json.dumps(pc.command(text + "  # owner asked for edge"))


@pytest.mark.parametrize("text", ["taskkill /im msedge.exe", "Get-Process -Name msedge", "grep -rn msedge hooks", "rg microsoft edge",
                                  "cat docs/edge.md", "python edge.py", "git log -S msedge -- hooks", "Stop-Process -Name msedge"])
def test_words_about_edge_pass(pc, text):
    assert not denied(pc.command(text))


def test_run_refuses_edge_and_a_name_that_is_in_use(pc, capsys, monkeypatch):
    assert pc.m.main(["run", "t", "--", "msedge.exe", "http://localhost:1"]) == 2 and "not started" in capsys.readouterr().out
    monkeypatch.setattr(pc.m, "going", lambda name: {"run": "x", "pid": 1, "born": 1})
    assert pc.m.main(["run", "t", "--", sys.executable, "-c", "0"]) == 2 and "--again" in capsys.readouterr().out


def test_open_uses_chrome_only_and_says_so_when_it_is_missing(pc, capsys, monkeypatch, tmp_path):
    started = []
    monkeypatch.setattr(pc.m.subprocess, "Popen", lambda argv, **k: started.append((argv, k)))
    for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        monkeypatch.setenv(var, str(tmp_path / var))
    edge = tmp_path / "ProgramFiles(x86)" / "Microsoft/Edge/Application/msedge.exe"
    edge.parent.mkdir(parents=True), edge.write_text("")
    monkeypatch.setenv("AGENT_WINDOW_RUN", "r1")
    assert pc.m.main(["open", "http://localhost:1"]) == 1 and not started
    assert "Chrome is not installed" in capsys.readouterr().out
    exe = tmp_path / "LOCALAPPDATA" / "Google/Chrome/Application/chrome.exe"
    exe.parent.mkdir(parents=True), exe.write_text("")
    assert pc.m.main(["open", "http://localhost:1"]) == 0
    monkeypatch.setenv("AGENT_WINDOW_HIDDEN", "1")
    assert pc.m.main(["open", "http://localhost:1"]) == 0
    (first, k), (second, _) = started
    assert first[0] == str(exe) and "--new-window" not in first and k["env"]["AGENT_WINDOW_RUN"] == "r1"
    assert "--headless=new" in second and "--headless=new" not in first
    assert first[1] == second[1] and first[1].startswith("--user-data-dir=")          # one profile: one window
    monkeypatch.delenv("AGENT_WINDOW_RUN")
    assert pc.m.main(["open", "http://localhost:1", "--run", "nope"]) == 1 and "no run named nope" in capsys.readouterr().out


def test_tests_on_a_pc_through_a_remote_tool_go_through_the_helper(pc):
    def remote(text, tool="mcp__Remote_Desktop_Commander_9799c053__start_process"):
        return pc.fire("pre", tool_name=tool, tool_input={"command": text}, tool_use_id=text + tool)
    assert denied(remote("cd C:\\x; python -m pytest -q"))
    assert remote('python "$env:LOCALAPPDATA\\agent-window-cleanup\\window_cleanup.py" run t -- python -m pytest -q') is None
    assert remote("python -m pytest -q tests/test_math.py  # no window") is None
    assert remote("git -C C:\\x pull --ff-only") is None and remote("Get-Content log.txt") is None


def test_cloud_commands_are_not_checked_but_remote_ones_are(pc, monkeypatch):
    monkeypatch.setattr(pc.m, "on_a_desktop", lambda: False)
    pc.m.DESK.ok = False
    assert pc.command("chromium http://localhost:3000") is None
    assert denied(pc.fire("pre", tool_name="mcp__X__start_process", tool_input={"command": "start http://localhost:1"}, tool_use_id="z"))


# ---------- tabs and apps ----------

def test_tabs_are_tracked_until_closed(pc):
    pc.desk.ok = False                                             # the same in a cloud session
    pc.tool("mcp__claude-in-chrome__tabs_create_mcp", "Created new tab. Tab ID: 123")
    pc.tool("mcp__claude-in-chrome__tabs_create_mcp", [{"type": "text", "text": '{"tabId": 124}'}])
    pc.tool("mcp__claude-in-chrome__navigate", "ok", tabId=9, url="http://x")
    pc.tool("mcp__claude-in-chrome__tabs_close_mcp", tabId=124)
    reason = pc.fire("stop")["reason"]
    assert "browser tab 123" in reason and "124" not in reason and "tab 9" not in reason
    pc.tool("mcp__claude-in-chrome__tabs_close_mcp", tabId=123)
    assert pc.fire("stop") is None


def test_app_opened_by_computer_use_is_asked_twice_at_most(pc):
    pc.desk.ok = False
    pc.tool("mcp__remote-devices__computer_open_application", app="Calculator")
    assert "Calculator" in pc.fire("stop")["reason"]
    assert pc.fire("stop") and pc.fire("stop") is None
    pc.tool("mcp__playwright__browser_navigate", url="http://x")
    assert pc.fire("stop")
    pc.tool("mcp__playwright__browser_close")
    assert pc.fire("stop") is None


# ---------- two copies, switches, Cursor ----------

def test_second_copy_of_the_hook_does_nothing(pc, monkeypatch, capsys):
    pc.fire("start")
    pc.command("app", lambda: (pc.desk.proc(80, "myapp", ME), pc.desk.add(240, 80, "My app")))
    body = json.dumps({"session_id": ME, "hook_event_name": "Stop"}).encode()
    outs = []
    for _ in range(2):
        monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(body)))
        pc.m.main(["stop"])
        outs.append(capsys.readouterr().out.strip())
    assert outs[0] and not outs[1]


def test_newest_copy_wins_the_shared_folder(pc):
    pc.m.publish()
    f = pc.m.home() / pc.m.SHARED_NAME
    assert f.read_text(encoding="utf-8") == HOOK.read_text(encoding="utf-8")
    f.write_text("VERSION = 999\n", encoding="utf-8")
    pc.m.publish()
    assert f.read_text(encoding="utf-8") == "VERSION = 999\n"


def test_off_switch_and_bad_input(pc, monkeypatch, capsys):
    monkeypatch.setenv("AGENT_WINDOW_CLEANUP", "off")
    assert pc.command("start http://localhost:1") is None
    monkeypatch.delenv("AGENT_WINDOW_CLEANUP")
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(b"not json")))
    assert pc.m.main(["stop"]) == 0 and not capsys.readouterr().out


def test_cursor_answers_in_its_own_shape(pc):
    out = pc.fire("pre", None, conversation_id="c1", tool_name="Shell", tool_input={"command": "start http://localhost:1"})
    assert out["permission"] == "deny"
    pc.fire("start", None, conversation_id="c1")
    n = {"tool_name": "Shell", "tool_input": {"command": "app"}, "tool_use_id": "q"}
    pc.fire("pre", None, conversation_id="c1", **n)
    pc.desk.proc(80, "myapp"), pc.desk.add(240, 80, "My app")
    pc.fire("post", None, conversation_id="c1", **n)
    assert "NOT PROVEN" in pc.fire("stop", None, conversation_id="c1")["followup_message"]


def test_hooks_are_wired():
    claude = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    cursor = json.loads((ROOT / "hooks" / "cursor-hooks.json").read_text(encoding="utf-8"))["hooks"]
    for event, mode in (("SessionStart", "start"), ("PreToolUse", "pre"), ("PostToolUse", "post"),
                        ("PostToolUseFailure", "post"), ("Stop", "stop"), ("SessionEnd", "end")):
        cmds = [h["command"] for g in claude[event] for h in g["hooks"] if HOOK.name in h["command"]]
        assert len(cmds) == 1 and '%s" %s' % (HOOK.name, mode) in cmds[0], (event, cmds)
    for event, mode in (("sessionStart", "start"), ("preToolUse", "pre"), ("postToolUse", "post"), ("stop", "stop"),
                        ("sessionEnd", "end")):
        cmds = [h["command"] for h in cursor[event] if HOOK.name in h["command"]]
        assert len(cmds) == 1 and '%s" %s' % (HOOK.name, mode) in cmds[0], (event, cmds)


def test_run_without_a_desktop_passes_the_exit_code(tmp_path):
    env = dict(os.environ, AGENT_WINDOW_CLEANUP_DIR=str(tmp_path))
    p = subprocess.run([sys.executable, str(HOOK), "run", "t", "--", sys.executable, "-c", "import sys; sys.exit(3)"],
                       capture_output=True, text=True, env=env, timeout=60)
    assert p.returncode == 3 and "the command finished" in p.stdout


# ---------- a real Windows desktop with a real browser ----------

def installed(rest):
    return next((p for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA") for p in [Path(os.environ.get(v, "")) / rest]
                 if os.environ.get(v) and p.is_file()), None)


# Tests use Chrome; a program can still open Edge by itself, so clean-up is tested with both.
EDGE, CHROME = installed("Microsoft/Edge/Application/msedge.exe"), installed("Google/Chrome/Application/chrome.exe")
SERVER = ("import http.server,sys\n"
          "class H(http.server.BaseHTTPRequestHandler):\n"
          " def do_GET(s): s.send_response(200); s.send_header('Content-Type','text/html'); s.end_headers(); "
          "s.wfile.write(('<title>'+sys.argv[2]+'</title><h1>x').encode())\n"
          " def log_message(s,*a): pass\n"
          "http.server.ThreadingHTTPServer(('127.0.0.1',int(sys.argv[1])),H).serve_forever()\n")


@pytest.mark.skipif(sys.platform != "win32" or not (EDGE and CHROME), reason="needs Windows with Chrome and Edge")
class TestRealDesktop:
    @pytest.fixture(params=["chrome", "edge"])
    def real(self, tmp_path, monkeypatch, request):
        browser = {"chrome": CHROME, "edge": EDGE}[request.param]
        monkeypatch.setenv("AGENT_WINDOW_CLEANUP_DIR", str(tmp_path / "shared"))
        monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
        m, started = load(), []
        script = tmp_path / "server.py"
        script.write_text(SERVER, encoding="utf-8")
        profile = tmp_path / "owner-profile"

        def env(session):
            return dict(os.environ, **({"CLAUDE_CODE_SESSION_ID": session} if session else {}))

        def serve(port, title, session=None):
            started.append(subprocess.Popen([sys.executable, str(script), str(port), title], env=env(session)))
            return started[-1]

        def show(url, session=None):  # the same profile every time: the first one started shows every later window
            started.append(subprocess.Popen([str(browser), "--user-data-dir=%s" % profile, "--no-first-run",
                                             "--no-default-browser-check", "--app=%s" % url, "--new-window"], env=env(session)))

        def hook(event, session, **p):
            r = subprocess.run([sys.executable, str(HOOK), event], input=json.dumps(dict({"session_id": session}, **p)),
                               capture_output=True, text=True, encoding="utf-8", timeout=60, env=env(session))
            assert r.returncode == 0 and "skipped" not in r.stderr, r.stderr
            return json.loads(r.stdout) if r.stdout.strip() else None

        def titles():
            return [w["title"] for w in m.DESK.windows().values()]

        def wait(title, there=True, seconds=40):
            stop = time.time() + seconds
            while time.time() < stop:
                if any(title in t for t in titles()) == there:
                    return True
                time.sleep(0.3)
            return False

        def settled(title, seconds=40):
            """The window with this title is up and stays the same window for 2 s. On its first start a browser can hide or
            replace its window once; a snapshot taken in that gap misses it, and it then looks newly opened."""
            stop, seen, since = time.time() + seconds, None, 0.0
            while time.time() < stop:
                now = {h for h, w in m.DESK.windows().items() if title in w["title"]}
                if not now or now != seen:
                    seen, since = now, time.time()
                elif time.time() - since >= 2:
                    return True
                time.sleep(0.2)
            return False

        yield SimpleNamespace(m=m, env=env, serve=serve, show=show, browser=browser, hook=hook, titles=titles, wait=wait,
                              settled=settled, tmp=tmp_path, started=started)
        for p in started:
            p.kill()
        for pid in m.DESK.processes():
            if str(profile) in m.DESK.cmdline(pid):
                m.DESK.end_process(pid)

    def test_leftover_app_window_is_closed_and_the_owners_stays(self, real):
        real.serve(8931, "OWNER PAGE")
        real.show("http://127.0.0.1:8931/")
        assert real.settled("OWNER PAGE"), real.titles()
        real.hook("start", ME)
        call = {"tool_name": "Bash", "tool_input": {"command": "python my_test.py"}, "tool_use_id": "u1"}
        assert real.hook("pre", ME, **call) is None
        server = real.serve(8932, "TEST PAGE", ME)
        real.show("http://127.0.0.1:8932/", ME)
        assert real.wait("TEST PAGE"), real.titles()
        handle = next(h for h, w in real.m.DESK.windows().items() if "TEST PAGE" in w["title"])
        stop, page = time.time() + 20, ("", 0)   # the title is up a moment before the browser gives its address
        while time.time() < stop and not page[0]:
            page = real.m.DESK.page(handle)
        assert page == ("http://127.0.0.1:8932/", 0)
        real.hook("post", ME, tool_response="ok", **call)
        server.kill()
        server.wait()
        held = real.hook("stop", ME)
        assert held and "TEST PAGE" in held["reason"] and "opened by this session" in held["reason"], held
        assert "OWNER PAGE" not in held["reason"]
        assert real.hook("stop", ME, stop_hook_active=True) is None
        assert real.wait("TEST PAGE", there=False, seconds=5)
        assert any("OWNER PAGE" in t for t in real.titles())

    def test_run_closes_a_browser_window_and_an_app_and_stops_the_server(self, real):
        real.serve(8933, "OWNER PAGE")
        real.show("http://127.0.0.1:8933/")
        assert real.settled("OWNER PAGE"), real.titles()
        inner = real.tmp / "inner.py"
        inner.write_text("import os,subprocess,sys,time\n"
                         "subprocess.Popen([sys.executable,%r,'8934','RUN PAGE'])\n"
                         "time.sleep(2)\n"
                         "subprocess.Popen([%r,'--user-data-dir=%s','--app=http://127.0.0.1:8934/','--new-window'])\n"
                         "subprocess.Popen([sys.executable,'-c',\"import tkinter as t;r=t.Tk();r.title('RUN APP');r.mainloop()\"])\n"
                         "for _ in range(400):\n"                # up until this test has seen both windows
                         " time.sleep(0.2)\n"
                         " if os.path.exists(%r): break\n" % (str(real.tmp / "server.py"), str(real.browser),
                                                             str(real.tmp / "owner-profile").replace("\\", "/"), str(real.tmp / "seen")),
                         encoding="utf-8")
        p = subprocess.Popen([sys.executable, str(HOOK), "run", "t1", "--for", "100", "--", sys.executable, str(inner)],
                             stdout=subprocess.PIPE, text=True, env=real.env(None))
        assert real.wait("RUN PAGE") and real.wait("RUN APP"), real.titles()
        (real.tmp / "seen").write_text("")
        out = p.communicate(timeout=90)[0]
        assert "Closed 2 window(s)" in out and "not proven" not in out, out
        assert not any("RUN" in t for t in real.titles()) and any("OWNER PAGE" in t for t in real.titles())
        assert 8934 not in real.m.DESK.listeners()
        assert ("opened Edge by itself" in out) == (real.browser == EDGE), out

    def test_tabs_are_counted_in_a_normal_browser_window(self, real):
        real.serve(8936, "TAB PAGE")
        real.started.append(subprocess.Popen([str(real.browser), "--user-data-dir=%s" % (real.tmp / "owner-profile"), "--no-first-run",
                                              "http://127.0.0.1:8936/a", "http://127.0.0.1:8936/b"]))
        assert real.wait("TAB PAGE"), real.titles()
        handle = next(h for h, w in real.m.DESK.windows().items() if "TAB PAGE" in w["title"])
        stop, page = time.time() + 20, None
        while time.time() < stop and (page is None or page[1] < 2):
            page = real.m.DESK.page(handle)
        assert page[0].startswith("http://127.0.0.1:8936/") and page[1] >= 2, (page, real.titles())

    @pytest.mark.parametrize("real", ["chrome"], indirect=True)
    def test_every_try_uses_one_chrome_window(self, real):
        real.serve(8935, "HELD PAGE")
        cli = [sys.executable, str(HOOK)]
        page = ["--", sys.executable, "-m", "webbrowser", "http://127.0.0.1:8935/"]

        def held():
            return {h: w["pid"] for h, w in real.m.DESK.windows().items() if "HELD PAGE" in w["title"]}

        def tabs(n):
            stop = time.time() + 30
            while time.time() < stop:
                if [real.m.DESK.page(h)[1] for h in held()] == [n]:
                    return True
            return False

        first = subprocess.Popen(cli + ["run", "t2", "--hold", "--for", "120"] + page, stdout=subprocess.PIPE, text=True, env=real.env(None))
        assert real.wait("HELD PAGE"), real.titles()
        before = held()
        assert [real.m.DESK.exe(p) for p in before.values()] == ["chrome"]
        r = subprocess.run(cli + ["run", "t2"] + page, capture_output=True, text=True, timeout=60, env=real.env(None))
        assert r.returncode == 2 and "--again" in r.stdout
        r = subprocess.run(cli + ["open", "http://127.0.0.1:8935/two", "--run", "t2"], capture_output=True, text=True, timeout=60, env=real.env(ME))
        assert r.returncode == 0 and tabs(2) and held() == before, (r.stdout, held(), before)
        second = subprocess.Popen(cli + ["run", "t2", "--again", "--hold", "--for", "120"] + page, stdout=subprocess.PIPE, text=True, env=real.env(None))
        out = first.communicate(timeout=60)[0]
        assert "next try took over" in out and "stays up" in out, out
        assert tabs(3) and held() == before, (held(), before)
        r = subprocess.run(cli + ["end-run", "t2"], capture_output=True, text=True, timeout=60, env=real.env(None))
        out = second.communicate(timeout=60)[0]
        assert r.returncode == 0 and "end-run" in out and "Closed 1 window(s)" in out, (r.stdout, out)
        assert real.wait("HELD PAGE", there=False, seconds=5)
        assert not list((real.tmp / "shared" / "profiles").glob("*")) and not list((real.tmp / "shared" / "runs").glob("*"))

    @pytest.mark.parametrize("real", ["chrome"], indirect=True)
    def test_hidden_run_shows_no_window(self, real):
        real.serve(8937, "HIDDEN PAGE")
        p = subprocess.Popen([sys.executable, str(HOOK), "run", "t3", "--hidden", "--hold", "--for", "12", "--", sys.executable, "-m",
                              "webbrowser", "http://127.0.0.1:8937/"], stdout=subprocess.PIPE, text=True, env=real.env(None))
        assert not real.wait("HIDDEN PAGE", seconds=8), real.titles()
        assert "Closed 0 window(s)" in p.communicate(timeout=60)[0]
