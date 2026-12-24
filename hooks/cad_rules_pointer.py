"""SessionStart hook: point the agent at the handbuilt-cad CAD rules (the user's G9 a, 2026-11-25).

The CAD rules for projects live in CAD-RULES.md (numbered "CAD and drawing rules") and drawing/DRAWING-RULES.md.
Nothing loaded them on their own, so sessions doing CAD work in other repos never read them. This hook adds a short
pointer to every session's context:
- the working folder shows CAD work (model files, a cad/ or models folder, MADE-WITH.md, a Fusion build script):
  read the rules before any CAD change, load the matching handbuilt-cad skill, and every rule title is listed;
- otherwise (a project that has not decided it is a CAD project yet): one line saying to read them first if the
  session turns to CAD work;
- the working folder is the handbuilt-cad repo itself: one line saying the CAD rules are for projects.
Outside the plugin repo it also says: report plugin problems to the user as a handoff, never change the plugin.
Rule titles and their count are read from CAD-RULES.md at run time, so a new rule never drifts out of the hook.
It also names CAD_HOME, the handbuilt-cad clone that holds the tools (env CAD_HOME, else the setup env file), and the CAD
programs setup recorded for this PC in the toolkit's local.toml (FreeCAD, Fusion, other CAD the owner has; DECISIONS
2026-12-22), so the agent knows what it may be able to use.

Read-only, stdlib only, Linux / macOS / Windows. Prints one JSON object on stdout (Claude Code SessionStart
hookSpecificOutput.additionalContext; in Cursor, where it runs from the sessionStart hook list, additional_context)
and exits 0. Any error still exits 0 with the short line, so a session is never blocked. A plugin copy that does
not hold CAD-RULES.md (an older Cursor copy) points at the file in CAD_HOME when that clone has it.

    python3 hooks/cad_rules_pointer.py [folder]     (folder defaults to the payload's cwd, else the current folder)
"""
import json
import os
import re
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
MODEL_EXT = {'.step', '.stp', '.f3d', '.f3z', '.fcstd', '.3mf', '.stl', '.iges', '.igs', '.dxf', '.sldprt', '.sldasm',
             '.x_t', '.x_b', '.sat', '.ipt', '.iam'}
MARKER_FILES = {'hb-drawing-template.json', 'made-with.md', 'drawing-revs.md', 'build_fusion.py', 'revlog.md'}
CAD_DIRS = {'cad', 'models', 'cad-parts', 'drawings'}
SKIP_DIRS = {'.git', 'node_modules', '.venv', 'venv', '__pycache__', '.claude', '.cursor', 'archives', '_archive'}
MAX_DEPTH = 3
MAX_ENTRIES = 5000


def cad_signals(root):
    """Return a short list of reasons the folder looks like CAD work (empty = none found)."""
    found = []
    seen = 0
    root = Path(root)
    if not root.is_dir():
        return found
    stack = [(root, 0)]
    while stack and len(found) < 3 and seen < MAX_ENTRIES:
        d, depth = stack.pop()
        try:
            entries = list(os.scandir(d))
        except OSError:
            continue
        for e in entries:
            seen += 1
            name = e.name.lower()
            try:
                is_dir = e.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if is_dir:
                if name in SKIP_DIRS:
                    continue
                if name in CAD_DIRS and depth < 2:
                    found.append('folder ' + os.path.relpath(e.path, root))
                if depth + 1 <= MAX_DEPTH:
                    stack.append((Path(e.path), depth + 1))
            elif name in MARKER_FILES or os.path.splitext(name)[1] in MODEL_EXT:
                found.append('file ' + os.path.relpath(e.path, root))
            if len(found) >= 3:
                break
    return found


def rule_titles(rules_file):
    """(number, title) for each numbered rule under '## CAD and drawing rules' in CAD-RULES.md."""
    try:
        text = Path(rules_file).read_text(encoding='utf-8')
    except OSError:
        return []
    m = re.search(r'^## CAD and drawing rules\n(.*?)(?=^## |\Z)', text, re.M | re.S)
    if not m:
        return []
    out = []
    for n, line in re.findall(r'^(\d+)\. (.+)$', m.group(1), re.M):
        bold = re.match(r'\*\*(.+?)\*\*', line)
        title = bold.group(1) if bold else line.split('. ')[0][:60]
        out.append((int(n), title.strip().rstrip('.')))
    return out


def cad_home(env=None, env_file=None):
    """The handbuilt-cad clone with the tools and venv: $CAD_HOME, else the CAD_HOME line setup wrote, else ''."""
    env = os.environ if env is None else env
    if env.get('CAD_HOME'):
        return env['CAD_HOME']
    f = Path(env_file) if env_file else Path.home() / '.config' / 'handbuilt-cad' / 'env.sh'
    try:
        m = re.search(r'CAD_HOME="\$\{CAD_HOME:-([^}"]+)\}"', f.read_text(encoding='utf-8'))
    except OSError:
        return ''
    return m.group(1) if m else ''


def _toml(path):
    """{section: {key: value}} for the simple one-line 'key = "value"' entries setup writes; {} when unreadable."""
    out, sec = {}, ''
    try:
        lines = Path(path).read_text(encoding='utf-8-sig').splitlines()
    except OSError:
        return {}
    for line in lines:
        h = re.match(r'\s*\[([^\]]*)\]', line)
        if h:
            sec = h.group(1).strip()
            continue
        m = re.match(r"\s*([A-Za-z0-9_]+)\s*=\s*(?:'([^']*)'|\"((?:[^\"\\]|\\.)*)\")", line)
        if m:
            val = m.group(2) if m.group(2) is not None else m.group(3).replace('\\\\', '\\').replace('\\"', '"')
            out.setdefault(sec, {})[m.group(1)] = val
    return out


def apps_note(home='', env=None):
    """One line naming the CAD programs setup recorded (local.toml [paths] freecad_dir and [apps]); '' when none."""
    env = os.environ if env is None else env
    files = [Path(home) / 'local.toml'] if home else []
    local = env.get('LOCALAPPDATA')
    if local:
        try:
            clone = json.loads((Path(local) / 'handbuilt-cad' / 'setup-id.json').read_text(encoding='utf-8')).get('clone')
            if clone:
                files.append(Path(clone) / 'local.toml')
        except (OSError, ValueError, AttributeError):
            pass
    for f in files:
        t = _toml(f)
        if not t:
            continue
        apps, have = t.get('apps', {}), []
        if t.get('paths', {}).get('freecad_dir'):
            have.append('FreeCAD (%s)' % t['paths']['freecad_dir'])
        if apps.get('fusion'):
            have.append('Autodesk Fusion')
        have += [x.strip() for x in apps.get('other_cad_found', '').split(';') if x.strip()]
        named = [x.strip() for x in apps.get('other_cad', '').split(';') if x.strip()]
        if named:
            have.append('named by the owner: ' + ', '.join(named))
        if have:
            return (' CAD PROGRAMS ON THIS PC (recorded by handbuilt-cad setup in %s): %s. Use one only when the task '
                    'calls for it and the project\'s rules allow it.' % (f, '; '.join(have)))
    return ''


def is_plugin_folder(folder):
    try:
        f = Path(folder).resolve()
    except OSError:
        return False
    if f == PLUGIN or PLUGIN in f.parents:
        return True
    for d in (f, *f.parents):
        manifest = d / '.claude-plugin' / 'plugin.json'
        if manifest.is_file():
            try:
                return json.loads(manifest.read_text(encoding='utf-8')).get('name') == 'handbuilt-cad'
            except (OSError, ValueError):
                return False
    return False


def lock_note(rules):
    script = PLUGIN / 'tools' / 'app-lock' / 'app-lock.ps1'
    return (' APP LOCKS: before driving local Fusion Desktop or the harness.design desktop app on the PC, acquire its '
            'per-PC lock, check in every 10 min and release when done (%s "App locks"): powershell -NoProfile '
            '-ExecutionPolicy Bypass -File "%s" acquire|checkin|release -Name fusion-desktop|harness-design '
            '-Holder <your name>. Never delete a lock file by hand. TEST WINDOWS: when a test on the desktop or in a '
            'browser ends, close every window, tab and terminal it opened unless the user still needs it, and only '
            'those; test browsers are Chrome, never Edge, one window for every try (%s "Test windows").' % (rules, script, rules))


def problem_note(rules):
    return (' PLUGIN PROBLEMS: if a handbuilt-cad skill, tool, hook or rule is broken or wrong, do not change or push '
            'the plugin repo or its installed copy; give the user the short plugin-problem block for the "HB and WS '
            'Plugins" project (%s "Problems with the handbuilt-cad plugin").' % rules)


def update_note():
    return (' PLUGIN UPDATES: when the plugin update hook says handbuilt-cad changed during this session, end your next '
            'reply with its one plain line: "HB updated: <what changed>". One such line per reply at most: the newest '
            'replaces earlier ones not shown yet.')


def is_cursor(payload):
    return bool(os.environ.get('CURSOR_VERSION') or 'cursor_version' in payload or 'conversation_id' in payload)


def rules_root(home=''):
    """The folder whose CAD-RULES.md the pointer names: this plugin copy, else the CAD_HOME clone when only it has one."""
    if not (PLUGIN / 'CAD-RULES.md').is_file() and home and (Path(home) / 'CAD-RULES.md').is_file():
        return Path(home)
    return PLUGIN


def message(signals, plugin_self=False, home='', apps=''):
    root = rules_root(home)
    rules = root / 'CAD-RULES.md'
    drawing = root / 'drawing' / 'DRAWING-RULES.md'
    where = (' Tools and venv: CAD_HOME=%s (run tools as $CAD_HOME/tools/...).' % home) if home else (
        ' CAD_HOME is not set on this machine (no handbuilt-cad clone with setup run), so tools/... scripts cannot run here.')
    if plugin_self:
        return ('HANDBUILT-CAD RULES: this is the handbuilt-cad plugin repo itself; follow its AGENTS.md. The CAD rules '
                'in %s are for the projects that use the plugin.%s%s' % (rules, lock_note(rules), update_note()))
    if signals:
        titles = rule_titles(rules)
        listed = '; '.join('%d %s' % t for t in titles) if titles else 'see the file'
        return ('HANDBUILT-CAD RULES: this folder shows CAD work (%s). Before any CAD change (models, drawings, '
                'BOMs, fasteners, Fusion or script builds), read the CAD rules in %s ("CAD and drawing rules", %d rules) '
                'and %s, and load the matching handbuilt-cad skill (cad-drawing, cnc-part-check, '
                'primary-source-spec-check, publish-to-models, sim-stack ...). Rule titles: %s. The project\'s own rules '
                'still bind where they are stricter.%s%s%s%s%s' % (', '.join(signals), rules, len(titles), drawing, listed, where,
                                                                apps, problem_note(rules), lock_note(rules), update_note()))
    return ('HANDBUILT-CAD RULES: if this session turns to CAD work (models, drawings, STEP or Fusion files, '
            'fasteners, BOMs), read the CAD rules in %s first.%s%s%s%s' % (rules, apps, problem_note(rules), lock_note(rules),
                                                                  update_note()))


def main(argv):
    folder = argv[1] if len(argv) > 1 else None
    payload = {}
    if folder is None:
        try:
            raw = '' if sys.stdin is None or sys.stdin.isatty() else sys.stdin.read()
            payload = json.loads(raw) if raw.strip() else {}
            if not isinstance(payload, dict):
                payload = {}
            roots = payload.get('workspace_roots')
            folder = payload.get('cwd') or (roots[0] if isinstance(roots, list) and roots else None)
        except (ValueError, OSError):
            folder = None
    folder = folder or os.getcwd()
    try:
        own = is_plugin_folder(folder)
        sig = [] if own else cad_signals(folder)
        home = cad_home()
        text = message(sig, own, home, '' if own else apps_note(home))
    except Exception:          # never block a session
        text = message([])
    if is_cursor(payload):
        out = {'additional_context': text}
    else:
        out = {'hookSpecificOutput': {'hookEventName': 'SessionStart', 'additionalContext': text}}
    sys.stdout.write(json.dumps(out) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
