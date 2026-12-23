"""CAD programs in PC setup (DECISIONS 2026-12-22): FreeCAD is found or installed (part freecad), WSL with Ubuntu is
installed when missing (part wsl), Fusion is offered but never installed unasked, other CAD programs are recorded in
local.toml [apps] for the session hook, and the Desktop shortcut is always made."""
import json
import re
import sys
from pathlib import Path

import pytest

from test_no_clone_setup import PWSH, SETUP, needs_ps, run_ps

ROOT = Path(__file__).resolve().parents[1]
PS1 = SETUP.read_text(encoding="utf-8")


def _ps_value(name):
    return re.search(r"^\$%s = '([^']*)'" % name, PS1, re.M).group(1)


def test_freecad_pin_matches_the_lock_file():
    lock = (ROOT / "cad-tools.lock.yaml").read_text(encoding="utf-8")
    block = lock[lock.index("  freecad:"):lock.index("  pip_info:")]
    ver = re.search(r"version: (\S+)", block).group(1)
    sha = re.search(r"sha256: (\S+)", block).group(1)
    url = re.search(r"url: (\S+)", block).group(1)
    assert _ps_value("FcVer") == ver
    assert _ps_value("FcSha") == sha
    assert url == "https://github.com/FreeCAD/FreeCAD/releases/download/%s/FreeCAD_%s-Windows-x86_64-py311.7z" % (ver, ver)
    assert '$FcUrl = "https://github.com/FreeCAD/FreeCAD/releases/download/$FcVer/FreeCAD_$FcVer-Windows-x86_64-py311.7z"' in PS1


def test_installs_are_per_user_checked_and_never_unasked():
    assert "Get-FileHash $fz -Algorithm SHA256" in PS1, "the FreeCAD download is hash-checked"
    assert "'System32\\tar.exe') -xf $fz" in PS1, "Windows' own tar by full path (a Git Bash tar can't read .7z)"
    assert "Join-Path $Local \"Programs\\FreeCAD $FcVer\"" in PS1, "FreeCAD goes outside the toolkit, per user"
    assert "Get-AuthenticodeSignature" in PS1 and "'--quiet'" in PS1, "Fusion: Autodesk-signed, silent per-user installer"
    assert "if (-not $FusionFound -and $DoFusion)" in PS1 and "$DoFusion = [bool]$InstallFusion" in PS1
    assert "if ($interactive -and -not $NoPopup)" in PS1, "questions only on a run a person started by hand"
    assert "-Verb RunAs" in PS1 and "exit 6" in PS1, "WSL: one permission prompt; a restart stops with exit 6"
    assert "if ($NoPopup) { throw" in PS1, "the automatic re-run never opens a window"


def test_shortcut_always_made_before_wsl():
    assert "\n  shortcut " not in PS1[PS1.index("$PartText"):PS1.index("$OldOffered")]
    assert PS1.index("handbuilt-cad setup.lnk") < PS1.index("# 6. WSL half"), "a WSL restart can use the shortcut"
    assert "if ($Chosen.Contains('shortcut'))" not in PS1


def test_uninstall_never_removes_cad_programs():
    un = (ROOT / "scripts" / "uninstall.ps1").read_text(encoding="utf-8")
    assert "FreeCAD and its settings" in un and "Remove-Item" not in un.split("Never removed")[1]
    assert "Programs\\FreeCAD" not in un and "webdeploy" not in un


@needs_ps
def test_whatif_reports_cad_programs_and_writes_nothing(tmp_path):
    p = run_ps(SETUP, ["-WhatIf", "-NoRelocate", "-MinFreeGB", "0", "-Pieces", "venv,freecad,wsl,shortcut"],
               env={"LOCALAPPDATA": str(tmp_path), "CI": "1"})
    assert p.returncode == 0, p.stdout + p.stderr
    out = p.stdout
    assert "Parts: venv, freecad, wsl" in out, "an old part name 'shortcut' is accepted"
    assert "WOULD  shortcut" in out and "install FreeCAD 1.1.4 for this user" in out
    assert "ASK    fusion" in out and "FOUND  other" in out
    assert not any(tmp_path.iterdir()), "a dry run writes nothing"


@needs_ps
def test_whatif_finds_an_existing_freecad(tmp_path):
    fc = tmp_path / "Programs" / "FreeCAD 1.1.4" / "bin"
    fc.mkdir(parents=True)
    (fc / "freecad.exe").write_text("", encoding="utf-8")
    p = run_ps(SETUP, ["-WhatIf", "-NoRelocate", "-MinFreeGB", "0", "-Pieces", "freecad"],
               env={"LOCALAPPDATA": str(tmp_path), "CI": "1"})
    assert p.returncode == 0, p.stdout + p.stderr
    assert "FOUND  freecad" in p.stdout and "WOULD  freecad  install" not in p.stdout


@needs_ps
def test_saved_choice_gets_parts_added_since(tmp_path):
    (tmp_path / "handbuilt-cad").mkdir()
    stamp = tmp_path / "handbuilt-cad" / "setup-id.json"
    stamp.write_text(json.dumps({"setup_id": "x", "pieces": ["venv", "shortcut"]}), encoding="utf-8")
    p = run_ps(SETUP, ["-WhatIf", "-NoRelocate"], env={"LOCALAPPDATA": str(tmp_path), "CI": "1"})
    assert p.returncode == 0, p.stdout + p.stderr
    assert "Parts: venv, freecad (as chosen last time)" in p.stdout
    assert "New since last time, switched on: freecad" in p.stdout
    stamp.write_text(json.dumps({"setup_id": "x", "pieces": ["venv"], "offered": ["venv", "models", "freecad", "wsl", "sim", "cursor", "cleanup"]}), encoding="utf-8")
    p = run_ps(SETUP, ["-WhatIf", "-NoRelocate"], env={"LOCALAPPDATA": str(tmp_path), "CI": "1"})
    assert "Parts: venv (as chosen last time)" in p.stdout and "New since" not in p.stdout


def _functions():
    start = PS1.index("function Get-LocalSetting")
    return PS1[start:PS1.index("function Get-UninstallRows")]


@needs_ps
def test_local_toml_settings_edit_in_place(tmp_path):
    import subprocess
    toml = tmp_path / "local.toml"
    toml.write_text('[paths]\nfreecad_dir = ""       # FREECAD_DIR; keep this comment\nmodels_dir = "x"\n\n[python]\ncad_py = ""\n',
                    encoding="utf-8")
    script = tmp_path / "t.ps1"
    script.write_text("$Root = '%s'\n%s\n"
                      "Set-LocalSetting 'paths' 'freecad_dir' 'D:\\Apps\\FreeCAD 1.1.4'\n"
                      "Set-LocalSetting 'apps' 'other_cad' \"SolidWorks; Bob's CAD\"\n"
                      "Set-LocalSetting 'apps' 'fusion' ''\n"
                      "Get-LocalSetting 'paths' 'freecad_dir'\nGet-LocalSetting 'apps' 'other_cad'\n" % (tmp_path, _functions()),
                      encoding="utf-8")
    p = subprocess.run([PWSH, "-NoProfile", "-File", str(script)], capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stdout + p.stderr
    lines = p.stdout.splitlines()
    assert lines[-2] == "D:\\Apps\\FreeCAD 1.1.4"
    assert lines[-1] == "SolidWorks; Bob's CAD"
    text = toml.read_text(encoding="utf-8")
    assert "freecad_dir = 'D:\\Apps\\FreeCAD 1.1.4'       # FREECAD_DIR; keep this comment" in text
    assert 'models_dir = "x"' in text and "[python]" in text
    assert text.count("[apps]") == 1 and "fusion = ''" in text
    if sys.version_info >= (3, 11):
        import tomllib
        d = tomllib.loads(text)
        assert d["apps"]["other_cad"] == "SolidWorks; Bob's CAD"
        assert d["paths"]["freecad_dir"].endswith("FreeCAD 1.1.4")


def test_hook_names_the_recorded_cad_programs(tmp_path):
    sys.path.insert(0, str(ROOT / "hooks"))
    import cad_rules_pointer as hook
    (tmp_path / "local.toml").write_text(
        "[paths]\nfreecad_dir = 'C:\\FC'  # x\n[apps]\nfusion = 'C:\\F\\Fusion360.exe'\n"
        "other_cad_found = 'SOLIDWORKS 2027 SP0 (C:\\SW); Blender'\nother_cad = 'Onshape'\n", encoding="utf-8")
    note = hook.apps_note(str(tmp_path), {})
    for want in ("FreeCAD (C:\\FC)", "Autodesk Fusion", "SOLIDWORKS 2027 SP0 (C:\\SW)", "Blender", "named by the owner: Onshape"):
        assert want in note
    assert hook.apps_note(str(tmp_path / "none"), {}) == ""
    stamp_dir = tmp_path / "la" / "handbuilt-cad"
    stamp_dir.mkdir(parents=True)
    (stamp_dir / "setup-id.json").write_text(json.dumps({"clone": str(tmp_path)}), encoding="utf-8")
    assert "Blender" in hook.apps_note("", {"LOCALAPPDATA": str(tmp_path / "la")}), "Windows: found through the stamp"
    assert "CAD PROGRAMS ON THIS PC" in hook.message(["x"], False, "", note)


def test_cfd_part_is_opt_in_and_pinned():
    assert "$OptIn = @('cfd')" in PS1
    lock = (ROOT / "cad-tools.lock.yaml").read_text(encoding="utf-8")
    sh = (ROOT / "sim" / "scripts" / "elmer.sh").read_text(encoding="utf-8")
    ver = re.search(r"^VER=(\S+)", sh, re.M).group(1)
    sha = re.search(r"^SHA=(\S+)", sh, re.M).group(1)
    assert "elmer: { version: %s," % ver in lock and "sha256: %s" % sha in lock
    assert "sha256sum -c" in sh and "[ -x /opt/elmer/bin/ElmerSolver ]" in sh, "pinned and safe to re-run"
    of = (ROOT / "sim" / "scripts" / "of.sh").read_text(encoding="utf-8")
    assert "VERSION_CODENAME" in of and "already installed" in of


@needs_ps
def test_cfd_only_when_named(tmp_path):
    env = {"LOCALAPPDATA": str(tmp_path), "CI": "1"}
    p = run_ps(SETUP, ["-WhatIf", "-NoRelocate", "-MinFreeGB", "0"], env=env)
    assert "SKIP  cfd" in p.stdout, "not in the default"
    p = run_ps(SETUP, ["-WhatIf", "-NoRelocate", "-MinFreeGB", "0", "-Pieces", "all"], env=env)
    assert "SKIP  cfd" in p.stdout, "not in all"
    p = run_ps(SETUP, ["-WhatIf", "-NoRelocate", "-MinFreeGB", "0", "-Pieces", "all,cfd"], env=env)
    assert "WOULD cfd" in p.stdout
    p = run_ps(SETUP, ["-WhatIf", "-NoRelocate", "-MinFreeGB", "0", "-Pieces", "cfd"], env=env)
    assert "part cfd runs inside WSL" in p.stdout
    (tmp_path / "handbuilt-cad").mkdir()
    (tmp_path / "handbuilt-cad" / "setup-id.json").write_text(json.dumps({"setup_id": "x", "pieces": ["venv"]}), encoding="utf-8")
    p = run_ps(SETUP, ["-WhatIf", "-NoRelocate"], env=env)
    assert "switched on: freecad" in p.stdout and "cfd" not in p.stdout.split("switched on:")[1].splitlines()[0]
