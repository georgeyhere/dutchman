"""Workspace ownership, locking and guarded removal, tested without Xilinx tools."""

import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import time
from unittest import mock

from dutchman.shared.config import load_project
from dutchman.shared.errors import DutchmanError
from dutchman.vivado.paths import VivadoPaths
from dutchman.vivado.generate import Stage, Recipe, generate
from dutchman.vivado.run import run
from dutchman.shared.build_directory import (ABSENT, EMPTY, LOCK, MARKER, OWNED, ProjectLock,
                                              _inside, clean_workspace, inspect_workspace,
                                              owned_path, remove_owned, workspace_writer)
from helpers import FAKE_MARKERS, MINIMAL, REPO, TempConsumer

HOLDER = """\
import sys, time, os
sys.path.insert(0, {repo!r})
from dutchman.shared.config import load_project
from dutchman.shared.build_directory import workspace_writer
from dutchman.shared.errors import DutchmanError
config, build, ready, release = sys.argv[1:5]
try:
    with workspace_writer(build, load_project(config)) as ws:
        open(os.path.join(ws.root, "holder.txt"), "w").write("held\\n")
        open(ready, "w").write("ok\\n")
        deadline = time.time() + 20
        while not os.path.exists(release) and time.time() < deadline:
            time.sleep(0.02)
except DutchmanError as e:
    open(ready, "w").write("refused: %s\\n" % e)
    sys.exit(3)
"""


class GuardBase(TempConsumer):
    def setUp(self):
        super().setUp()
        self.fixture = Path(self.root).parent
        self.config = self.project()
        self.p = load_project(self.config)
        self.build = Path(self.root) / "build"
        self.ws_dir = self.build / "demo"

    def snapshot(self):
        """Every entry under the fixture, with file bytes and link targets."""
        found = {}
        for top, dirs, files in os.walk(self.fixture):
            for name in dirs + files:
                path = Path(top) / name
                key = path.relative_to(self.fixture).as_posix()
                if path.is_symlink():
                    found[key] = ("link", os.readlink(path))
                elif path.is_dir():
                    found[key] = ("dir",)
                else:
                    found[key] = ("file", path.read_bytes())
        return found

    def assert_refused_unchanged(self, fn, pattern):
        before = self.snapshot()
        with self.assertRaisesRegex(DutchmanError, pattern):
            fn()
        self.assertEqual(self.snapshot(), before)

    def write_marker(self, root, **fields):
        record = {"schema": 1, "tool": "dutchman", "project": "demo",
                  "config": os.path.realpath(self.config),
                  "root": os.path.realpath(str(root))}
        record.update(fields)
        Path(root).mkdir(parents=True, exist_ok=True)
        (Path(root) / MARKER).write_text(json.dumps(record))

    def owned(self):
        with workspace_writer(self.build, self.p) as ws:
            return ws


class InspectTests(GuardBase):
    def test_absent_is_read_only(self):
        before = self.snapshot()
        ws = inspect_workspace(self.build, self.p)
        self.assertEqual(ws.state, ABSENT)
        self.assertEqual(ws.root, os.path.join(os.path.realpath(self.build), "demo"))
        self.assertEqual(self.snapshot(), before)

    def test_empty_and_lock_only_folders_are_empty(self):
        self.ws_dir.mkdir(parents=True)
        self.assertEqual(inspect_workspace(self.build, self.p).state, EMPTY)
        (self.ws_dir / LOCK).write_text("123\n")
        self.assertEqual(inspect_workspace(self.build, self.p).state, EMPTY)

    def test_owned_after_writer(self):
        self.owned()
        self.assertEqual(inspect_workspace(self.build, self.p).state, OWNED)


class WriterTests(GuardBase):
    def test_writer_initializes_absent_root_with_canonical_owner(self):
        deep = Path(self.root) / "out" / "nested"
        with workspace_writer(deep, self.p) as ws:
            self.assertEqual(ws.state, OWNED)
            self.assertTrue(os.path.isfile(ws.lock))
        record = json.loads((deep / "demo" / MARKER).read_text())
        self.assertEqual(record, {"schema": 1, "tool": "dutchman", "project": "demo",
                                  "config": os.path.realpath(self.config),
                                  "root": os.path.realpath(str(deep / "demo"))})

    def test_writer_initializes_empty_root(self):
        self.ws_dir.mkdir(parents=True)
        self.owned()
        self.assertTrue((self.ws_dir / MARKER).is_file())

    def test_build_root_through_symlink_binds_canonical_location(self):
        real = self.fixture / "real-build"
        real.mkdir()
        alias = Path(self.root) / "alias"
        alias.symlink_to(real, target_is_directory=True)
        with workspace_writer(alias, self.p) as ws:
            self.assertEqual(ws.root, os.path.join(os.path.realpath(real), "demo"))
        # The same workspace is accepted by its real path too.
        with workspace_writer(real, self.p) as ws:
            self.assertEqual(ws.state, OWNED)

    def test_refuses_unmarked_nonempty_root(self):
        self.write("build/demo/notes/keep.txt", "foreign\n")
        self.assert_refused_unchanged(lambda: self.owned(), "no .dutchman-workspace")

    def test_never_adopts_phase1_output(self):
        # A Phase 1 workspace: scripts, logs and a lock, but no marker.
        self.write("build/demo/scripts/project.tcl", "# phase 1\n")
        self.write("build/demo/attempts/default/route.dcp", "dcp\n")
        self.write("build/demo/.lock", "4242\n")
        self.assert_refused_unchanged(lambda: self.owned(), "never adopts")
        self.assert_refused_unchanged(lambda: clean_workspace(self.build, self.p), "never adopts")

    def test_refuses_other_project_owner(self):
        self.write_marker(self.ws_dir, project="other")
        self.assert_refused_unchanged(lambda: self.owned(), "belongs to project 'other'")

    def test_refuses_other_config_owner(self):
        self.write_marker(self.ws_dir, config="/elsewhere/dutchman.toml")
        self.assert_refused_unchanged(lambda: self.owned(), "belongs to config")

    def test_refuses_moved_workspace(self):
        self.owned()
        moved = Path(self.root) / "moved"
        moved.mkdir()
        shutil.copytree(self.ws_dir, moved / "demo")
        self.assert_refused_unchanged(lambda: workspace_writer(moved, self.p).__enter__(),
                                      "belongs to root")

    def test_refuses_unknown_or_symlinked_marker(self):
        self.ws_dir.mkdir(parents=True)
        (self.ws_dir / MARKER).write_text("not json")
        self.assert_refused_unchanged(lambda: self.owned(), "unreadable")
        (self.ws_dir / MARKER).write_text(json.dumps({"schema": 99}))
        self.assert_refused_unchanged(lambda: self.owned(), "unknown format")
        (self.ws_dir / MARKER).unlink()
        elsewhere = self.fixture / "foreign-marker"
        self.write_marker(elsewhere)
        (self.ws_dir / MARKER).symlink_to(elsewhere / MARKER)
        self.assert_refused_unchanged(lambda: self.owned(), "not a regular file")

    def test_refuses_symlinked_workspace(self):
        outside = self.fixture / "outside"
        outside.mkdir()
        (outside / "sentinel").write_text("foreign sentinel\n")
        self.build.mkdir()
        self.ws_dir.symlink_to(outside, target_is_directory=True)
        self.assert_refused_unchanged(lambda: self.owned(), "is a symlink")

    def test_refuses_symlink_escape_inside_owned_tree(self):
        self.owned()
        outside = self.fixture / "outside"
        outside.mkdir()
        (outside / "project.tcl").write_text("foreign sentinel\n")
        (self.ws_dir / "scripts").symlink_to(outside, target_is_directory=True)
        self.assert_refused_unchanged(lambda: self.owned(), "outside the workspace")
        self.assert_refused_unchanged(lambda: clean_workspace(self.build, self.p),
                                      "outside the workspace")

    def test_internal_symlink_is_allowed(self):
        self.owned()
        (self.ws_dir / "logs").mkdir()
        (self.ws_dir / "latest").symlink_to(self.ws_dir / "logs")
        self.owned()

    def test_refuses_build_root_equal_to_source_parent(self):
        # build/demo would be prj/demo, the source project itself.
        source_parent = Path(self.config).parent.parent
        self.assert_refused_unchanged(lambda: workspace_writer(source_parent, self.p).__enter__(),
                                      "contains the project folder")

    def test_refuses_workspace_containing_an_input(self):
        shared = self.write("build/demo/shared/top.v", "// shared\n")
        config = MINIMAL.replace('rtl = ["rtl/top.v"]', f'rtl = ["{shared}"]')
        p = load_project(self.project(folder="prj/other", config=config))
        self.assert_refused_unchanged(lambda: workspace_writer(self.build, p).__enter__(),
                                      "contains the input")

    def test_refuses_workspace_containing_stage_hooks(self):
        # Protect hook files from cleanup at both ends of the Vivado flow
        hook = self.write("build/demo/shared/hook.tcl", "# User hook\n")
        for stage in ("project", "bitstream"):
            with self.subTest(stage=stage):
                config = MINIMAL + f'[{stage}.hooks]\npost = ["{hook}"]\n'
                project = load_project(self.project(config=config))
                self.assert_refused_unchanged(
                    lambda: clean_workspace(self.build, project),
                    "contains the input",
                )

    def test_refuses_workspace_inside_an_input_folder(self):
        repo = Path(self.root) / "iprepo"
        (repo / "demo").mkdir(parents=True)
        config = MINIMAL.replace("[sources]", f'[repositories]\nip = ["{repo}"]\n[sources]')
        p = load_project(self.project(folder="prj/other", config=config))
        self.assert_refused_unchanged(lambda: workspace_writer(repo, p).__enter__(),
                                      "overlaps the input folder")

    def test_workspace_inside_project_folder_is_allowed(self):
        inner = Path(self.config).parent / "build"
        with workspace_writer(inner, self.p) as ws:
            self.assertEqual(ws.state, OWNED)

    def test_create_false_never_initializes(self):
        before = self.snapshot()
        with workspace_writer(self.build, self.p, create=False) as ws:
            self.assertIsNone(ws)
        self.ws_dir.mkdir(parents=True)
        before = self.snapshot()
        with workspace_writer(self.build, self.p, create=False) as ws:
            self.assertIsNone(ws)
        self.assertEqual(self.snapshot(), before)


class RecheckTests(GuardBase):
    def intrude_after_lock(self, action):
        real_enter = ProjectLock.__enter__

        def enter(lock):
            result = real_enter(lock)
            action()
            return result
        return mock.patch.object(ProjectLock, "__enter__", enter)

    def test_recheck_refuses_content_added_before_lock(self):
        self.ws_dir.mkdir(parents=True)
        before = self.snapshot()
        foreign = self.ws_dir / "foreign.txt"
        with self.intrude_after_lock(lambda: foreign.write_text("arrived\n")):
            with self.assertRaisesRegex(DutchmanError, "no .dutchman-workspace"):
                self.owned()
        # The foreign file stays; the lock this writer created and no marker remain.
        self.assertEqual(foreign.read_text(), "arrived\n")
        after = self.snapshot()
        del after["consumer/build/demo/foreign.txt"]
        self.assertEqual(after, before)

    def test_recheck_from_absent_removes_created_folders(self):
        before = self.snapshot()
        with self.intrude_after_lock(lambda: self.write_marker(self.ws_dir, project="other")):
            with self.assertRaisesRegex(DutchmanError, "belongs to project"):
                self.owned()
        # The intruder's marker survives; only it and its folder remain.
        after = self.snapshot()
        self.assertIn("consumer/build/demo/" + MARKER, after)
        self.assertNotIn("consumer/build/demo/" + LOCK, after)
        self.assertEqual(set(after) - set(before),
                         {"consumer/build", "consumer/build/demo", "consumer/build/demo/" + MARKER})

    def test_recheck_keeps_preexisting_lock_file(self):
        self.ws_dir.mkdir(parents=True)
        (self.ws_dir / LOCK).write_text("old\n")
        with self.intrude_after_lock(lambda: (self.ws_dir / "late").write_text("x")):
            with self.assertRaises(DutchmanError):
                self.owned()
        self.assertTrue((self.ws_dir / LOCK).is_file())
        self.assertFalse((self.ws_dir / MARKER).exists())

    def test_recheck_catches_symlink_escape_added_before_lock(self):
        self.owned()
        outside = self.fixture / "outside"
        outside.mkdir()
        with self.intrude_after_lock(lambda: (self.ws_dir / "esc").symlink_to(outside)):
            with self.assertRaisesRegex(DutchmanError, "outside the workspace"):
                with workspace_writer(self.build, self.p):
                    self.fail("writer body ran after a failed recheck")
        self.assertTrue(outside.is_dir())


class ConcurrencyTests(GuardBase):
    def start_holder(self, config, build, tag):
        ready = self.fixture / f"{tag}.ready"
        release = self.fixture / f"{tag}.release"
        proc = subprocess.Popen([sys.executable, "-c", HOLDER.format(repo=REPO),
                                 str(config), str(build), str(ready), str(release)])
        self.addCleanup(lambda: (proc.poll() is None and proc.kill(), proc.wait(10)))
        deadline = time.time() + 10
        while not ready.exists() and time.time() < deadline:
            time.sleep(0.02)
        self.assertTrue(ready.exists(), "holder did not start")
        return proc, ready, release

    def test_same_project_contention_refuses_second_writer(self):
        proc, ready, release = self.start_holder(self.config, self.build, "a")
        self.assertEqual(ready.read_text(), "ok\n")
        lock_bytes = (self.ws_dir / LOCK).read_bytes()
        self.assertEqual(lock_bytes, f"{proc.pid}\n".encode())
        self.assert_refused_unchanged(lambda: self.owned(), "Another build of 'demo'")
        self.assert_refused_unchanged(lambda: clean_workspace(self.build, self.p),
                                      "Another build of 'demo'")
        # The live lock keeps its holder's pid.
        self.assertEqual((self.ws_dir / LOCK).read_bytes(), lock_bytes)
        release.touch()
        self.assertEqual(proc.wait(10), 0)
        self.owned()

    def test_live_lock_on_empty_root_blocks_marking(self):
        self.ws_dir.mkdir(parents=True)
        with ProjectLock(str(self.ws_dir / LOCK), "demo"):
            self.assert_refused_unchanged(lambda: self.owned(), "Another build")
        self.assertFalse((self.ws_dir / MARKER).exists())

    def test_two_projects_write_concurrently(self):
        other = self.project(folder="prj/other", config=MINIMAL.replace('"demo"', '"other"'))
        a, ready_a, release_a = self.start_holder(self.config, self.build, "a")
        b, ready_b, release_b = self.start_holder(other, self.build, "b")
        self.assertEqual(ready_a.read_text(), "ok\n")
        self.assertEqual(ready_b.read_text(), "ok\n")
        self.assertTrue((self.build / "demo" / "holder.txt").is_file())
        self.assertTrue((self.build / "other" / "holder.txt").is_file())
        release_a.touch()
        release_b.touch()
        self.assertEqual((a.wait(10), b.wait(10)), (0, 0))

    def test_two_build_roots_of_one_project_are_independent(self):
        a, ready_a, _ = self.start_holder(self.config, self.build, "a")
        explore = Path(self.root) / "explore"
        with workspace_writer(explore, self.p) as ws:
            self.assertEqual(ws.state, OWNED)
        self.assertEqual(ready_a.read_text(), "ok\n")


class RemovalTests(GuardBase):
    def populate(self):
        ws = self.owned()
        self.write("build/demo/scripts/project.tcl", "# tcl\n")
        self.write("build/demo/logs/project.log", "log\n")
        self.write("build/demo/top.txt", "x\n")
        return ws

    def test_dry_clean_lists_and_changes_nothing(self):
        self.populate()
        before = self.snapshot()
        doomed = clean_workspace(self.build, self.p, dry_run=True)
        self.assertEqual(doomed, sorted(str(self.ws_dir / n) for n in ("logs", "scripts", "top.txt")))
        self.assertEqual(self.snapshot(), before)

    def test_clean_keeps_marker_and_lock(self):
        self.populate()
        clean_workspace(self.build, self.p)
        self.assertEqual(sorted(os.listdir(self.ws_dir)), sorted([LOCK, MARKER]))
        self.assertEqual(inspect_workspace(self.build, self.p).state, OWNED)

    def test_clean_absent_or_empty_creates_nothing(self):
        before = self.snapshot()
        self.assertEqual(clean_workspace(self.build, self.p), [])
        self.assertEqual(self.snapshot(), before)
        self.ws_dir.mkdir(parents=True)
        before = self.snapshot()
        self.assertEqual(clean_workspace(self.build, self.p), [])
        self.assertEqual(self.snapshot(), before)

    def test_clean_wrong_owner_preserves_foreign_marker(self):
        self.write_marker(self.ws_dir, project="other")
        self.write("build/demo/theirs.txt", "keep\n")
        self.assert_refused_unchanged(lambda: clean_workspace(self.build, self.p), "belongs to")

    def test_remove_owned_refuses_reserved_and_outside_paths(self):
        ws = self.populate()
        outside = self.fixture / "outside.txt"
        outside.write_text("foreign sentinel\n")
        for path, why in ((ws.marker, "own"), (ws.lock, "own"), (str(outside), "outside"),
                          (ws.root, "outside"), (os.path.join(ws.root, "..", "x"), "outside")):
            with self.subTest(path=path):
                self.assert_refused_unchanged(lambda: remove_owned(ws, path), why)

    def test_remove_owned_never_follows_symlinks(self):
        ws = self.populate()
        (self.ws_dir / "logs" / "inner").mkdir()
        (self.ws_dir / "logs" / "inner" / "keep").write_text("k\n")
        (self.ws_dir / "alias").symlink_to(self.ws_dir / "logs" / "inner")
        with self.assertRaisesRegex(DutchmanError, "is a symlink"):
            owned_path(ws, str(self.ws_dir / "alias" / "keep"))
        remove_owned(ws, str(self.ws_dir / "alias"))
        self.assertFalse(os.path.lexists(self.ws_dir / "alias"))
        self.assertTrue((self.ws_dir / "logs" / "inner" / "keep").is_file())

    def test_run_session_checks_every_output_before_removing_any(self):
        ws = self.populate()
        layout = VivadoPaths(str(self.build), self.p)
        inside = self.ws_dir / "synth" / "synth.dcp"
        self.write("build/demo/synth/synth.dcp", "dcp\n")
        outside = self.fixture / "outside.dcp"
        outside.write_text("foreign sentinel\n")
        stage = Stage("synth", (), (str(inside), str(outside)))
        recipe = Recipe(layout.script, "", (stage,), None)
        self.assert_refused_unchanged(
            lambda: run(layout, ws, recipe, {}, io.StringIO()),
            "outside workspace",
        )


# A fake vivado that copies its driver's markers to its -log and writes FAKE_TOUCH.
FAKE = """#!/bin/sh
log=""; script=""
while [ $# -gt 0 ]; do case "$1" in -log) log="$2"; shift;; -source) script="$2"; shift;; esac; shift; done
""" + FAKE_MARKERS + """
for f in $FAKE_TOUCH; do mkdir -p "$(dirname "$f")"; echo new > "$f"; done
exit 0
"""


class ReviewRegressionTests(GuardBase):
    """Fixes from the 2C review."""

    def test_layout_writer_and_run_stage_agree_through_symlinked_build_root(self):
        real = self.fixture / "real-build"
        real.mkdir()
        alias = Path(self.root) / "alias"
        alias.symlink_to(real, target_is_directory=True)
        exe = self.fixture / "bin" / "vivado"
        exe.parent.mkdir()
        exe.write_text(FAKE)
        exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
        layout = VivadoPaths(str(alias), self.p)
        with workspace_writer(alias, self.p) as ws:
            self.assertEqual(layout.root, ws.root)
            out = layout.checkpoint("opt")
            reports = " ".join(layout.report("opt", k) for k in ("timing", "utilization"))
            self.write("alias/demo/opt/opt.dcp", "old\n")
            recipe = generate(layout, ("opt",), self.write("external.dcp", "external"))
            Path(recipe.path).parent.mkdir(parents=True)
            Path(recipe.path).write_text(recipe.text)
            result = run(layout,ws,recipe,{},io.StringIO(),
                         dict(os.environ,PATH=str(exe.parent)+":"+os.defpath,FAKE_TOUCH=f"{out} {reports}"))
        self.assertTrue(result.ok, result)
        self.assertEqual((real / "demo" / "opt" / "opt.dcp").read_bytes(), b"new\n")

    def test_clean_with_internal_symlink_in_subfolder(self):
        self.owned()
        self.write("build/demo/logs/project.log", "log\n")
        self.write("build/demo/scripts/project.tcl", "# tcl\n")
        (self.ws_dir / "scripts" / "latest").symlink_to("../logs")
        clean_workspace(self.build, self.p)
        self.assertEqual(sorted(os.listdir(self.ws_dir)), sorted([LOCK, MARKER]))

    def test_remove_owned_subfolder_with_internal_symlink(self):
        ws = self.owned()
        self.write("build/demo/logs/project.log", "log\n")
        (self.ws_dir / "scripts").mkdir()
        (self.ws_dir / "scripts" / "latest").symlink_to("../logs")
        remove_owned(ws, str(self.ws_dir / "scripts"))
        self.assertFalse((self.ws_dir / "scripts").exists())
        self.assertTrue((self.ws_dir / "logs" / "project.log").is_file())

    def test_non_regular_lock_refused_in_empty_and_owned_states(self):
        for owned in (False, True):
            with self.subTest(owned=owned):
                shutil.rmtree(self.ws_dir, ignore_errors=True)
                if owned:
                    self.owned()
                    (self.ws_dir / LOCK).unlink()
                else:
                    self.ws_dir.mkdir(parents=True)
                (self.ws_dir / LOCK).mkdir()
                self.assert_refused_unchanged(lambda: self.owned(), "not a regular file")
                self.assert_refused_unchanged(lambda: inspect_workspace(self.build, self.p),
                                              "not a regular file")

    def test_symlinked_lock_refused(self):
        self.owned()
        target = self.fixture / "foreign-lock"
        target.write_text("foreign sentinel\n")
        (self.ws_dir / LOCK).unlink()
        (self.ws_dir / LOCK).symlink_to(target)
        self.assert_refused_unchanged(lambda: self.owned(), "not a regular file")

    def test_build_root_or_ancestor_that_is_a_file(self):
        Path(self.root, "plain").write_text("not a folder\n")
        for build in (Path(self.root) / "plain", Path(self.root) / "plain" / "deeper"):
            with self.subTest(build=build):
                self.assert_refused_unchanged(
                    lambda: workspace_writer(build, self.p).__enter__(), "is not a folder")

    def test_inside_handles_filesystem_root(self):
        self.assertTrue(_inside(os.sep, os.sep + "tmp"))
        self.assertTrue(_inside(os.sep, os.sep))
        self.assertTrue(_inside("/a/", "/a/b"))
        self.assertTrue(_inside("/a", "/a"))
        self.assertFalse(_inside("/a", "/ab"))
        self.assertFalse(_inside("/a/b", "/a"))

    def test_create_false_refuses_folder_deleted_before_lock(self):
        self.owned()
        real_enter = ProjectLock.__enter__

        def enter(lock):
            shutil.rmtree(self.ws_dir)
            return real_enter(lock)
        with mock.patch.object(ProjectLock, "__enter__", enter):
            with self.assertRaisesRegex(DutchmanError, "is missing"):
                with workspace_writer(self.build, self.p, create=False):
                    self.fail("body ran")
        self.assertFalse(self.ws_dir.exists())
        self.assertTrue(self.build.is_dir())

    def test_lock_retries_when_its_file_is_replaced_before_flock(self):
        self.ws_dir.mkdir(parents=True)
        path = str(self.ws_dir / LOCK)
        calls = []
        real_open = ProjectLock._open

        def swapping_open(lock):
            result = real_open(lock)
            calls.append(result[0])
            if len(calls) == 1:
                # Another writer unlinks and recreates the file before our flock.
                os.unlink(path)
                Path(path).write_text("")
            return result
        with mock.patch.object(ProjectLock, "_open", swapping_open):
            with ProjectLock(path, "demo") as lock:
                self.assertEqual(len(calls), 2)
                self.assertEqual(os.fstat(lock.fd).st_ino, os.lstat(path).st_ino)
                self.assertEqual(Path(path).read_text(), f"{os.getpid()}\n")

    def test_lock_closes_fd_when_pid_write_fails(self):
        self.ws_dir.mkdir(parents=True)
        def fds():
            return set(os.listdir("/proc/self/fd"))
        before = fds()
        with mock.patch("os.ftruncate", side_effect=OSError(28, "No space left")):
            with self.assertRaises(OSError):
                ProjectLock(str(self.ws_dir / LOCK), "demo").__enter__()
        self.assertEqual(fds(), before)
        with ProjectLock(str(self.ws_dir / LOCK), "demo"):
            pass


if __name__ == "__main__":
    import unittest
    unittest.main()
