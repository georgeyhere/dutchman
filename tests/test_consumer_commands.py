"""Consumer commands driven through real GNU Make (Phase 2 reproductions).

Each test builds a throwaway consumer with two temporary manifests, then runs
the real `make` against dutchman.mk with a recording Python entry point and a
fake Vivado, and checks the consumer contract from docs/usage-model.md:

  * the same invocation works via `make -C` and via an external `make -f`,
    including consumer paths with spaces, with the entry-point argv captured;
  * default selection, duplicate names, malformed manifests, unselected board
    repos, and PROJECT=all with one broken project behave as documented;
  * preflight failures launch zero tool processes.

Some assertions here fail at the Phase 1 baseline; reproducing those failures
is the point. Do not weaken assertions to make them pass.
"""

import os
import subprocess
import sys
import unittest

from dutchman_core import checkout_root
from dutchman_core.execution import cli
from helpers import vendor_root
from helpers import FAKE_MARKERS, MINIMAL, REPO

# Records every dutchman.py invocation's argv (one tab-separated line per
# call), then runs the real Python so behavior stays genuine.
RECORDING_PYTHON = """\
#!/bin/sh
{
  printf 'argv'
  for a in "$@"; do printf '\\t%s' "$a"; done
  printf '\\n'
} >> "$DUTCHMAN_ARGV_LOG"
exec "__PYTHON__" "$@"
"""

# Fake Vivado: records the sourced script (a run driver), optionally fails
# for scripts whose path matches FAKE_FAIL_PATTERN, copies the driver's
# markers into its -log, and with FAKE_TOUCH_ALL writes every output an
# RTL-only project with the default top declares.
FAKE_VIVADO = """\
#!/bin/sh
script=""; log=""
while [ $# -gt 0 ]; do
  case "$1" in
    -source) script="$2"; shift ;;
    -log) log="$2"; shift ;;
  esac
  shift
done
if [ -n "$FAKE_CALLS" ]; then
  printf '%s\\n' "$script" >> "$FAKE_CALLS"
fi
if [ -n "$FAKE_FAIL_PATTERN" ]; then
  case "$script" in
    *"$FAKE_FAIL_PATTERN"*)
      echo "fake vivado: failing by design ($FAKE_FAIL_PATTERN)" >&2
      exit 1 ;;
  esac
fi
if [ -n "$FAKE_TOUCH_ALL" ]; then
  root="${script%/scripts/*}"
  proj=$(basename "$root")
  mkdir -p "$root/project" "$root/synth" "$root/opt" "$root/place" "$root/route" "$root/bit"
  for f in "project/$proj.xpr" synth/synth.dcp opt/opt.dcp place/place.dcp route/route.dcp \\
           bit/top.bit route/route_route_status.rpt route/route_drc.rpt; do
    echo x > "$root/$f"
  done
  for st in synth opt place route; do
    echo x > "$root/$st/${st}_timing.rpt"
    echo x > "$root/$st/${st}_utilization.rpt"
  done
fi
""" + FAKE_MARKERS + """\
exit 0
"""


# The documented consumer bootstrap (see the dutchman.mk header). Make's path
# functions split on spaces, so the Makefile's own path is read from
# MAKEFILE_LIST with spaces protected, and the include escapes them again.
BOOTSTRAP = "include $(subst |,\\ ,$(dir $(patsubst |%,%,$(subst $() ,|,$(MAKEFILE_LIST)))))"
CONSUMER_MAKEFILE = (
    BOOTSTRAP
    + """dutchman/dutchman.mk
DUTCHMAN_PROJECTS := prj/*
DUTCHMAN_DEFAULT_PROJECT := __DEFAULT__
"""
)


class ConsumerCmdBase(unittest.TestCase):
    """A consumer with a Makefile that includes dutchman.mk the documented way."""

    folder_name = "consumer"
    default_project = "alpha"

    def setUp(self):
        import shutil
        import tempfile
        self._tmp = tempfile.mkdtemp(prefix="dutchman-consumer-cmd-")
        self.addCleanup(shutil.rmtree, self._tmp, ignore_errors=True)
        self.root = os.path.join(self._tmp, self.folder_name)
        os.makedirs(self.root)
        # Dutchman as the consumer's submodule: dutchman.mk and dutchman.py
        # resolve through this link, as in examples/zybo_demo.
        os.symlink(REPO, os.path.join(self.root, "dutchman"))
        self.write("Makefile", CONSUMER_MAKEFILE.replace("__DEFAULT__", self.default_project))
        # Tools live outside the consumer root so discovery never sees them.
        self.bin = os.path.join(self._tmp, "bin")
        os.makedirs(self.bin)
        self.stale_pwd = os.path.join(self._tmp, "stale pwd")
        os.makedirs(self.stale_pwd)
        self.argv_log = os.path.join(self._tmp, "argv.log")
        self.calls_file = os.path.join(self._tmp, "vivado-calls")
        self.fake_vivado = self._write_exe("vivado", FAKE_VIVADO)
        self.vendor = vendor_root(self.fake_vivado)
        self.recorder = self._write_exe(
            "recording-python", RECORDING_PYTHON.replace("__PYTHON__", sys.executable))

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def _write_exe(self, name, text):
        path = os.path.join(self.bin, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(path, 0o755)
        return path

    def project(self, name, folder=None, extra="", config=None):
        """One consumer manifest plus its sources; returns the manifest path."""
        folder = folder or os.path.join("prj", name)
        for f in ("rtl/top.v", "c/a.xdc"):
            self.write(os.path.join(folder, f), "// test\n")
        text = config if config is not None else MINIMAL.replace(
            'name = "demo"', f'name = "{name}"')
        return self.write(os.path.join(folder, "dutchman.toml"), text + extra)

    def manifest(self, name):
        return MINIMAL.replace('name = "demo"', f'name = "{name}"')

    def run_make(self, *args, env=None, cwd=None):
        environ = dict(os.environ)
        environ.update({
            "DUTCHMAN_PYTHON": self.recorder,
            "XILINX_VIVADO": self.vendor,
            "FAKE_CALLS": self.calls_file,
            "DUTCHMAN_ARGV_LOG": self.argv_log,
        })
        # A deliberately stale PWD, as left by a launcher that changes folder
        # without updating it. Dutchman must never resolve paths from it.
        environ["PWD"] = self.stale_pwd
        environ.update(env or {})
        return subprocess.run(["make", "--no-print-directory", *args],
                              cwd=cwd or self._tmp, capture_output=True,
                              text=True, env=environ, timeout=120)

    def build(self, project):
        return os.path.join(self.root, "build", project)

    def argv_lines(self):
        """Every recorded dutchman.py invocation as a list of arguments."""
        if not os.path.exists(self.argv_log):
            return []
        with open(self.argv_log, encoding="utf-8") as f:
            return [line.rstrip("\n").split("\t")[1:] for line in f if line.startswith("argv")]

    def vivado_calls(self):
        if not os.path.exists(self.calls_file):
            return []
        with open(self.calls_file, encoding="utf-8") as f:
            return [line.rstrip("\n") for line in f if line.strip()]

    def drivers(self, project):
        """Run drivers launched for project, checked to live in their own run folders."""
        calls = self.vivado_calls()
        scripts = os.path.join(self.build(project), "scripts")
        for c in calls:
            if not c.startswith(scripts + os.sep):
                continue
            self.assertNotEqual(os.path.dirname(c), scripts, f"{c} is not run-specific")
        return [os.path.basename(c) for c in calls if c.startswith(scripts + os.sep)]

    def assert_preflight_failure(self, proc, needle):
        """A failed selection must name the problem and launch no tool."""
        self.assertNotEqual(proc.returncode, 0, proc.stdout)
        combined = proc.stdout + proc.stderr
        self.assertIn(needle, combined)
        self.assertEqual(self.vivado_calls(), [])


class PlainPathTests(ConsumerCmdBase):
    """The consumer contract, with and without `make -C`/`-f`, plain paths."""

    def test_make_C_lists_projects_and_captures_argv(self):
        self.project("alpha")
        self.project("beta")
        proc = self.run_make("-C", self.root, "list")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("alpha", proc.stdout)
        self.assertIn("beta", proc.stdout)
        self.assertEqual(self.vivado_calls(), [])  # inspection launches no tools
        calls = self.argv_lines()
        self.assertEqual(len(calls), 1, calls)
        argv = calls[0]
        self.assertTrue(argv[0].endswith(os.path.join("dutchman", "dutchman.py")), argv[0])
        self.assertEqual(argv[1], "list")
        self.assertEqual(argv[argv.index("--root") + 1], self.root)
        self.assertEqual(argv[argv.index("--search") + 1], "prj/*")
        self.assertEqual(argv[argv.index("--project") + 1], "")
        self.assertEqual(argv[argv.index("--default-project") + 1], "alpha")

    def test_make_external_f_plain_path(self):
        self.project("alpha")
        self.project("beta")
        proc = self.run_make("-f", os.path.join(self.root, "Makefile"), "list",
                             cwd=self._tmp)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("alpha", proc.stdout)
        self.assertIn("beta", proc.stdout)
        self.assertEqual(self.vivado_calls(), [])

    def test_default_project_is_selected(self):
        self.project("alpha")
        self.project("beta")
        proc = self.run_make("-C", self.root, "generate")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(os.path.isfile(os.path.join(self.build("alpha"),
                                                    "scripts", "project.tcl")))
        # Run drivers are written only when a run starts.
        self.assertFalse(os.path.exists(os.path.join(self.build("alpha"),
                                                     "scripts", "hw.tcl")))
        self.assertFalse(os.path.exists(self.build("beta")),
                         "only the default project may be built")
        argv = self.argv_lines()[-1]
        self.assertEqual(argv[1], "generate")
        self.assertEqual(argv[argv.index("--project") + 1], "")
        self.assertEqual(argv[argv.index("--default-project") + 1], "alpha")

    def test_duplicate_names_fail_before_any_tool(self):
        self.project("demo", folder="prj/a")
        self.project("demo", folder="prj/b")
        proc = self.run_make("-C", self.root, "generate", "PROJECT=all")
        self.assert_preflight_failure(proc, "Two projects are both named 'demo'")
        self.assertIn(os.path.join("prj", "a", "dutchman.toml"), proc.stdout + proc.stderr)
        self.assertIn(os.path.join("prj", "b", "dutchman.toml"), proc.stdout + proc.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.root, "build")))

    def test_malformed_manifest_is_listed(self):
        # The usage model: `make list` surfaces malformed manifests instead of
        # dying on them, and never runs tools.
        self.project("alpha")
        self.project("beta", extra="\nbogus = 1\n")
        proc = self.run_make("-C", self.root, "list")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("alpha", proc.stdout)
        self.assertIn("bogus", proc.stdout + proc.stderr)
        self.assertIn("beta", proc.stdout + proc.stderr)
        self.assertEqual(self.vivado_calls(), [])

    def test_unselected_missing_board_repo_does_not_block_selected(self):
        # The usage model: a missing, unrelated board repo must never block
        # the selected project.
        self.project("alpha")
        self.project("beta", extra='\n[repositories]\nboards = ["../missing-boards"]\n')
        proc = self.run_make("-C", self.root, "hw", "PROJECT=alpha",
                             env={"FAKE_TOUCH_ALL": "1"})
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(len(self.vivado_calls()), 1)
        self.assertEqual(self.drivers("alpha"), ["hw.tcl"])
        self.assertTrue(os.path.isfile(os.path.join(self.build("alpha"), "bit", "top.bit")))
        self.assertFalse(os.path.exists(self.build("beta")))

    def test_all_with_broken_manifest_is_preflight_failure(self):
        # PROJECT=all validates the whole selection before any tool starts.
        self.project("alpha")
        self.project("beta", extra="\nbogus = 1\n")
        proc = self.run_make("-C", self.root, "hw", "PROJECT=all",
                             env={"FAKE_TOUCH_ALL": "1"})
        self.assert_preflight_failure(proc, "bogus")
        self.assertFalse(os.path.exists(self.build("alpha")))
        self.assertFalse(os.path.exists(self.build("beta")))

    def test_all_stops_on_first_build_failure(self):
        # Name order, stop on the first build failure: alpha fails in the tool,
        # so zeta must never launch.
        self.project("alpha")
        self.project("zeta")
        proc = self.run_make("-C", self.root, "hw", "PROJECT=all",
                             env={"FAKE_TOUCH_ALL": "1", "FAKE_FAIL_PATTERN": "alpha"})
        self.assertNotEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("alpha", proc.stdout + proc.stderr)
        self.assertIn("FAILED", proc.stdout + proc.stderr)
        self.assertEqual(len(self.vivado_calls()), 1)
        self.assertEqual(self.drivers("alpha"), ["hw.tcl"])
        self.assertFalse(os.path.exists(self.build("zeta")))


class SpacePathTests(ConsumerCmdBase):
    """The same invocations under a consumer path with spaces (usage model:
    'The same invocation must work from another folder with make -C or
    make -f, including consumer paths with spaces.')"""

    folder_name = "consumer with spaces"

    def test_make_C_path_with_spaces(self):
        self.project("alpha")
        self.project("beta")
        proc = self.run_make("-C", self.root, "list")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("alpha", proc.stdout)
        self.assertIn("beta", proc.stdout)
        self.assertEqual(self.vivado_calls(), [])

    def test_make_external_f_path_with_spaces(self):
        self.project("alpha")
        self.project("beta")
        proc = self.run_make("-f", os.path.join(self.root, "Makefile"), "list",
                             cwd=self._tmp)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("alpha", proc.stdout)
        self.assertIn("beta", proc.stdout)
        self.assertEqual(self.vivado_calls(), [])

    def test_make_C_path_with_spaces_builds_selected_project(self):
        self.project("alpha")
        self.project("beta")
        proc = self.run_make("-C", self.root, "generate", "PROJECT=beta")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(os.path.isfile(os.path.join(self.build("beta"),
                                                    "scripts", "project.tcl")))
        self.assertFalse(os.path.exists(self.build("alpha")))


class CheckoutRootTests(ConsumerCmdBase):
    """Discovery excludes the Dutchman checkout itself, whatever the CLI module's depth."""

    def test_computed_root_is_the_checkout(self):
        root = checkout_root()
        self.assertEqual(os.path.realpath(root), os.path.realpath(REPO))
        self.assertEqual(cli.DUTCHMAN_DIR, root)
        for name in ("dutchman.py", "dutchman.mk"):
            self.assertTrue(os.path.isfile(os.path.join(root, name)), name)

    def test_broad_search_does_not_list_vendored_demo_manifests(self):
        self.project("alpha")
        # "*" expands to the vendored link itself, so discovery walks into the
        # checkout (as it would a real submodule folder) and must prune it.
        proc = self.run_make("-C", self.root, "list", "DUTCHMAN_PROJECTS=*")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("alpha", proc.stdout)
        self.assertNotIn(os.path.join("examples", "zybo_demo"), proc.stdout)
        self.assertNotIn("blinky", proc.stdout)
        self.assertNotIn("ps_gpio", proc.stdout)
        self.assertEqual(self.vivado_calls(), [])

    def test_search_of_the_vendored_checkout_finds_no_manifest(self):
        proc = self.run_make("-C", self.root, "list", "DUTCHMAN_PROJECTS=dutchman")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("No dutchman.toml found", proc.stdout)
        self.assertNotIn(os.path.join("examples", "zybo_demo"), proc.stdout)
        self.assertEqual(self.vivado_calls(), [])


if __name__ == "__main__":
    unittest.main()
