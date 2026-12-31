"""The shipped examples/zybo_demo Makefile works under a path with spaces.

The example is a real consumer: its Makefile includes ../../dutchman.mk, and
docs/usage-model.md requires the same invocation to work via `make -C` and via
an external `make -f`, "including consumer paths with spaces". A fresh git
archive of the repository may land in a folder with spaces, so these tests
copy the repository under such a path and drive the shipped example Makefile
from there — the file consumers actually copy, not the synthetic consumer
Makefile of test_consumer_commands.py.

The suite needs no Xilinx tools: `list` and a dry-run `generate` neither resolve
nor launch a tool, and the tests unset XILINX_VIVADO to prove it. The entry
point's argv is captured so --root and --caller-dir can be checked.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from helpers import REPO

# Records every dutchman.py invocation's argv (one tab-separated line per
# call), then runs the real Python so behavior stays genuine. The same
# mechanism as test_consumer_commands.py; kept local so this file exercises
# the shipped example without depending on another test module.
RECORDING_PYTHON = """\
#!/bin/sh
{
  printf 'argv'
  for a in "$@"; do printf '\\t%s' "$a"; done
  printf '\\n'
} >> "$DUTCHMAN_ARGV_LOG"
exec "__PYTHON__" "$@"
"""


def _ignore_junk(dirpath, names):
    """Keep the copy to what a fresh git archive of the repository holds."""
    ignored = {
        ".git",
        "__pycache__",
        ".ruff_cache",
        "build",
        ".venv",
        "_build",
        "setup.env",
        ".dutchman.local.toml",
        "vivado-boards",
    }
    return {n for n in names if n in ignored or n.endswith(".egg-info")}


class ExampleMakefileSpaceTests(unittest.TestCase):
    """The example Makefile, driven from a repository copy under a spaced path."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="dutchman example ")
        self.addCleanup(shutil.rmtree, self._tmp, ignore_errors=True)
        # A fresh git archive lands under a path with spaces.
        self.repo = os.path.join(self._tmp, "demo folder")
        shutil.copytree(REPO, self.repo, ignore=_ignore_junk)
        self.example = os.path.join(self.repo, "examples", "zybo_demo")
        # An unrelated folder to invoke make -f from.
        self.elsewhere = os.path.join(self._tmp, "elsewhere")
        os.makedirs(self.elsewhere)
        self.argv_log = os.path.join(self._tmp, "argv.log")
        self.recorder = self._write_exe(
            "recording-python", RECORDING_PYTHON.replace("__PYTHON__", sys.executable)
        )

    def _write_exe(self, name, text):
        path = os.path.join(self._tmp, "bin", name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(path, 0o755)
        return path

    def run_make(self, *args, cwd):
        environ = dict(os.environ)
        # No vendor installation anywhere: list and a dry-run generate must not
        # need one, and a command that tried would fail to resolve a tool.
        environ.pop("XILINX_VIVADO", None)
        environ.pop("XILINX_VITIS", None)
        environ.update({"PYTHON": self.recorder, "DUTCHMAN_ARGV_LOG": self.argv_log})
        return subprocess.run(
            ["make", "--no-print-directory", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            env=environ,
            timeout=120,
        )

    def argv_lines(self):
        """Every recorded dutchman.py invocation as a list of arguments."""
        if not os.path.exists(self.argv_log):
            return []
        with open(self.argv_log, encoding="utf-8") as f:
            return [line.rstrip("\n").split("\t")[1:] for line in f if line.startswith("argv")]

    def tree(self):
        """Snapshot of the copy as (path relative to the repo, size), sorted."""
        out = []
        for dirpath, dirnames, filenames in os.walk(self.repo):
            dirnames.sort()
            for name in sorted(filenames):
                path = os.path.join(dirpath, name)
                out.append((os.path.relpath(path, self.repo), os.path.getsize(path)))
        return out

    def assert_lists_all_projects(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn("problems:", proc.stdout)
        blinky = [line for line in proc.stdout.splitlines() if line.startswith("blinky")]
        self.assertEqual(len(blinky), 1, proc.stdout)
        self.assertIn("(default)", blinky[0])
        self.assertIn("ps_gpio", proc.stdout)
        self.assertIn("rtl_ip", proc.stdout)
        self.assertIn("ps_custom_ip", proc.stdout)

    def test_make_C_lists_all_projects(self):
        before = self.tree()
        proc = self.run_make("-C", self.example, "list", cwd=self.elsewhere)
        self.assert_lists_all_projects(proc)
        argv = self.argv_lines()[-1]
        self.assertEqual(argv[0], os.path.join(self.repo, "dutchman.py"))
        self.assertEqual(argv[1], "list")
        self.assertEqual(argv[argv.index("--root") + 1], self.example)
        # make -C works in its own folder, so that is also the caller folder.
        self.assertEqual(argv[argv.index("--caller-dir") + 1], self.example)
        self.assertEqual(
            [argv[i + 1] for i, a in enumerate(argv) if a == "--search"],
            ["blinky", "ps_gpio", "rtl_ip", "ps_custom_ip"],
        )
        self.assertEqual(argv[argv.index("--project") + 1], "")
        self.assertEqual(argv[argv.index("--default-project") + 1], "blinky")
        self.assertNotIn("--dry-run", argv)
        self.assertEqual(self.tree(), before)
        self.assertFalse(os.path.exists(os.path.join(self.example, "build")))

    def test_make_f_lists_all_projects(self):
        before = self.tree()
        proc = self.run_make(
            "-f", os.path.join(self.example, "Makefile"), "list", cwd=self.elsewhere
        )
        self.assert_lists_all_projects(proc)
        argv = self.argv_lines()[-1]
        self.assertEqual(argv[0], os.path.join(self.repo, "dutchman.py"))
        self.assertEqual(argv[1], "list")
        self.assertEqual(argv[argv.index("--root") + 1], self.example)
        # An external make -f keeps the folder make started in as the caller.
        self.assertEqual(argv[argv.index("--caller-dir") + 1], self.elsewhere)
        self.assertEqual(
            [argv[i + 1] for i, a in enumerate(argv) if a == "--search"],
            ["blinky", "ps_gpio", "rtl_ip", "ps_custom_ip"],
        )
        self.assertEqual(argv[argv.index("--default-project") + 1], "blinky")
        self.assertEqual(self.tree(), before)
        self.assertFalse(os.path.exists(os.path.join(self.example, "build")))

    def assert_previews_blinky_generate(self, proc, argv):
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("dutchman: generate\n", proc.stdout)
        build_root = os.path.join(self.example, "build")
        self.assertIn(f"build root: {build_root}", proc.stdout)
        self.assertIn("blinky", proc.stdout)
        self.assertIn("scripts", proc.stdout)
        self.assertEqual(argv[1], "generate")
        self.assertIn("--dry-run", argv)
        self.assertEqual(argv[argv.index("--root") + 1], self.example)
        self.assertEqual(argv[argv.index("--project") + 1], "")
        self.assertEqual(argv[argv.index("--default-project") + 1], "blinky")

    def test_make_C_previews_blinky_generate_without_vivado(self):
        before = self.tree()
        proc = self.run_make("-C", self.example, "generate", "DRYRUN=1", cwd=self.elsewhere)
        argv = self.argv_lines()[-1]
        self.assert_previews_blinky_generate(proc, argv)
        self.assertEqual(argv[argv.index("--caller-dir") + 1], self.example)
        # The preview wrote nothing: no workspace, no scripts, tree untouched.
        self.assertEqual(self.tree(), before)
        self.assertFalse(os.path.exists(os.path.join(self.example, "build")))

    def test_make_f_previews_blinky_generate_without_vivado(self):
        before = self.tree()
        proc = self.run_make(
            "-f", os.path.join(self.example, "Makefile"), "generate", "DRYRUN=1", cwd=self.elsewhere
        )
        argv = self.argv_lines()[-1]
        self.assert_previews_blinky_generate(proc, argv)
        self.assertEqual(argv[argv.index("--caller-dir") + 1], self.elsewhere)
        self.assertEqual(self.tree(), before)
        self.assertFalse(os.path.exists(os.path.join(self.example, "build")))


if __name__ == "__main__":
    unittest.main()
