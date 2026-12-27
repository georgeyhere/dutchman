"""Workspace safety regressions exercised through Dutchman's public commands."""

import os
from pathlib import Path
import shutil
import subprocess
import sys

from dutchman_core.shared.build_directory import ProjectLock
from helpers import vendor_root
from helpers import REPO, TempConsumer


class WorkspaceSafetyTests(TempConsumer):
    def setUp(self):
        super().setUp()
        self.consumer = Path(self.root)
        self.fixture = self.consumer.parent
        self.manifest = self.project()
        self.build = self.consumer / "build"
        self.workspace = self.build / "demo"

        self.calls = self.fixture / "vendor-calls"
        self.calls.touch()
        spy = self.fixture / "bin" / "vivado"
        spy.parent.mkdir()
        spy.write_text('#!/bin/sh\nprintf "%s\\n" "$0 $*" >> "$VENDOR_CALLS"\nexit 99\n')
        spy.chmod(0o755)
        spy.with_name("vitis").symlink_to(spy)
        self.env = {
            **os.environ,
            "XILINX_VIVADO": vendor_root(spy),
            "XILINX_VITIS": str(self.fixture),
            "VENDOR_CALLS": str(self.calls),
            "PATH": os.pathsep.join((str(spy.parent), os.defpath)),
        }

    def cli(self, command, build):
        return subprocess.run(
            [sys.executable, str(Path(REPO) / "dutchman.py"), command,
             "--root", self.root, "--search", self.manifest, "--project", "demo",
             "--build-dir", str(build)],
            cwd=self.root, env=self.env, capture_output=True, text=True, timeout=10,
        )

    def snapshot(self):
        entries = {}
        files = {}

        def visit(directory):
            for path in directory.iterdir():
                name = path.relative_to(self.fixture).as_posix()
                if path.is_symlink():
                    entries[name] = ("symlink", os.readlink(path))
                elif path.is_dir():
                    entries[name] = ("directory",)
                    visit(path)
                else:
                    entries[name] = ("file",)
                    files[name] = path.read_bytes()

        visit(self.fixture)
        return entries, files

    def assert_preserved(self, before, result, *, refused):
        with self.subTest(check="exit status"):
            output = result.stdout + result.stderr
            if refused:
                self.assertNotEqual(result.returncode, 0, output)
            else:
                self.assertEqual(result.returncode, 0, output)

        before_entries, before_files = before
        after_entries, after_files = self.snapshot()
        with self.subTest(check="directory entries"):
            self.assertEqual(after_entries, before_entries)
        with self.subTest(check="file bytes"):
            changed = [name for name, data in before_files.items()
                       if after_files.get(name) != data]
            self.assertEqual(changed, [], "Removed or changed files")
        with self.subTest(check="vendor launches"):
            self.assertEqual(self.calls.read_bytes(), b"")

    def generate_workspace(self):
        result = self.cli("generate", self.build)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.workspace / "scripts" / "project.tcl").is_file())
        self.assertEqual(self.calls.read_bytes(), b"")

    def test_clean_refuses_build_root_equal_to_source_parent(self):
        # build/demo aliases the source project when the build root is prj.
        # Search for the manifest explicitly, since discovery skips build roots.
        source_parent = Path(self.manifest).parent.parent
        before = self.snapshot()
        self.assert_preserved(before, self.cli("clean", source_parent), refused=True)

    def test_clean_refuses_nonempty_foreign_output(self):
        self.write("build/demo/notes/keep.txt", "foreign output\n")
        before = self.snapshot()
        self.assert_preserved(before, self.cli("clean", self.build), refused=True)

    def test_generate_refuses_symlink_escape(self):
        self.generate_workspace()
        outside = self.fixture / "outside-build"
        outside.mkdir()
        (outside / "project.tcl").write_bytes(b"external sentinel\n")
        scripts = self.workspace / "scripts"
        shutil.rmtree(scripts)
        scripts.symlink_to(outside, target_is_directory=True)
        before = self.snapshot()
        self.assert_preserved(before, self.cli("generate", self.build), refused=True)

    def test_generate_refuses_while_project_lock_is_held(self):
        self.generate_workspace()
        # Force a write if generation bypasses the held lock.
        (self.workspace / "scripts" / "project.tcl").write_bytes(b"held sentinel\n")
        with ProjectLock(str(self.workspace / ".lock"), "demo"):
            before = self.snapshot()
            self.assert_preserved(before, self.cli("generate", self.build), refused=True)

    def test_clean_refuses_glob_matched_consumer_input_inside_workspace(self):
        # Bracket characters in the project directory must not break glob expansion
        # during clean's overlap check.
        shared_rtl = self.write("shared/demo/counter.sv", "module counter; endmodule\n")
        cfg = (
            'name = "demo"\n'
            '[tools]\nvivado = "2026.2"\n'
            '[device]\npart = "xc7z020clg400-1"\n'
            '[sources]\ntop = "counter"\nrtl = ["../../shared/**/*.sv"]\n'
            'constraints = ["c/a.xdc"]\n'
        )
        manifest = self.project("prj/glob[x]demo", config=cfg, files=("c/a.xdc",))
        before = self.snapshot()
        result = subprocess.run(
            [sys.executable, str(Path(REPO) / "dutchman.py"), "clean",
             "--root", self.root, "--search", manifest, "--project", "demo",
             "--build-dir", str(self.consumer / "shared")],
            cwd=self.root, env=self.env, capture_output=True, text=True, timeout=10,
        )
        self.assert_preserved(before, result, refused=True)
        self.assertIn(os.path.realpath(shared_rtl), result.stderr)

    def test_make_dry_clean_preserves_owned_workspace(self):
        self.generate_workspace()
        self.write("Makefile", f"include {REPO}/dutchman.mk\n")
        before = self.snapshot()
        result = subprocess.run(
            ["make", "--no-print-directory", "clean", "DRYRUN=1", "PROJECT=demo",
             f"DUTCHMAN_PYTHON={sys.executable}", f"DUTCHMAN_BUILD_DIR={self.build}",
             f"DUTCHMAN_PROJECTS={self.manifest}"],
            cwd=self.root, env=self.env, capture_output=True, text=True, timeout=10,
        )
        self.assert_preserved(before, result, refused=False)
        with self.subTest(check="removal preview"):
            self.assertIn(str(self.workspace), result.stdout)
