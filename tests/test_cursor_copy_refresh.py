"""Cursor copy refresh (DECISIONS 2026-12-18): the handbuilt-cad Cursor copy refreshes itself from main."""
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "hooks" / "cursor_copy_refresh.py"
spec = importlib.util.spec_from_file_location("cursor_copy_refresh", HOOK)
cr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cr)

NEW = "a" * 40
OLD = "b" * 40


def write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.folder = self.tmp / "handbuilt-cad"
        self.folder.mkdir()
        self.dest = self.tmp / "home" / ".cursor" / "plugins" / "local" / "handbuilt-cad"
        for name in cr.INCLUDE:
            write(self.dest / name / "old.txt", "old")
        write(self.dest / "skills" / "gone" / "SKILL.md", "old skill")
        write(self.dest / ".source-commit", OLD + "\n")

    def fake_download(self, url, into):
        self.assertEqual(url, cr.REPO)
        for name in cr.INCLUDE:
            write(into / name / "new.txt", "new")
        write(into / "skills" / "new" / "SKILL.md", "new skill")
        write(into / "tools" / "big.py", "not for Cursor")
        write(into / ".git" / "HEAD", "ref")
        return NEW

    def clone_with_files(self, url, into):
        self.fake_download(url, into)
        for name in cr.FILES:
            write(into / name, "new " + name)
        return NEW


class Pass(Base):
    def test_is_cursor_copy(self):
        self.assertTrue(cr.is_cursor_copy(self.dest))
        self.assertFalse(cr.is_cursor_copy(self.tmp / "handbuilt-cad-clone"))
        self.assertFalse(cr.is_cursor_copy(ROOT))

    def test_refresh_replaces_only_the_copied_folders_and_stamps(self):
        state = cr.background_pass(self.folder, self.dest, head_of=lambda u: NEW, download_to=self.fake_download)
        self.assertEqual(state["status"], "refreshed")
        for name in cr.INCLUDE:
            self.assertTrue((self.dest / name / "new.txt").is_file())
            self.assertFalse((self.dest / name / "old.txt").exists())
        self.assertTrue((self.dest / "skills" / "new" / "SKILL.md").is_file())
        self.assertFalse((self.dest / "skills" / "gone").exists(), "leftover skills are dropped")
        self.assertFalse((self.dest / "tools").exists(), "only the install-plugins folders are copied")
        self.assertFalse((self.dest / ".git").exists())
        self.assertEqual(cr.copy_commit(self.dest), NEW)
        self.assertFalse((self.folder / cr.TMP_NAME).exists(), "download deleted")
        self.assertIn("Reload Window", cr.pending_note(self.folder))
        self.assertEqual(cr.pending_note(self.folder), "", "note passed on once")

    def test_current_copy_is_left_alone(self):
        write(self.dest / ".source-commit", NEW + "\n")
        for name in cr.FILES:
            write(self.dest / name, "have")
        state = cr.background_pass(self.folder, self.dest, head_of=lambda u: NEW,
                                   download_to=lambda u, i: self.fail("must not download"))
        self.assertEqual(state["status"], "current")
        self.assertEqual(cr.pending_note(self.folder), "")

    def test_refresh_copies_the_files_the_cursor_hooks_read(self):
        write(self.dest / "drawing" / "TEMPLATE-LOG.md", "old log")
        state = cr.background_pass(self.folder, self.dest, head_of=lambda u: NEW, download_to=self.clone_with_files)
        self.assertEqual(state["status"], "refreshed")
        for name in cr.FILES:
            self.assertEqual((self.dest / name).read_text(encoding="utf-8"), "new " + name)
        self.assertEqual(cr.missing_files(self.dest), [])
        self.assertEqual(sorted(x.name for x in (self.dest / "drawing").iterdir()),
                         ["DRAWING-DETAILS.md", "DRAWING-RULES.md", "TEMPLATE-LOG.md", "template-copies.json"],
                         "only the named drawing files, never the drawing engine")

    def test_current_copy_without_the_files_is_refreshed_once(self):
        # A copy made by the older script: its commit is current, but it has none of the single files.
        write(self.dest / ".source-commit", NEW + "\n")
        state = cr.background_pass(self.folder, self.dest, head_of=lambda u: NEW, download_to=self.clone_with_files)
        self.assertEqual(state["status"], "refreshed")
        self.assertEqual(cr.missing_files(self.dest), [])
        again = cr.background_pass(self.folder, self.dest, head_of=lambda u: NEW,
                                   download_to=lambda u, i: self.fail("must not download"))
        self.assertEqual(again["status"], "current")

    def test_a_file_main_does_not_have_is_tried_once_not_every_pass(self):
        write(self.dest / ".source-commit", NEW + "\n")
        write(self.dest / "SETUP-ID", "stale")
        state = cr.background_pass(self.folder, self.dest, head_of=lambda u: NEW, download_to=self.fake_download)
        self.assertEqual(state["status"], "refreshed")
        self.assertFalse((self.dest / "SETUP-ID").exists(), "a file main dropped leaves the copy")
        self.assertTrue(cr.missing_files(self.dest))
        again = cr.background_pass(self.folder, self.dest, head_of=lambda u: NEW,
                                   download_to=lambda u, i: self.fail("must not download"))
        self.assertEqual(again["status"], "current")

    def test_a_copy_fresh_from_install_plugins_gets_the_files_on_its_first_pass(self):
        """install-plugins writes no commit stamp, so its copy counts as stale and the first pass adds the files."""
        for script in ("install-plugins.ps1", "install-plugins.sh"):
            self.assertNotIn(cr.STAMP, (ROOT / script).read_text(encoding="utf-8-sig"))
        (self.dest / cr.STAMP).unlink()
        state = cr.background_pass(self.folder, self.dest, head_of=lambda u: NEW, download_to=self.clone_with_files)
        self.assertEqual(state["status"], "refreshed")
        self.assertEqual(cr.missing_files(self.dest), [])

    def test_offline_changes_nothing(self):
        state = cr.background_pass(self.folder, self.dest, head_of=lambda u: "",
                                   download_to=lambda u, i: self.fail("must not download"))
        self.assertEqual(state["status"], "skipped")
        self.assertTrue((self.dest / "skills" / "old.txt").exists())

    def test_download_unpacks_a_zip_and_makes_no_repo(self):
        packed = self.tmp / "archive" / "HEAD.zip"
        packed.parent.mkdir()
        with zipfile.ZipFile(packed, "w") as z:
            z.writestr("repo-abc/skills/new/SKILL.md", "new skill")
            z.writestr("repo-abc/README.md", "x")
            z.comment = NEW.encode()
        into = self.tmp / "into"
        write(into / "old.txt", "left over")
        self.assertEqual(cr.download(self.tmp.as_uri(), into), NEW)
        self.assertEqual(sorted(p.name for p in into.iterdir()), ["README.md", "skills"])
        self.assertTrue((into / "skills" / "new" / "SKILL.md").is_file())

    def test_failed_download_keeps_copy_and_reports(self):
        def boom(url, into):
            raise RuntimeError("download failed: nope")
        state = cr.background_pass(self.folder, self.dest, head_of=lambda u: NEW, download_to=boom)
        self.assertEqual(state["status"], "failed")
        self.assertTrue((self.dest / "skills" / "old.txt").exists(), "a failed download never touches the copy")
        self.assertIn("failed", cr.pending_note(self.folder))

    def test_dry_run_changes_nothing(self):
        cr.background_pass(self.folder, self.dest, dry_run=True, head_of=lambda u: NEW,
                           download_to=lambda u, i: self.fail("must not download"))
        self.assertTrue((self.dest / "skills" / "old.txt").exists())
        self.assertFalse((self.folder / cr.STATE_NAME).exists())

    def test_note_and_background_pass_in_the_same_start(self):
        cr.background_pass(self.folder, self.dest, head_of=lambda u: NEW, download_to=self.fake_download)
        old = time.time() - 7200
        os.utime(self.folder / cr.STATE_NAME, (old, old))
        spawned = []
        saved = (cr.state_folder, cr.is_cursor_copy, cr.spawn_background)
        cr.state_folder, cr.is_cursor_copy = (lambda: self.folder), (lambda root: True)
        cr.spawn_background = lambda folder, dest: spawned.append(dest)
        out = io.StringIO()
        old_out, old_in = sys.stdout, sys.stdin
        sys.stdout, sys.stdin = out, io.StringIO("{}")
        try:
            cr.hook()
        finally:
            sys.stdout, sys.stdin = old_out, old_in
            cr.state_folder, cr.is_cursor_copy, cr.spawn_background = saved
        self.assertIn("Reload Window", out.getvalue())
        self.assertEqual(len(spawned), 1, "showing the note must not reset the 30-minute timer")


class FromClaudeCode(Base):
    """D-2026-12-23: outside Cursor the hook refreshes this PC's Cursor copy, silently, and never makes one."""

    def run_it(self, age_s=7200):
        spawned = []
        home = self.tmp / "home"
        folder_fn = "state_folder"
        (self.folder / cr.STATE_NAME).write_text("{}", encoding="utf-8")
        then = time.time() - age_s
        os.utime(self.folder / cr.STATE_NAME, (then, then))
        out = io.StringIO()
        with mock.patch.object(cr, folder_fn, lambda: self.folder), \
                mock.patch.object(cr.Path, "home", classmethod(lambda cls: home)), \
                mock.patch.object(cr, "spawn_background", lambda folder, dest: spawned.append(dest)), \
                mock.patch.object(cr.shutil, "which", lambda name: name), \
                mock.patch.object(sys, "stdin", io.StringIO("{}")), mock.patch.object(sys, "stdout", out):
            cr.hook()
        self.assertEqual(out.getvalue(), "")
        return spawned

    def test_refreshes_the_copy_when_due(self):
        write(self.dest / ".cursor-plugin" / "plugin.json", "{}")
        self.assertEqual(self.run_it(), [self.dest])
        self.assertEqual(self.run_it(age_s=60), [], "at most every 30 minutes")

    def test_no_copy_on_this_pc_means_nothing_is_made(self):
        self.assertEqual(self.run_it(), [])


class Hook(unittest.TestCase):
    def run_hook(self, env_extra):
        env = {k: v for k, v in os.environ.items() if k not in ("LOCALAPPDATA", "HBCAD_CURSOR_REFRESH")}
        env.update(env_extra)
        r = subprocess.run([sys.executable, str(HOOK)], input="{}", capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_silent_from_a_git_clone(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "handbuilt-cad").mkdir()
            self.assertEqual(self.run_hook({"LOCALAPPDATA": d, "HOME": d, "USERPROFILE": d}), "")
            self.assertFalse((Path(d) / "handbuilt-cad" / cr.STATE_NAME).exists())

    def test_wired_in_cursor_and_claude_session_start(self):
        manifest = json.loads((ROOT / ".cursor-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest.get("hooks"), "./hooks/cursor-hooks.json")
        cursor = json.loads((ROOT / "hooks" / "cursor-hooks.json").read_text(encoding="utf-8"))["hooks"]
        cmds = [h["command"] for h in cursor["sessionStart"] if "cursor_copy_refresh.py" in h["command"]]
        self.assertEqual(len(cmds), 1)
        self.assertIn("${CURSOR_PLUGIN_ROOT}", cmds[0])
        # Claude Code runs it too: a chat on a Cursor worker loads the copy but runs no plugin hooks.
        claude = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        cmds = [h["command"] for g in claude["SessionStart"] for h in g["hooks"] if "cursor_copy_refresh.py" in h["command"]]
        self.assertEqual(len(cmds), 1)
        self.assertIn("run-py.sh", cmds[0])

    def test_include_list_matches_install_scripts(self):
        ps1 = (ROOT / "install-plugins.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("@(%s)" % ", ".join("'%s'" % n for n in cr.INCLUDE), ps1)
        sh = (ROOT / "install-plugins.sh").read_text(encoding="utf-8")
        self.assertIn(" ".join('"$src/%s"' % n for n in cr.INCLUDE), sh)
        for name in cr.FILES:
            self.assertTrue((ROOT / name).is_file(), name)

    def test_every_hook_cursor_runs_finds_its_files_in_the_copy(self):
        """Each file a Cursor hook reads from the plugin folder is inside what the copy carries."""
        carried = tuple(n + "/" for n in cr.INCLUDE) + cr.FILES
        for needed in ("CAD-RULES.md", "drawing/DRAWING-RULES.md", "drawing/DRAWING-DETAILS.md", "docs/CAD-RULES-DETAILS.md", "SETUP-ID", "SETUP-ID-HISTORY", "drawing/TEMPLATE-LOG.md",
                       "scripts/cad-jobs.ps1", "scripts/cad-jobs.sh",
                       "drawing/template-copies.json", "hooks/cad_rules_pointer.py", "hooks/setup_check.py",
                       "tools/app-lock/app-lock.ps1"):
            self.assertTrue(any(needed == c or needed.startswith(c) for c in carried), needed)
        cursor = json.loads((ROOT / "hooks" / "cursor-hooks.json").read_text(encoding="utf-8"))["hooks"]
        cmds = " ".join(h["command"] for h in cursor["sessionStart"])
        for script in ("cad_rules_pointer.py", "setup_check.py", "plugin_update_announce.py", "drawing_copy_check.py"):
            self.assertIn("${CURSOR_PLUGIN_ROOT}/hooks/" + script, cmds)

    def test_the_lock_script_the_session_note_names_is_in_a_refreshed_copy(self):
        """The note prints <plugin folder>/tools/app-lock/app-lock.ps1; a Cursor copy made by the refresh must hold that file."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("pointer_hook", ROOT / "hooks" / "cad_rules_pointer.py")
        hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hook)
        named = hook.PLUGIN / "tools" / "app-lock" / "app-lock.ps1"
        self.assertIn(str(named), hook.lock_note("CAD-RULES.md"))
        rel = named.relative_to(hook.PLUGIN).as_posix()
        self.assertIn(rel, cr.FILES)
        tmp = Path(tempfile.mkdtemp())
        folder = tmp / "handbuilt-cad"
        folder.mkdir()
        dest = tmp / "home" / ".cursor" / "plugins" / "local" / "handbuilt-cad"
        write(dest / ".cursor-plugin" / "plugin.json", "{}")
        write(dest / ".source-commit", OLD + "\n")

        def real_clone(url, into):
            for name in cr.INCLUDE:
                shutil.copytree(ROOT / name, into / name, ignore=shutil.ignore_patterns("__pycache__"))
            for name in cr.FILES:
                (into / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / name, into / name)
            return NEW
        state = cr.background_pass(folder, dest, head_of=lambda u: NEW, download_to=real_clone)
        self.assertEqual(state["status"], "refreshed")
        self.assertEqual((dest / rel).read_bytes(), (ROOT / rel).read_bytes())
        # A copy stamped current but made before the script was carried is refreshed once more.
        (dest / rel).unlink()
        self.assertIn(rel, cr.missing_files(dest))
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
