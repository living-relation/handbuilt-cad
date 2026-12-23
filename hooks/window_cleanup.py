#!/usr/bin/env python3
"""window-cleanup: a session closes the windows, tabs and terminals its own tests opened, and nothing else.

Hooks (payload on stdin; Claude Code and Cursor):
    start         session start: note the windows already open (never touched), copy this file to the shared folder,
                  and clean up after sessions that died with test windows still open
    pre           before a command: look at the desktop; refuse a command that would put a test page in the owner's
                  own browser, or run a window test on a PC through a remote tool, without `run` below
    post          after a command or a browser tool: note what is new
    stop          end of a turn: hold it once while something the session opened is still open. If the agent does
                  nothing, close what is proven to be the session's
    end           session end: close what is proven and not kept

By hand (the hold message prints the exact command):
    list  <session>                          what is still noted as open
    close <session> [id ...] [--sure]        close the proven ones (or these ids; --sure for an unproven one)
    keep  <session> <id ...> --why TEXT      leave open, because the owner still needs it
    done  <session> <id ...>                 a tab or app that was closed another way

Tests on a PC, also through a remote tool (Remote Desktop Commander), in one call:
    run <name> [--for SECONDS] [--hold] -- <command>      or    run <name> ... --ps "<PowerShell text>"
                  runs the command, then closes every window and process it opened. Ends when the command ends;
                  with --hold it stays up for clicking through until `end-run <name>` or the time limit
                  (default 600 s, at most 3600 s), so nothing is left when the session dies.
        --hidden  pages the command opens load in a Chrome nobody sees (no window needed)
        --again   the next try of a run that is still up: stops its command, starts this one, keeps its browser window
    open <address> --run <name>              show a page in that run's one browser window (a new tab in it)
    end-run <name>

The browser is Chrome with a throwaway profile, never Edge (the owner, 2026-12-23). No Chrome on the PC: it says so and
opens nothing. A command that starts Edge is refused; an Edge window that a program opens by itself is still closed.

What counts as the session's own (proof, never a guess from a title):
  - the window's process carries this session's mark in its environment (CLAUDE_CODE_SESSION_ID, which Claude Code
    gives every command and which child processes inherit, or the mark `run` sets); or
  - it is a browser window whose page comes from a local address served by such a process. This is the common
    leftover: a test opens an app window with `chrome --app=http://127.0.0.1:<port>`, the browser that is already
    running shows it, the test server stops, and the window stays. The browser process is the owner's, so only
    that one window is closed, never the process, and not when it holds other tabs too.
A program people keep one copy of (browsers, Office, editors, terminals, CAD) is never closed on the first test alone.
A window that was there before the session, or that shows up while none of its commands runs, is never listed
unless proven. A new window seen during a command without proof is listed as "not proven"; closing it takes --sure.
Kept windows and other sessions' windows are left alone.

Not covered: a tab added to a browser window that was already open by a program the command text does not show;
Cursor gives commands no session mark, so there every window is "not proven" unless `run` was used; Fusion or an app
driven through a remote tool from another machine (that session cannot see the PC's desktop).

Two installed copies of this hook share one folder, and the first to take an event handles it, so nothing is done
twice. Files: %LOCALAPPDATA%/agent-window-cleanup (elsewhere ~/.cache/agent-window-cleanup). Standard library only. Fails
open: an error never blocks a session. Off switch for the owner only: AGENT_WINDOW_CLEANUP=off.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

VERSION = 2  # raise with every change: the newest copy wins the shared folder
WIN = sys.platform == "win32"
SESSION_VAR = "CLAUDE_CODE_SESSION_ID"
RUN_VAR = "AGENT_WINDOW_RUN"
HIDE_VAR = "AGENT_WINDOW_HIDDEN"
SHARED_NAME = "window_cleanup.py"
KEEP_DAYS = 7
SETTLE_S = 60  # a page may need this long to load before its address can be read
BROWSERS = {"msedge", "chrome", "brave", "chromium", "vivaldi", "opera", "firefox"}
SHARED = BROWSERS | {"explorer", "code", "cursor", "claude", "windowsterminal", "excel", "winword", "powerpnt",
                     "outlook", "onenote", "acrobat", "acrord32", "fusion360", "sldworks", "freecad", "notepad",
                     "devenv", "slack", "teams", "ms-teams"}
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "0.0.0.0"}

_B = r"(?:msedge|chrome|firefox|brave|chromium)(?:\.exe)?"
_CMD = r"(?:^|[;&|\n({]\s*|\bstart(?:-process)?\s+(?:-filepath\s+)?(?:\"\"\s+)?)"


def _program(b: str) -> str:
    """One of the programs `b`, with or without its folder and quotes."""
    return (r"(?:\"(?:[^\"\n]*[\\/])?" + b + r"\"|'(?:[^'\n]*[\\/])?" + b + r"'|(?:[^\s\"';|&]*[\\/])?" + b + r"(?=[\s\"']|$))")


OPENS = re.compile(
    _CMD + _program(_B) +
    r"|\bstart(?:-process)?\s+(?:-filepath\s+)?(?:\"\"\s+)?[\"']?https?://"
    r"|\bexplorer(?:\.exe)?\s+[\"']?https?://"
    r"|\bwebbrowser\.open|-m\s+webbrowser\b|\s--app=[\"']?https?:|\s--headed\b|\bheadless\s*[=:]\s*false\b"
    r"|\b(?:python\S*|py|node|npm|npx|pnpm|yarn|vite|\S+\.(?:py|cmd|bat|exe|js))\s[^\n;|&]*\s--open\b", re.I)
EDGE = re.compile(
    r"(?:" + _CMD + r"|\s--\s+|--ps\s+[\"'](?:&\s*)?|\$\w+\s*=\s*|\b(?:popen|run|call|spawn|execfile|startfile)\(\s*\[?\s*r?)"
    + _program(r"msedge(?:\.exe)?") +
    r"|\bmicrosoft-edge:|\bchannel[\"']?\s*[:=]\s*[\"']?msedge|--(?:browser|channel)[=\s][\"']?(?:ms)?edge\b", re.I)
EDGE_ASKED = re.compile(r"\bowner asked for edge\b|\s--edge\b", re.I)
RUNNERS = re.compile(r"\b(?:pytest|unittest|playwright\s+test|cypress|vitest|jest|npm\s+(?:run\s+)?(?:test|e2e)\b"
                     r"|dotnet\s+test|cargo\s+test)\b", re.I)
SAFE = re.compile(r"window[_-]cleanup|--headless\b|\bheadless\s*[=:]\s*[\"']?(?:true|new)|\bfor the owner\b|\bno[- ]window\b|\bcloses its own\b", re.I)
OWN_PROFILE = re.compile(r"--user-data-dir|--remote-debugging-p|-juggler|-no-remote|\s-?-profile\s", re.I)

SHELL_TOOL = re.compile(r"^(?:Bash|PowerShell|Shell)$")
REMOTE_TOOL = re.compile(r"^mcp__.*__(start_process|interact_with_process)$")
TAB_OPEN = re.compile(r"^mcp__(.*)__(tabs_create_mcp|tabs_create|preview_start|navigate|browser_navigate)$")
TAB_CLOSE = re.compile(r"^mcp__(.*)__(tabs_close_mcp|tabs_close|browser_close)$")
APP_OPEN = re.compile(r"^mcp__(.*)__(?:computer_)?open_application$")
TAB_ID = re.compile(r"tab\s*_?id[\"'\\]*\s*[:=]?\s*[\"'\\]*([0-9A-Za-z-]+)", re.I)


# ---------- the desktop (Windows; elsewhere every list is empty) ----------

class Desktop:
    """What this file needs from Windows. Tests replace it with a pretend desktop."""

    def __init__(self):
        self.ok = WIN and sys.maxsize > 2 ** 32
        if self.ok:
            self._load()

    def _load(self):
        import ctypes
        from ctypes import wintypes as w
        self.c, self.w = ctypes, w
        self.u = ctypes.WinDLL("user32", use_last_error=True)
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        self.nt = ctypes.WinDLL("ntdll")
        self.PROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        u, k = self.u, self.k
        for fn, args, res in ((u.EnumWindows, [self.PROC, w.LPARAM], w.BOOL),
                              (u.EnumChildWindows, [w.HWND, self.PROC, w.LPARAM], w.BOOL),
                              (u.IsWindow, [w.HWND], w.BOOL), (u.IsWindowVisible, [w.HWND], w.BOOL),
                              (u.IsHungAppWindow, [w.HWND], w.BOOL), (u.GetWindow, [w.HWND, w.UINT], w.HWND),
                              (u.GetWindowLongW, [w.HWND, ctypes.c_int], ctypes.c_long),
                              (u.GetWindowTextW, [w.HWND, w.LPWSTR, ctypes.c_int], ctypes.c_int),
                              (u.GetClassNameW, [w.HWND, w.LPWSTR, ctypes.c_int], ctypes.c_int),
                              (u.GetWindowThreadProcessId, [w.HWND, ctypes.POINTER(w.DWORD)], w.DWORD),
                              (u.PostMessageW, [w.HWND, w.UINT, w.WPARAM, w.LPARAM], w.BOOL),
                              (k.OpenProcess, [w.DWORD, w.BOOL, w.DWORD], w.HANDLE),
                              (k.CloseHandle, [w.HANDLE], w.BOOL),
                              (k.TerminateProcess, [w.HANDLE, w.UINT], w.BOOL),
                              (k.GetProcessTimes, [w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4, w.BOOL),
                              (k.QueryFullProcessImageNameW,
                               [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)], w.BOOL),
                              (k.ReadProcessMemory, [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                                     ctypes.POINTER(ctypes.c_size_t)], w.BOOL)):
            fn.argtypes, fn.restype = args, res
        self.nt.NtQueryInformationProcess.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.ULONG,
                                                      ctypes.POINTER(w.ULONG)]

    # windows

    def _text(self, fn, hwnd):
        buf = self.c.create_unicode_buffer(512)
        fn(hwnd, buf, 512)
        return buf.value

    def windows(self) -> dict:
        """{handle: {pid, title}} of the windows a person sees on the taskbar."""
        if not self.ok:
            return {}
        out = {}

        def each(h, _):
            if self.u.IsWindowVisible(h) and not self.u.GetWindow(h, 4) and not self.u.GetWindowLongW(h, -20) & 0x80:
                title = self._text(self.u.GetWindowTextW, h)
                if title and self._text(self.u.GetClassNameW, h) not in ("Progman", "Windows.UI.Core.CoreWindow"):
                    pid = self.w.DWORD()
                    self.u.GetWindowThreadProcessId(h, self.c.byref(pid))
                    out[int(h)] = {"pid": pid.value, "title": title}
            return True

        self.u.EnumWindows(self.PROC(each), 0)
        return out

    def page(self, hwnd) -> tuple:
        """(address, tab count) of the page a browser window shows; ('', 0) when it cannot be read. An app window has no
        tabs. Read through UI Automation, the accessibility interface: a page's document gives its address as its value."""
        if not self.ok or self.u.IsHungAppWindow(hwnd):
            return "", 0
        got = [("", 0)]

        def work():
            try:
                got[0] = self._page(hwnd)
            except OSError:
                pass

        t = threading.Thread(target=work, daemon=True)
        t.start()
        t.join(4.0)
        return got[0]

    def _page(self, hwnd) -> tuple:
        import uuid
        c, ole = self.c, self.c.WinDLL("ole32")
        ptr, out = c.c_void_p, c.POINTER(c.c_void_p)

        class VARIANT(c.Structure):
            _fields_ = [("vt", c.c_ushort), ("r1", c.c_ushort), ("r2", c.c_ushort), ("r3", c.c_ushort),
                        ("val", c.c_longlong), ("pad", c.c_longlong)]

        def guid(text):
            return (c.c_ubyte * 16)(*uuid.UUID(text).bytes_le)

        def call(obj, index, *args):  # method number `index` of a COM object
            table = c.cast(c.cast(obj, out)[0], out)
            return c.WINFUNCTYPE(c.c_long, ptr, *[a[0] for a in args])(table[index])(obj, *[a[1] for a in args])

        def find(root, index, kind):  # 5 = first below root, 6 = all below root, of one control type
            cond, hit = ptr(), ptr()
            if call(uia, 23, (c.c_int, 30003), (VARIANT, VARIANT(vt=3, val=kind)), (out, c.byref(cond))) == 0 and cond:
                call(root, index, (c.c_int, 4), (ptr, cond), (out, c.byref(hit)))
                call(cond, 2)
            return hit

        ole.CoInitialize(None)
        uia, root, url, tabs = ptr(), ptr(), "", 0
        try:
            ole.CoCreateInstance.argtypes = [ptr, ptr, c.c_uint, ptr, out]
            if ole.CoCreateInstance(guid("ff48dba4-60ef-4201-aa87-54103eef594e"), None, 1,
                                    guid("30cbe57d-d9d0-452a-ab13-7ac5ac4825ee"), c.byref(uia)) != 0:
                return "", 0
            for _ in range(8):  # the browser builds the tree on the first ask, so the first answer is often empty
                if call(uia, 6, (ptr, hwnd), (out, c.byref(root))) != 0 or not root:
                    return "", 0
                doc = find(root, 5, 50030)
                if doc:
                    v = VARIANT()
                    if call(doc, 10, (c.c_int, 30045), (c.POINTER(VARIANT), c.byref(v))) == 0 and v.vt == 8 and v.val:
                        url = c.wstring_at(v.val)
                        c.WinDLL("oleaut32").VariantClear(c.byref(v))
                    call(doc, 2)
                if url:
                    break
                call(root, 2)
                root = ptr()
                time.sleep(0.25)
            if root:
                if re.search(r"(Edge|Chrome|Brave|Chromium|Vivaldi|Opera|Firefox)\W*$", self._text(self.u.GetWindowTextW, hwnd)):
                    found, n = find(root, 6, 50019), c.c_int()
                    if found:
                        call(found, 3, (c.POINTER(c.c_int), c.byref(n)))
                        call(found, 2)
                    tabs = n.value
                call(root, 2)
            return url, tabs
        finally:
            if uia:
                call(uia, 2)
            ole.CoUninitialize()

    def close_window(self, hwnd):
        self.u.PostMessageW(hwnd, 0x0010, 0, 0)

    # processes

    def _open(self, pid, rights):
        return self.k.OpenProcess(rights, False, pid) if self.ok else None

    def exe(self, pid) -> str:
        """Program name, lower case, without .exe."""
        h = self._open(pid, 0x1000)
        if not h:
            return ""
        buf, n = self.c.create_unicode_buffer(1024), self.w.DWORD(1024)
        ok = self.k.QueryFullProcessImageNameW(h, 0, buf, self.c.byref(n))
        self.k.CloseHandle(h)
        return re.sub(r"\.exe$", "", buf.value.replace("\\", "/").rsplit("/", 1)[-1].lower()) if ok else ""

    def born(self, pid) -> int:
        """Start time of a process: with the pid it names one process for good. 0 when it is gone."""
        h = self._open(pid, 0x1000)
        if not h:
            return 0
        t = [self.w.FILETIME() for _ in range(4)]
        ok = self.k.GetProcessTimes(h, *[self.c.byref(x) for x in t])
        self.k.CloseHandle(h)
        ended = t[1].dwHighDateTime or t[1].dwLowDateTime
        return (t[0].dwHighDateTime << 32 | t[0].dwLowDateTime) if ok and not ended else 0

    def _params(self, pid) -> tuple:
        """(command line, {environment}) of one of this user's processes, ('', {}) when it cannot be read."""
        h = self._open(pid, 0x0410)
        if not h:
            return "", {}
        c = self.c

        def read(addr, n):
            buf, got = c.create_string_buffer(n), c.c_size_t()
            return buf.raw if self.k.ReadProcessMemory(h, addr, buf, n, c.byref(got)) else b""

        def num(addr, n=8):
            return int.from_bytes(read(addr, n), "little")

        try:
            info = (c.c_void_p * 6)()
            if self.nt.NtQueryInformationProcess(h, 0, c.byref(info), c.sizeof(info), None) != 0 or not info[1]:
                return "", {}
            params = num(info[1] + 0x20)
            if not params:
                return "", {}
            line = read(num(params + 0x78), num(params + 0x70, 2)).decode("utf-16-le", "replace")
            size = min(num(params + 0x3F0), 1 << 20)
            env = {}
            for item in read(num(params + 0x80), size).decode("utf-16-le", "replace").split("\0"):
                key, eq, val = item.partition("=")
                if key and eq:
                    env[key] = val
            return line, env
        finally:
            self.k.CloseHandle(h)

    def env(self, pid) -> dict:
        return self._params(pid)[1]

    def cmdline(self, pid) -> str:
        return self._params(pid)[0]

    def processes(self) -> dict:
        """{pid: parent pid}"""
        if not self.ok:
            return {}
        c, w = self.c, self.w

        class ENTRY(c.Structure):
            _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD), ("heap", c.c_size_t),
                        ("module", w.DWORD), ("threads", w.DWORD), ("parent", w.DWORD), ("pri", c.c_long),
                        ("flags", w.DWORD), ("name", w.WCHAR * 260)]

        self.k.CreateToolhelp32Snapshot.restype = w.HANDLE
        for fn in (self.k.Process32FirstW, self.k.Process32NextW):
            fn.argtypes = [w.HANDLE, c.POINTER(ENTRY)]
        snap = self.k.CreateToolhelp32Snapshot(2, 0)
        e, out = ENTRY(), {}
        e.size = c.sizeof(e)
        more = self.k.Process32FirstW(snap, c.byref(e))
        while more:
            out[e.pid] = e.parent
            more = self.k.Process32NextW(snap, c.byref(e))
        self.k.CloseHandle(snap)
        return out

    def listeners(self) -> dict:
        """{port: pid} for every TCP port something on this PC listens on."""
        if not self.ok:
            return {}
        c, out = self.c, {}
        ip = c.WinDLL("iphlpapi")
        for family, row, port_at, pid_at in ((2, 24, 8, 20), (23, 56, 20, 52)):
            n = self.w.DWORD(0)
            ip.GetExtendedTcpTable(None, c.byref(n), False, family, 3, 0)
            buf = c.create_string_buffer(n.value + 4096)
            n = self.w.DWORD(len(buf))
            if ip.GetExtendedTcpTable(buf, c.byref(n), False, family, 3, 0) != 0:
                continue
            for i in range(int.from_bytes(buf.raw[:4], "little")):
                r = buf.raw[4 + i * row: 4 + (i + 1) * row]
                out.setdefault(int.from_bytes(r[port_at:port_at + 2], "big"), int.from_bytes(r[pid_at:pid_at + 4], "little"))
        return out

    def end_process(self, pid):
        """Exit code 0, so a terminal window that hosted it closes instead of showing an error."""
        h = self._open(pid, 0x0001)
        if h:
            self.k.TerminateProcess(h, 0)
            self.k.CloseHandle(h)


DESK = Desktop()


# ---------- files ----------

def home() -> Path:
    own = os.environ.get("AGENT_WINDOW_CLEANUP_DIR")
    if own:
        return Path(own)
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".cache") / "agent-window-cleanup"


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", name)[:80] or "none"


class Ledger:
    """One session's notes, read and written under a lock (tool calls can run side by side)."""

    def __init__(self, session: str):
        self.path = home() / "sessions" / (_safe(session) + ".json")
        self.session = session
        self.d: dict = {}

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = self.path.with_suffix(".lock")
        for _ in range(100):
            try:
                os.close(os.open(self.lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                break
            except FileExistsError:
                try:
                    if time.time() - self.lock.stat().st_mtime > 15:
                        self.lock.unlink()
                except OSError:
                    pass
                time.sleep(0.05)
            except PermissionError:  # Windows: the other holder is deleting it right now
                time.sleep(0.05)
        try:
            self.d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.d = {}
        for key, empty in (("known", []), ("items", {}), ("ports", []), ("running", {}), ("new", {})):
            self.d.setdefault(key, empty)
        self.d.setdefault("session", self.session)
        return self.d

    def __exit__(self, *exc):
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.d), encoding="utf-8")
            os.replace(tmp, self.path)
        finally:
            try:
                self.lock.unlink()
            except OSError:
                pass


def claim(key: str, seconds: float) -> bool:
    """True for the first copy of this hook that takes an event; False for a second one within `seconds`."""
    folder = home() / "claims"
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()[:32]
    try:
        os.close(os.open(f, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        return True
    except FileExistsError:
        try:
            if time.time() - f.stat().st_mtime < seconds:
                return False
            os.utime(f)
        except OSError:
            pass
        return True


# ---------- whose window is it ----------

class Owner:
    """A mark in the environment that names one session or one `run`."""

    def __init__(self, var: str, value: str):
        self.var, self.value = var, value

    def has(self, pid: int) -> bool:
        return bool(self.value) and DESK.env(pid).get(self.var) == self.value


def local_port(url: str) -> int:
    try:
        u = urlparse(url)
        return (u.port or (443 if u.scheme == "https" else 80)) if (u.hostname or "") in LOCAL_HOSTS else 0
    except ValueError:
        return 0


def note_ports(owner: Owner, ports: list) -> list:
    """Local ports served by the owner's processes, remembered after the server stops."""
    for port, pid in DESK.listeners().items():
        if port not in ports and owner.has(pid):
            ports.append(port)
    return ports[-200:]


def proof(owner: Owner, win: dict, ports: list) -> bool:
    """True when the window is the owner's for sure. Fills in win['exe'] and, for a browser, win['url']."""
    pid = win["pid"]
    win["exe"] = win.get("exe") or DESK.exe(pid)
    if owner.has(pid) and (win["exe"] not in SHARED or
                           (win["exe"] in BROWSERS and OWN_PROFILE.search(DESK.cmdline(pid)))):
        return True
    if win["exe"] in BROWSERS:
        url, win["tabs"] = DESK.page(win["hwnd"])
        win["url"] = url or win.get("url", "")
        port = local_port(url)
        if port and win["tabs"] < 2:  # with more tabs it can be a window the owner opened
            now = DESK.listeners().get(port)
            return owner.has(now) if now else port in ports
    return False


def marked_other(owner: Owner, env: dict) -> bool:
    """True when the environment carries another session's or run's mark."""
    return any(env.get(v) and env.get(v) != owner.value for v in (SESSION_VAR, RUN_VAR))


def someone_elses(owner: Owner, win: dict, command: str) -> bool:
    """True when a new, unproven window is clearly not from this session's command, so it is not even listed."""
    pid, url = win["pid"], win.get("url", "")
    env = DESK.env(pid)
    if win["exe"] not in SHARED and marked_other(owner, env):
        return True
    if url and not url.startswith("about:"):
        port = local_port(url)
        if port:
            server = DESK.listeners().get(port)
            if server:  # not ours (else it was proven); say whose, so the agent can tell
                win["server"] = "%s, started by %s" % (DESK.exe(server) or "?", DESK.exe(DESK.processes().get(server, 0)) or "?")
            return bool(server) and marked_other(owner, DESK.env(server))
        return url.split("?")[0].rstrip("/") not in command
    if win["exe"] not in SHARED:  # the owner started it from the desktop
        parent = DESK.processes().get(pid)
        return bool(parent) and DESK.exe(parent) == "explorer"
    return False


def look(d: dict, owner: Owner, command: str | None) -> None:
    """Compare the desktop with the notes. command: the command that just ran, or None when none was running."""
    d["ports"] = note_ports(owner, d["ports"])
    now, seen = time.time(), DESK.windows()
    known, fresh = set(d["known"]), {}
    for hwnd, w in seen.items():
        key = str(hwnd)
        item = d["items"].get("w" + key)
        if item and item["pid"] == w["pid"]:
            item["title"] = w["title"]
            if not item["proven"] and item["state"] == "open" and now - item["at"] < SETTLE_S:
                item["proven"] = proof(owner, item, d["ports"])
            continue
        if hwnd in known:
            continue
        first = d["new"].get(key) or {"at": now, "command": command}
        win = {"hwnd": hwnd, "pid": w["pid"], "title": w["title"], "at": first["at"]}
        proven = proof(owner, win, d["ports"])
        during = first["command"]
        if proven or (during is not None and not someone_elses(owner, win, during)):
            d["items"]["w" + key] = dict(win, kind="window", proven=proven, state="open", asked=0,
                                         born=DESK.born(w["pid"]), command=(during or "")[:120])
        elif now - first["at"] < SETTLE_S:
            fresh[key] = first  # its page may still be loading: look again next time
        else:
            known.add(hwnd)
    d["new"] = fresh
    d["known"] = [h for h in known if h in seen]
    for item in d["items"].values():
        if item["kind"] == "window" and item["state"] != "closed" and item["hwnd"] not in seen:
            item["state"] = "closed"


def close_items(items: list, sure: bool = False) -> list:
    """Ask each window to close, end a left-over process of its own, and return the ones still open."""
    live = DESK.windows()
    todo = [i for i in items if live.get(i["hwnd"], {}).get("pid") == i["pid"] and DESK.born(i["pid"]) == i["born"]]
    for i in list(todo):
        if i["exe"] in BROWSERS and not sure and not OWN_PROFILE.search(DESK.cmdline(i["pid"])) and DESK.page(i["hwnd"])[1] > 1:
            i["proven"] = False  # the owner added a tab of their own since
            todo.remove(i)
            i["state"] = "tabs"
            continue
        DESK.close_window(i["hwnd"])
    stop = time.time() + 4
    left = todo
    while left and time.time() < stop:
        time.sleep(0.2)
        live = DESK.windows()
        left = [i for i in left if live.get(i["hwnd"], {}).get("pid") == i["pid"]]
    for i in list(left):
        if i["proven"] and i["exe"] not in SHARED:
            DESK.end_process(i["pid"])
            left.remove(i)
    for i in items:
        i["state"] = "open" if i in left or i["state"] == "tabs" else "closed"
    return [i for i in items if i["state"] == "open"]


# ---------- hooks ----------

def is_cursor(p: dict) -> bool:
    return bool(os.environ.get("CURSOR_VERSION") or "cursor_version" in p or "conversation_id" in p)


def session_of(p: dict) -> str:
    return str(p.get("session_id") or p.get("conversation_id") or "")


def owner_of(session: str) -> Owner:
    return Owner(SESSION_VAR, session)


def on_a_desktop() -> bool:
    """This session's own commands can open windows in front of the owner (Windows, or WSL on it)."""
    return WIN or bool(os.environ.get("WSL_DISTRO_NAME"))


def helper(remote: bool) -> str:
    if remote:
        return 'python "$env:LOCALAPPDATA\\agent-window-cleanup\\%s"' % SHARED_NAME
    return '%s "%s"' % ("python" if WIN else "python3", Path(__file__).resolve())


def refuse(command: str, remote: bool) -> str:
    """Why this command may not run as it is, or ''."""
    if not command or re.match(r"\s*(?:git|gh)\s", command):
        return ""
    if EDGE.search(command) and not EDGE_ASKED.search(command):
        return ("window-cleanup: this command starts Microsoft Edge. Tests use Chrome, never Edge. Nobody has to look at it: "
                "`chrome --headless=new ...`. Someone does: `%s run <short name> --hold -- <command>`, then `open <address> --run "
                "<short name>` for each page; it uses one Chrome window with its own throwaway profile. Chrome is not on that "
                "PC: tell the owner, do not switch to Edge. Only when the owner asked for a test in Edge: add the comment "
                "`# owner asked for edge`." % helper(remote))
    if SAFE.search(command):
        return ""
    if not remote and OWN_PROFILE.search(command):
        return ""
    if OPENS.search(command):
        what = "opens a window or a browser page on the owner's screen"
    elif remote and RUNNERS.search(command):
        what = "runs tests on the owner's PC, where they can leave windows open"
    else:
        return ""
    return ("window-cleanup: this command %s, and nothing would close it afterwards. Send it again through the helper, "
            "which closes everything it opened:\n    %s run <short name> -- <the same command>\n"
            "(PowerShell text: --ps \"<text>\" in place of -- <command>. To click through it in later calls add --hold, then "
            "`end-run <short name>`; time limit --for SECONDS, default 600. Next try: the same with --again, it keeps the one window.) "
            "If nobody has to look at it, run it headless instead (`run` has --hidden for a page the program opens). If the owner "
            "asked you to open it for them to look at, add the comment `# for the owner`; if it cannot open a window, `# no "
            "window`.%s" % (what, helper(remote),
                            " If that PC has no such file yet: close what it opens in the same call and add `# closes its own`." if remote else ""))


def command_of(p: dict) -> str:
    i = p.get("tool_input")
    if isinstance(i, str):
        return i
    i = i if isinstance(i, dict) else {}
    return str(i.get("command") or i.get("input") or i.get("script") or "")


def on_pre(p: dict) -> dict | None:
    tool, command = str(p.get("tool_name") or ""), command_of(p)
    remote = REMOTE_TOOL.match(tool)
    why = ""
    if remote:
        why = refuse(command, True) if remote.group(1) == "start_process" or OPENS.search(command) or EDGE.search(command) else ""
    elif SHELL_TOOL.match(tool) and on_a_desktop():
        why = refuse(command, False)
    if why:
        if is_cursor(p):
            return {"permission": "deny", "user_message": "A test window would stay open.", "agent_message": why}
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                       "permissionDecisionReason": why}}
    if DESK.ok and not remote:
        with Ledger(session_of(p)) as d:
            busy = " ; ".join(d["running"].values()) if d["running"] else None
            look(d, owner_of(session_of(p)), busy)
            d["running"][str(p.get("tool_use_id") or "x")] = (command or tool)[:2000]
    return None


def on_post(p: dict) -> None:
    tool, i = str(p.get("tool_name") or ""), p.get("tool_input")
    i = i if isinstance(i, dict) else {}
    answer = p.get("tool_response", p.get("tool_output", p.get("result_json", "")))
    text = answer if isinstance(answer, str) else json.dumps(answer)
    opened, closed, app = TAB_OPEN.match(tool), TAB_CLOSE.match(tool), APP_OPEN.match(tool)
    if not (opened or closed or app or DESK.ok):
        return
    if opened and (i.get("tabId") or i.get("tab_id")):
        return  # moved a tab it already had
    with Ledger(session_of(p)) as d:
        items, now = d["items"], time.time()
        if opened and not p.get("error"):
            m = TAB_ID.search(text)
            place, tid = opened.group(1), m.group(1) if m else "browser"
            items["t%s:%s" % (_safe(place)[-24:], tid)] = {
                "kind": "tab", "place": place, "tab": tid, "title": "browser tab %s (%s)" % (tid, place),
                "state": "open", "asked": 0, "at": now, "proven": False}
        elif closed:
            ids = {str(x) for v in i.values() for x in (v if isinstance(v, list) else [v])}
            for t in items.values():
                if t["kind"] == "tab" and t["place"] == closed.group(1) and (t["tab"] in ids or not i or t["tab"] == "browser"):
                    t["state"] = "closed"
        elif app and not p.get("error"):
            name = str(i.get("app") or i.get("name") or i.get("bundle_id") or "an app")
            items.setdefault("a" + _safe(name)[-40:], {"kind": "app", "title": "app %s" % name, "state": "open",
                                                       "asked": 0, "at": now, "proven": False})
        if DESK.ok:
            command = d["running"].pop(str(p.get("tool_use_id") or "x"), None)
            look(d, owner_of(session_of(p)), command or command_of(p) or tool)


def describe(key: str, i: dict) -> str:
    if i["kind"] != "window":
        return "- %s: %s" % (key, i["title"])
    return "- %s: \"%s\" (%s%s), %s" % (key, i["title"][:80], i.get("exe") or "?", ", " + i["url"][:80] if i.get("url") else "",
                                        "opened by this session" if i["proven"] else
                                        "NOT PROVEN: it appeared while `%s` ran%s" % (
                                            i.get("command", "")[:60],
                                            ("; its page is served by " + i["server"] if i.get("server") else "") +
                                            ("; it has %d tabs" % i["tabs"] if i.get("tabs", 0) > 1 else "")))


def on_stop(p: dict) -> dict | None:
    session = session_of(p)
    with Ledger(session) as d:
        if DESK.ok:
            d["running"] = {}
            look(d, owner_of(session), None)
        due = {k: i for k, i in d["items"].items() if i["state"] == "open" and i["asked"] < 2}
        late = [i for i in due.values() if i["asked"] and i["proven"]]
        if late:  # it was asked and did nothing
            close_items(late)
            due = {k: i for k, i in due.items() if i["state"] == "open"}
        if not due:
            return None
        for i in due.values():
            i["asked"] += 1
    cmd = helper(False)
    lines = ["window-cleanup: this session opened these and they are still open on the owner's screen:"]
    lines += [describe(k, i) for k, i in due.items()]
    if any(i["kind"] == "window" for i in due.values()):
        lines.append("Close its windows now: %s close %s   (proven ones; for a NOT PROVEN one that is surely from your test "
                     "add its id and --sure. If it may be the owner's, leave it: `keep` it with that reason.)" % (cmd, session))
    if any(i.get("exe") == "msedge" and i["proven"] for i in due.values()):
        lines.append("One of them is Edge. Tests use Chrome, never Edge: change how that program opens its page.")
    if any(i["kind"] != "window" for i in due.values()):
        lines.append("Close each tab with the browser tool's own close call, and an app only if it was not open before you. "
                     "Closed another way: %s done %s <id>" % (cmd, session))
    lines.append("Only when the owner still needs it: %s keep %s <id> --why \"<reason>\", and say so in your reply. Proven windows "
                 "left without an answer are closed at the next stop." % (cmd, session))
    text = "\n".join(lines)
    return {"followup_message": text} if is_cursor(p) else {"decision": "block", "reason": text}


def publish() -> None:
    """Keep the newest copy of this file at one fixed path on the PC, so a remote session can call it."""
    target = home() / SHARED_NAME
    try:
        m = re.search(r"^VERSION = (\d+)", target.read_text(encoding="utf-8"), re.M)
        if m and int(m.group(1)) >= VERSION:
            return
    except OSError:
        pass
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".new-%d" % os.getpid())
    shutil.copyfile(Path(__file__).resolve(), tmp)
    os.replace(tmp, target)


def agent_process() -> list:
    """[pid, start time] of the program this session runs in, to tell later whether the session is still alive."""
    parents, pid = DESK.processes(), os.getpid()
    for _ in range(12):
        pid = parents.get(pid, 0)
        if not pid:
            break
        name = DESK.exe(pid)
        if name and not re.match(r"(python|py|sh|bash|cmd|powershell|pwsh|env)", name):
            return [pid, DESK.born(pid)]
    return []


def background(*args: str) -> None:
    flags = {"creationflags": 0x08000000 | 0x00000200} if WIN else {"start_new_session": True}
    env = {k: v for k, v in os.environ.items() if k not in (SESSION_VAR, RUN_VAR)}
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), *args], stdin=subprocess.DEVNULL, env=env,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, **flags)


def on_start(p: dict) -> None:
    if not DESK.ok:
        return
    publish()
    with Ledger(session_of(p)) as d:
        d["agent"] = agent_process()
        if not d["known"] and not d["items"]:
            d["known"] = list(DESK.windows())
    background("sweep")


def sweep() -> None:
    """Close what dead sessions left (proven, not kept), and drop old notes."""
    old = time.time() - KEEP_DAYS * 86400
    for sub in ("sessions", "claims", "runs", "profiles"):
        for f in (home() / sub).glob("*"):
            try:
                if f.stat().st_mtime < old:
                    shutil.rmtree(f, ignore_errors=True) if f.is_dir() else f.unlink()
            except OSError:
                pass
    for f in (home() / "sessions").glob("*.json"):
        try:
            agent = json.loads(f.read_text(encoding="utf-8")).get("agent")
        except (OSError, ValueError):
            continue
        if agent and DESK.born(agent[0]) != agent[1]:
            finish(f.stem)


def finish(session: str) -> list:
    """Close every proven window of the session that nobody asked to keep."""
    with Ledger(session) as d:
        if DESK.ok:
            look(d, owner_of(d["session"]), None)
        return close_items([i for i in d["items"].values()
                            if i["kind"] == "window" and i["state"] == "open" and i["proven"]])


# ---------- by hand ----------

def cmd_items(a) -> int:
    with Ledger(a.session) as d:
        if DESK.ok:
            look(d, owner_of(d["session"]), None)
        items = d["items"]
        ids = list(getattr(a, "id", []) or [])
        bad = [k for k in ids if k not in items]
        if bad:
            print("Not noted for this session, so not touched: %s" % ", ".join(bad))
            return 2
        if a.mode == "keep":
            for k in ids:
                items[k].update(state="kept", why=a.why)
        elif a.mode == "done":
            for k in ids:
                items[k]["state"] = "closed"
        elif a.mode == "close":
            chosen = [items[k] for k in ids] if ids else [i for i in items.values() if i["proven"]]
            chosen = [i for i in chosen if i["kind"] == "window" and i["state"] != "closed" and (ids or i["state"] == "open")]
            unsure = [i for i in chosen if not i["proven"] and not a.sure]
            for i in unsure:
                print("Not proven to be this session's, left open (add --sure): %s" % i["title"])
            left = close_items([i for i in chosen if i not in unsure], a.sure)
            for i in left:
                print("Did not close (it may be asking to save, or has other tabs now): %s" % i["title"])
            print("Closed %d." % (len(chosen) - len(unsure) - len(left)))
            if unsure or left:
                return 1
        for k, i in items.items():
            if i["state"] in ("open", "kept"):
                print(describe(k, i) + (" [kept: %s]" % i.get("why", "") if i["state"] == "kept" else ""))
    return 0


def chrome() -> str:
    """Path of Google Chrome on this PC, '' when it is not installed."""
    for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        exe = Path(os.environ.get(var, "")) / "Google/Chrome/Application/chrome.exe"
        if os.environ.get(var) and exe.is_file():
            return str(exe)
    return ""


NO_CHROME = "window-cleanup: Chrome is not installed on this PC, so %s. Tell the owner; do not use Edge instead."


def run_file(name: str) -> Path:
    return home() / "runs" / (_safe(name) + ".json")


def going(name: str) -> dict:
    """{run, pid, born} of the run with this name when it is still up, else {}."""
    try:
        r = json.loads(run_file(name).read_text(encoding="utf-8"))
        return r if r["born"] and DESK.born(r["pid"]) == r["born"] else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def profile_of(run: str) -> Path:
    return home() / "profiles" / _safe(run)


def cmd_open(a) -> int:
    """Show a page in the run's own Chrome. `run` points the BROWSER setting here. The same profile every time, so the
    first page opens the window and every later one is a tab in it."""
    run = going(a.run).get("run", "") if a.run else os.environ.get(RUN_VAR, "")
    if not run:
        print("window-cleanup: no run %sis going, so nothing was opened. Start one: run <name> --hold -- <command>"
              % ("named %s " % a.run if a.run else ""))
        return 1
    exe = chrome()
    if not exe:
        print(NO_CHROME % ("%s was not opened" % a.url))
        return 1
    env = dict(os.environ, **{RUN_VAR: run})
    env.pop(SESSION_VAR, None)
    subprocess.Popen([exe, "--user-data-dir=%s" % profile_of(run), "--no-first-run", "--no-default-browser-check",
                      *(["--headless=new"] if os.environ.get(HIDE_VAR) else []), a.url], env=env)
    return 0


def cmd_run(a) -> int:
    if not (a.ps or a.command):
        print("Nothing to run: give -- <command> or --ps \"<text>\".")
        return 2
    text = a.ps or subprocess.list2cmdline(a.command)
    if EDGE.search(text) and not a.edge:
        print("window-cleanup: not started, the command opens Microsoft Edge. Tests use Chrome (--edge only when the owner asked).")
        return 2
    flag = home() / "runs" / (_safe(a.name) + ".end")
    flag.parent.mkdir(parents=True, exist_ok=True)
    before = going(a.name)
    if before and not a.again:
        print("window-cleanup: a run named %s is still up. Next try of the same test: add --again. Another test: another "
              "name." % a.name)
        return 2
    if before:
        flag.write_text("again", encoding="utf-8")
        stop = time.time() + 30
        while flag.exists() and going(a.name) and time.time() < stop:
            time.sleep(0.2)
    if flag.exists():
        flag.unlink()
    run = before.get("run") or "%s-%d-%d" % (_safe(a.name), os.getpid(), int(time.time()))
    owner, me = Owner(RUN_VAR, run), os.getpid()
    run_file(a.name).write_text(json.dumps({"run": run, "pid": me, "born": DESK.born(me)}), encoding="utf-8")
    env = dict(os.environ, **{RUN_VAR: run})
    env.pop(SESSION_VAR, None)  # this run answers for its windows, not the session's own watch
    env.pop(HIDE_VAR, None)
    if a.hidden:
        env[HIDE_VAR] = "1"
    if WIN:
        env["BROWSER"] = '"%s" "%s" open %%s &' % (sys.executable.replace("\\", "/"),
                                                   str(Path(__file__).resolve()).replace("\\", "/"))
        if not chrome():
            print(NO_CHROME % "no page will open in this run", flush=True)
    argv = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", a.ps] if a.ps else a.command
    if WIN and not a.ps:
        argv = [shutil.which(argv[0]) or argv[0], *argv[1:]]
    d = {"known": [h for h, w in DESK.windows().items() if not (before and owner.has(w["pid"]))],
         "items": {}, "ports": [], "new": {}}
    stop = time.time() + min(max(a.limit, 5), 3600)
    try:
        child = subprocess.Popen(argv, env=env, **({} if WIN else {"start_new_session": True}))
    except OSError as e:
        print("window-cleanup: could not start it: %s" % e)
        return 127
    why, again = "the time limit", False
    try:
        while time.time() < stop:
            look(d, owner, text)
            if flag.exists():
                again = flag.read_text(encoding="utf-8") == "again"
                why = "the next try took over" if again else "end-run"
                break
            if child.poll() is not None and not a.hold:
                why = "the command finished"
                time.sleep(1.0)
                break
            time.sleep(0.4)
    except KeyboardInterrupt:
        why = "stopped"
    look(d, owner, text)
    wins = [i for i in d["items"].values() if i["state"] == "open"]
    kept = [i for i in wins if again and i["exe"] in BROWSERS and str(profile_of(run)) in DESK.cmdline(i["pid"])]
    left = close_items([i for i in wins if i["proven"] and i not in kept])
    code = child.poll()
    if WIN:
        for pid in DESK.processes():
            if owner.has(pid):
                exe = DESK.exe(pid)
                if exe not in SHARED or (not (again and exe in BROWSERS) and OWN_PROFILE.search(DESK.cmdline(pid))):
                    DESK.end_process(pid)
    else:
        import signal
        try:
            os.killpg(child.pid, signal.SIGTERM)
        except OSError:
            pass
    if not again:
        for _ in range(10):  # the browser lets go of its files a moment after it ends
            shutil.rmtree(profile_of(run), ignore_errors=True)
            if not profile_of(run).exists():
                break
            time.sleep(0.3)
        run_file(a.name).unlink()
    if flag.exists():
        flag.unlink()
    print("window-cleanup: done (%s). Closed %d window(s)." % (why, sum(i["state"] == "closed" for i in d["items"].values())))
    if kept:
        print("  its browser window stays up for the next try")
    if any(i["exe"] == "msedge" and i["proven"] for i in d["items"].values()) and not a.edge:
        print("  the program opened Edge by itself. Tests use Chrome: change how it opens its page, or start it without one "
              "and use `open`.")
    for i in left:
        print("  still open (it may be asking to save, or has other tabs now): %s" % i["title"])
    for i in wins:
        if not i["proven"]:
            print("  appeared during the run, not proven to be from it, left open: %s (%s)" % (i["title"], i["exe"]))
    return code if code is not None else 0


def cmd_end_run(a) -> int:
    flag = home() / "runs" / (_safe(a.name) + ".end")
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text("end", encoding="utf-8")
    for _ in range(80):
        time.sleep(0.25)
        if not flag.exists():
            print("Run %s ended and closed its windows." % a.name)
            return 0
    flag.unlink()
    print("No run named %s is going." % a.name)
    return 1


def hook(event: str) -> int:
    if (os.environ.get("AGENT_WINDOW_CLEANUP") or "").strip().lower() == "off":
        return 0
    raw = sys.stdin.buffer.read().decode("utf-8-sig", "replace")
    p = json.loads(raw or "{}")
    if not isinstance(p, dict) or not session_of(p):
        return 0
    use = p.get("tool_use_id")
    if not claim("%s|%s|%s" % (event, session_of(p), use or raw), 86400 if use else 15):
        return 0
    out = {"pre": on_pre, "post": on_post, "stop": on_stop, "start": on_start,
           "end": lambda q: background("finish", session_of(q)) if DESK.ok else None}[event](p)
    if out:
        print(json.dumps(out))
    return 0


def main(argv: list | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("start", "pre", "post", "stop", "end"):
        try:
            return hook(argv[0])
        except Exception as e:  # never in the way of the session
            print("window-cleanup: skipped (%s: %s)" % (type(e).__name__, e), file=sys.stderr)
            return 0
    command = []
    if "--" in argv:
        command, argv = argv[argv.index("--") + 1:], argv[:argv.index("--")]
    ap = argparse.ArgumentParser(prog="window_cleanup", description="Close the windows a test opened, and only those.")
    sub = ap.add_subparsers(dest="mode", required=True)
    for mode in ("list", "close", "keep", "done"):
        s = sub.add_parser(mode)
        s.add_argument("session")
        if mode != "list":
            s.add_argument("id", nargs="*" if mode == "close" else "+")
        if mode == "close":
            s.add_argument("--sure", action="store_true")
        if mode == "keep":
            s.add_argument("--why", required=True)
    r = sub.add_parser("run")
    r.add_argument("name")
    r.add_argument("--for", dest="limit", type=float, default=600)
    r.add_argument("--hold", action="store_true")
    r.add_argument("--ps")
    r.add_argument("--hidden", action="store_true")
    r.add_argument("--again", action="store_true")
    r.add_argument("--edge", action="store_true", help="only when the owner asked for a test in Edge")
    sub.add_parser("end-run").add_argument("name")
    o = sub.add_parser("open")
    o.add_argument("url")
    o.add_argument("--run")
    sub.add_parser("finish").add_argument("session")
    sub.add_parser("sweep")
    a = ap.parse_args(argv)
    a.command = command
    if a.mode == "finish":
        finish(a.session)
        return 0
    if a.mode == "sweep":
        sweep()
        return 0
    return {"run": cmd_run, "end-run": cmd_end_run, "open": cmd_open}.get(a.mode, cmd_items)(a)


if __name__ == "__main__":
    sys.exit(main())
