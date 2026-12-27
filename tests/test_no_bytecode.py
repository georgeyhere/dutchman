"""A preview writes no files at all, including Python bytecode.

A cold copy of Dutchman (no __pycache__ anywhere) previews a build through
Make and through the entry point directly, with PYTHONDONTWRITEBYTECODE
unset. The Dutchman copy and the consumer must be unchanged afterwards and
no .pyc may exist anywhere under the fixture.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import vendor_root
from helpers import MINIMAL, REPO


class ColdPreviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="dutchman-cold-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.dutchman = os.path.join(self.tmp, "cold dutchman")
        os.makedirs(self.dutchman)
        shutil.copytree(os.path.join(REPO, "dutchman"),
                        os.path.join(self.dutchman, "dutchman"),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        for name in ("dutchman.py", "dutchman.mk"):
            shutil.copy2(os.path.join(REPO, name), self.dutchman)
        self.consumer = os.path.join(self.tmp, "consumer")
        prj = os.path.join(self.consumer, "prj", "demo")
        for rel in ("rtl/top.v", "c/a.xdc"):
            os.makedirs(os.path.dirname(os.path.join(prj, rel)), exist_ok=True)
            Path(prj, rel).write_text("// test\n")
        Path(prj, "dutchman.toml").write_text(MINIMAL)
        mk = os.path.join(self.dutchman, "dutchman.mk").replace(" ", "\\ ")
        Path(self.consumer, "Makefile").write_text(
            f"DUTCHMAN_PROJECTS := prj/*\ninclude {mk}\n")
        vivado = os.path.join(self.tmp, "bin", "vivado")
        os.makedirs(os.path.dirname(vivado))
        Path(vivado).write_text("#!/bin/sh\ntouch \"$0.called\"\nexit 0\n")
        os.chmod(vivado, 0o755)
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX")}
        self.env.update({"XILINX_VIVADO": vendor_root(vivado), "DUTCHMAN_PYTHON": sys.executable})

    def snapshot(self):
        tree = {}
        for top, dirs, files in os.walk(self.tmp):
            for name in dirs + files:
                path = os.path.join(top, name)
                tree[os.path.relpath(path, self.tmp)] = (
                    None if os.path.isdir(path) else Path(path).read_bytes())
        return tree

    def assert_no_writes(self, before, proc):
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("  build root: ", proc.stdout)
        after = self.snapshot()
        self.assertEqual(sorted(set(after) - set(before)), [])
        self.assertEqual(after, before)
        self.assertEqual([p for p in after if p.endswith(".pyc") or "__pycache__" in p], [])

    def test_make_preview_writes_no_bytecode(self):
        before = self.snapshot()
        self.assertEqual([p for p in before if "__pycache__" in p], [])
        for target in ("hw", "generate", "clean"):
            with self.subTest(target=target):
                proc = subprocess.run(["make", "--no-print-directory", "-C", self.consumer,
                                       target, "DRYRUN=1"], env=self.env, capture_output=True,
                                      text=True, timeout=60)
                self.assert_no_writes(before, proc)

    def test_direct_preview_writes_no_bytecode(self):
        before = self.snapshot()
        for target in ("hw", "generate", "clean"):
            with self.subTest(target=target):
                proc = subprocess.run(
                    [sys.executable, os.path.join(self.dutchman, "dutchman.py"), target,
                     "--root", self.consumer, "--search", "prj/*", "--dry-run"],
                    cwd=self.tmp, env=self.env, capture_output=True, text=True, timeout=60)
                self.assert_no_writes(before, proc)


if __name__ == "__main__":
    unittest.main()
