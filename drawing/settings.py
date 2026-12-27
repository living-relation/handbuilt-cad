"""Title-block defaults and the drawing initials rule for the drawing engine.

Company (the title block's full-width top row, DRAWING-RULES 43; the owner 2026-12-21: no project name), looked up per
drawing, first match wins, for the company name (`company`) and the logo picture (`logo`, a PNG or JPG path):
  1. the spec itself: spec['company'], spec['logo']
  2. environment: DRAWING_COMPANY, DRAWING_LOGO
  3. <repo>/local.toml  [drawing] company = "...", logo = "..."   (see local.toml.example; a relative logo path is
     taken from the repo root)
  4. neutral default: company "COMPANY", no logo
The logo picture is shown when set and readable, else the company name as bold text.
A blank company box on purpose: company = False (spec `company: False`, JSON false, local.toml `company = false`). That
stops the lookup and leaves the cell empty; an empty string or None still means "not set" and falls through to the next
source.

Whose design it is (the owner, 2026-12-22: "Title block logo needs to be locked in for spark owned designs"; DRAWING-RULES
43). `company_row(spec)` decides the row for the part, assembly and weldment drawings:
  - no `customer` in the spec: the owner's design (Spark). The row is LOCKED to this PC's company and logo (DRAWING_* env,
    else local.toml [drawing]). A spec `company` or `logo` is ignored and listed in the checks report; no logo on this PC
    prints the company name and lists "logo not set on this PC".
  - `customer: "<name>"`: a customer's design. The row shows the spec `logo` when given, else the customer's name; never
    this PC's logo.
  - `customer: False`: not the owner's design and no customer named: a blank company box (replaces spec `company: False`,
    which the lock now ignores).
  - the owner's personal project (the owner's 2026-12-22 report: a personal project's drawings printed the Spark logo on
    the work PC): spec `personal: True`, or the working repo marked once in a committed `handbuilt-cad.toml` at its
    root (`[drawing] personal = true`, found from the drawing script's folder, the current folder or the STEP's
    folder, never above the repo's .git). The row shows this PC's personal name and logo (DRAWING_PERSONAL_COMPANY /
    DRAWING_PERSONAL_LOGO, else local.toml [drawing] personal_company / personal_logo), else a blank box; never the
    company logo. `customer` still wins; spec `personal: False` makes one drawing in a personal repo a company design.

Initials (DRAWN in the title block, BY in the rev log). The rule:
  - DRAWN = the initials on Rev A of that drawing's rev log. It never changes after Rev A.
  - BY    = the initials of the PERSON WHO REQUESTED that change. Never an agent or tool name.
  - Nobody's initials are hard-coded, and nothing is ever guessed.
The requester's initials come from, first match wins:
  1. environment: DRAWING_INITIALS
  2. the per-computer file ~/.drawing-initials (Windows: %USERPROFILE%\\.drawing-initials; one line, e.g. "DG")
  3. WSL only: the Windows profile's .drawing-initials (/mnt/c/Users/*/.drawing-initials, when exactly one value is found)
If none is set: a human at a terminal is asked once and the answer is saved to ~/.drawing-initials; with no
terminal (an agent, CI) the tool STOPS with InitialsMissing. A tool never invents a name.
"""
import glob
import os
import re
import sys

try:
    import tomllib
except ImportError:          # Python < 3.11
    tomllib = None

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
DEFAULTS = {'company': 'COMPANY', 'logo': ''}
ENV = {'company': 'DRAWING_COMPANY', 'logo': 'DRAWING_LOGO'}
PERSONAL_ENV = {'company': 'DRAWING_PERSONAL_COMPANY', 'logo': 'DRAWING_PERSONAL_LOGO'}
PROJECT_FILE = 'handbuilt-cad.toml'      # committed at a working repo's root; marks the owner's personal project once

INITIALS_ENV = 'DRAWING_INITIALS'
INITIALS_FILENAME = '.drawing-initials'
INITIALS_RE = re.compile(r'^[A-Z]{2,4}$')
# Names of agents and tools, and placeholders: never a valid DRAWN / BY (lower case; initials are compared upper-cased).
BANNED = frozenset(n.lower() for n in (
    'claude', 'stevecad', 'steve', 'sc', 'grok', 'grokbot', 'fairsolid', 'cursor', 'codex', 'gpt', 'gemini', 'copilot',
    'agent', 'bot', 'tool', 'system', 'auto', 'script', 'unknown', 'none', 'null', 'tbd', 'xx', 'xxx'))


class InitialsMissing(RuntimeError):
    """No requester initials configured and no human to ask."""


def bad_initials(s):
    """Why `s` is not valid DRAWN / BY initials, or None when it is fine."""
    s = (s or '').strip()
    if not s:
        return 'blank'
    if s.lower() in BANNED or re.sub(r'[^a-z]', '', s.lower()) in BANNED:
        return f'{s!r} is an agent / tool / placeholder name'
    if not INITIALS_RE.match(s.upper()):
        return f'{s!r} is not 2-4 letters (a person\'s initials)'
    return None


def check_initials(s):
    """Return `s` normalised (upper case) or raise ValueError."""
    why = bad_initials(s)
    if why:
        raise ValueError(f'bad initials: {why}')
    return s.strip().upper()


def initials_path(home=None):
    return os.path.join(home or os.path.expanduser('~'), INITIALS_FILENAME)


def _read_file(p):
    try:
        with open(p, encoding='utf-8') as f:
            return f.readline().strip()
    except OSError:
        return ''


def read_initials(environ=None, home=None, windows_homes=None):
    """The configured requester initials, or '' when none is set. Does not prompt and does not validate."""
    environ = os.environ if environ is None else environ
    v = (environ.get(INITIALS_ENV) or '').strip()
    if v:
        return v
    v = _read_file(initials_path(home))
    if v:
        return v
    if windows_homes is None:
        windows_homes = glob.glob('/mnt/c/Users/*') if os.path.isdir('/mnt/c/Users') else []
    found = {_read_file(os.path.join(h, INITIALS_FILENAME)) for h in windows_homes} - {''}
    return found.pop() if len(found) == 1 else ''


def requester_initials(environ=None, home=None, windows_homes=None, stdin=None, stdout=None, ask=input):
    """The initials of the person requesting this drawing change, validated.

    Missing + interactive terminal: ask once and save ~/.drawing-initials. Missing + no terminal: raise InitialsMissing."""
    v = read_initials(environ, home, windows_homes)
    if v:
        return check_initials(v)
    stdin = sys.stdin if stdin is None else stdin
    stdout = sys.stdout if stdout is None else stdout
    p = initials_path(home)
    if not (stdin and stdout and stdin.isatty() and stdout.isatty()):
        raise InitialsMissing(
            f'No drawing initials set. Put the requesting person\'s initials (2-4 letters, e.g. DG) in {p} '
            f'or set {INITIALS_ENV}. Agents must not guess or use an agent / tool name: ask the person who is requesting '
            f'the change, or stop.')
    while True:
        a = ask('Drawing initials of the person requesting this change (2-4 letters, saved to %s): ' % p)
        why = bad_initials(a)
        if not why:
            break
        print('  ' + why, file=stdout)
    a = a.strip().upper()
    with open(p, 'w', encoding='utf-8', newline='\n') as f:
        f.write(a + '\n')
    return a


def read_local(root=ROOT):
    p = os.path.join(root, 'local.toml')
    if not os.path.isfile(p) or tomllib is None:
        return {}
    with open(p, 'rb') as f:
        return tomllib.load(f)


def title_defaults(root=ROOT, environ=None):
    """{'company': ..., 'logo': ...} from env, then local.toml [drawing], then the neutral defaults."""
    environ = os.environ if environ is None else environ
    sec = (read_local(root).get('drawing') or {})
    out = {}
    for k, d in DEFAULTS.items():
        if k == 'company' and sec.get(k) is False and not environ.get(ENV[k]):
            out[k] = False                                  # local.toml asks for a blank company box
            continue
        out[k] = environ.get(ENV[k]) or sec.get(k) or d
        if k == 'logo' and out[k] and not environ.get(ENV[k]) and not os.path.isabs(out[k]):
            out[k] = os.path.join(root, out[k])
    return out


def title_info(info, root=ROOT, environ=None):
    """Fill a missing / empty 'company' and 'logo' in a title-block info dict (spec values win). company False is an
    explicit blank and is kept (the box prints nothing). 'drawn' is never defaulted here: the caller sets it from Rev A
    of the rev log (dwg.resolve_drawn)."""
    d = title_defaults(root, environ)
    out = dict(info)
    for k in DEFAULTS:
        if out.get(k) is False:                             # company False = blank box, logo False = no logo (company_row)
            continue
        if not out.get(k):
            out[k] = d[k]
    return out


LOGO_EXT = ('.png', '.jpg', '.jpeg')


def _logo_ok(path):
    return bool(path) and os.path.isfile(str(path)) and str(path).lower().endswith(LOGO_EXT)


def _blank(v):
    return v is None or (isinstance(v, str) and not v.strip())


def project_file(spec=None, starts=None, name=PROJECT_FILE):
    """The working repo's handbuilt-cad.toml (or another file of the project, `name`), or None. Looked for from the drawing script's folder, the current folder
    and the STEP file's folder (spec 'project_dir' first when given), walking up to the repo's .git and never above it;
    a folder with no .git above it, and this plugin's own folder, have none."""
    spec = spec or {}
    if starts is None:
        starts = [spec.get('project_dir')]
        if sys.argv and sys.argv[0] and os.path.isfile(sys.argv[0]):
            starts.append(os.path.dirname(os.path.abspath(sys.argv[0])))
        starts.append(os.getcwd())
        if spec.get('file'):
            starts.append(os.path.dirname(os.path.abspath(str(spec['file']))))
    plugin = os.path.realpath(ROOT)
    for d in starts:
        if not d or not os.path.isdir(str(d)):
            continue
        d, found = os.path.realpath(str(d)), None
        while True:
            if d == plugin:
                break
            if found is None and os.path.isfile(os.path.join(d, name)):
                found = os.path.join(d, name)
            if os.path.exists(os.path.join(d, '.git')):
                if found:
                    return found
                break
            up = os.path.dirname(d)
            if up == d:
                break
            d = up
    return None


def read_project(path):
    if not path or tomllib is None:
        return {}
    try:
        with open(path, 'rb') as f:
            return tomllib.load(f)
    except (OSError, ValueError):
        return {}


def personal_mark(spec, project=None):
    """(personal?, where it came from). spec 'personal' wins either way; else the working repo's handbuilt-cad.toml
    [drawing] personal. project: a path to that file, False to skip the lookup, None to look for it."""
    v = (spec or {}).get('personal')
    if v is not None:
        return bool(v), 'spec'
    p = project_file(spec) if project is None else (project or None)
    if p and (read_project(p).get('drawing') or {}).get('personal') is True:
        return True, p
    return False, None


def personal_defaults(root=ROOT, environ=None):
    """This PC's name and logo for the owner's personal projects: DRAWING_PERSONAL_* env, then local.toml [drawing]
    personal_company / personal_logo; False when not set (a blank box, never the company's name or logo)."""
    environ = os.environ if environ is None else environ
    sec = (read_local(root).get('drawing') or {})
    company = environ.get(PERSONAL_ENV['company']) or sec.get('personal_company') or False
    logo = environ.get(PERSONAL_ENV['logo']) or sec.get('personal_logo') or False
    if logo and not environ.get(PERSONAL_ENV['logo']) and not os.path.isabs(logo):
        logo = os.path.join(root, logo)
    return {'company': company, 'logo': logo}


def company_row(spec, root=ROOT, environ=None, project=None):
    """The company row for one drawing (DRAWING-RULES 43, the owner 2026-12-22). Returns {'company', 'logo', 'report'}:
    company is a name or False (blank box), logo a path or False (none), so title_info never fills them again.
    report goes into <pdf>.checks.json as 'company_row': owner ('spark' | 'customer' | 'personal' | 'none'), company,
    logo, ignored (spec values the lock did not use), problems (e.g. 'logo not set on this PC') and, for a personal
    project, personal_from ('spec' or the handbuilt-cad.toml that marks the repo). project: see personal_mark."""
    spec = spec or {}
    sc, sl, cust = spec.get('company'), spec.get('logo'), spec.get('customer')
    ignored, problems = [], []
    personal, personal_from = (False, None) if cust is False or not _blank(cust) else personal_mark(spec, project)
    if cust is False:                                       # not the owner's design, no customer named: blank box
        company, logo, owner = False, False, 'none'
        if not _blank(sl):
            logo, owner = sl, 'customer'
        if sc not in (None, False, '') and not (isinstance(sc, str) and not sc.strip()):
            ignored.append(f"spec company {sc!r} ignored: customer False prints a blank box")
    elif not _blank(cust):                                  # a customer's design: their logo, else their name
        company, logo, owner = str(cust).strip(), (False if _blank(sl) else sl), 'customer'
        if not _blank(sc) and sc is not False and str(sc).strip() != company:
            ignored.append(f"spec company {sc!r} ignored: customer {company!r} is printed")
        if logo and not _logo_ok(logo):
            problems.append(f"customer logo {logo!r} not found or not PNG/JPG: customer name printed")
    elif personal:                                          # the owner's personal project: never the company logo
        d = personal_defaults(root, environ)
        company, logo, owner = d['company'], d['logo'], 'personal'
        for k, v in (('company', sc), ('logo', sl)):
            if not _blank(v) and v is not False and str(v) != str(d[k] or ''):
                ignored.append(f"spec {k} {v!r} ignored: a personal project prints this PC's personal_{k} "
                               f"(local.toml [drawing]) or a blank box")
        if logo and not _logo_ok(logo):
            problems.append(f"personal logo not found on this PC: {logo!r} (local.toml [drawing] personal_logo)")
            logo = False
    else:                                                   # the owner's design: locked to this PC's company and logo
        d = title_defaults(root, environ)
        company, logo, owner = d['company'], d['logo'] or False, 'spark'
        if (sc is False or not _blank(sc)) and sc != company:
                ignored.append(f"spec company {sc!r} ignored: the company row is locked for the owner's designs "
                               f"(add customer: <name> for a customer's design, customer: False for a blank box)")
        if not _blank(sl) and os.path.abspath(str(sl)) != os.path.abspath(str(logo or '')):
            ignored.append(f"spec logo {sl!r} ignored: the company row is locked for the owner's designs")
        if company is not False:
            if not logo:
                problems.append('logo not set on this PC (local.toml [drawing] logo): company name printed')
            elif not _logo_ok(logo):
                problems.append(f"logo not found on this PC: {logo!r} (local.toml [drawing] logo): company name printed")
    report = dict(owner=owner, company=company, logo=logo or None, ignored=ignored, problems=problems)
    if personal and owner == 'personal':
        report['personal_from'] = personal_from
    return dict(company=company, logo=logo, report=report)


def company_text(info):
    """The company name to print: '' for an explicit blank (company False) or none set."""
    v = info.get('company')
    return '' if v is False or v is None else str(v)
