import io
import os
import stat
import subprocess
import sys
import textwrap
import unittest

from dutchman import cli
from dutchman.adapters import adapter_for
from dutchman.config import load_project
from dutchman.errors import DutchmanError
from dutchman.generate import StageScript
from dutchman.layout import Layout
from dutchman.runner import ProjectLock, failed_stage, run_stage

from helpers import EXAMPLES, MINIMAL, REPO, TempConsumer

# A fake vivado: writes its -log, touches FAKE_TOUCH files, exits FAKE_RC.
FAKE = textwrap.dedent("""\
    #!/bin/sh
    log=""; script=""
    while [ $# -gt 0 ]; do
      case "$1" in -log) log="$2"; shift;; -source) script="$2"; shift;; esac; shift
    done
    echo "fake vivado ran $script display=${DISPLAY:-unset}" > "$log"
    [ -n "$FAKE_LOG_TEXT" ] && printf "$FAKE_LOG_TEXT" >> "$log"
    [ -n "$FAKE_CALLS" ] && echo "$script" >> "$FAKE_CALLS"
    for f in $FAKE_TOUCH; do mkdir -p "$(dirname "$f")"; : > "$f"; done
    exit ${FAKE_RC:-0}
    """)


class RunnerTests(TempConsumer):
    def setUp(self):
        super().setUp()
        self.p = load_project(self.project())
        self.layout = Layout(os.path.join(self.root, "build"), self.p)
        self.exe = os.path.join(self.root, "bin", "vivado")
        os.makedirs(os.path.dirname(self.exe))
        with open(self.exe, "w") as f:
            f.write(FAKE)
        os.chmod(self.exe, os.stat(self.exe).st_mode | stat.S_IXUSR)
        self.out_file = self.layout.checkpoint("opt")
        self.script = StageScript("opt", self.layout.script("opt"), "", (), (self.out_file,))
        os.makedirs(os.path.dirname(self.script.path))
        open(self.script.path, "w").close()

    def run_it(self, **env):
        environ = dict(os.environ, DISPLAY=":0", **env)
        buf = io.StringIO()
        with ProjectLock(self.layout.lock, self.p.name):
            r = run_stage(self.script, self.layout, self.exe, adapter_for("2026.2"), out=buf, environ=environ)
        return r, buf.getvalue()

    def test_success_needs_outputs(self):
        r, _ = self.run_it(FAKE_TOUCH=self.out_file)
        self.assertTrue(r.ok)
        with open(r.log) as f:
            self.assertIn("display=unset", f.read())

    def test_nonzero_exit_fails_and_prints_rerun(self):
        r, text = self.run_it(FAKE_RC="1", FAKE_TOUCH=self.out_file)
        self.assertFalse(r.ok)
        self.assertIn("FAILED (exit status 1)", text)
        self.assertIn("rerun:  cd ", text)
        self.assertIn(self.layout.log("opt"), text)

    def test_missing_output_fails_even_with_exit_zero(self):
        r, text = self.run_it()
        self.assertFalse(r.ok)
        self.assertIn("missing outputs", text)

    def test_old_output_removed_before_run(self):
        os.makedirs(os.path.dirname(self.out_file), exist_ok=True)
        open(self.out_file, "w").close()
        r, _ = self.run_it(FAKE_RC="1")
        self.assertFalse(os.path.exists(self.out_file))

    def test_chained_failure_names_the_running_stage(self):
        self.script = StageScript("hw", self.layout.script("hw"), "", (), (self.out_file,))
        os.makedirs(os.path.dirname(self.script.path), exist_ok=True)
        open(self.script.path, "w").close()
        r, text = self.run_it(FAKE_RC="1", FAKE_LOG_TEXT="DUTCHMAN: synth starting\\nDUTCHMAN: synth finished\\n"
                                                         "DUTCHMAN: opt starting\\nERROR: boom\\n")
        self.assertFalse(r.ok)
        self.assertIn("stage:  opt", text)
        self.assertEqual(failed_stage(r.log), "opt")

    def test_second_lock_fails_clearly(self):
        with ProjectLock(self.layout.lock, self.p.name):
            code = ("import sys; sys.path.insert(0, %r)\n"
                    "from dutchman.runner import ProjectLock\n"
                    "from dutchman.errors import DutchmanError\n"
                    "try:\n    ProjectLock(%r, 'demo').__enter__()\nexcept DutchmanError as e:\n"
                    "    print(e); sys.exit(3)\n") % (REPO, self.layout.lock)
            proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 3)
        self.assertIn("Another build of 'demo' is running", proc.stdout)


class CliTests(TempConsumer):
    def setUp(self):
        super().setUp()
        self.project("prj/a", MINIMAL.replace('"demo"', '"alpha"'))
        self.project("prj/b", MINIMAL.replace('"demo"', '"beta"'))

    def main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        old = sys.stderr
        sys.stderr = err
        try:
            rc = cli.main(list(args) + ["--root", self.root], out=out, environ={})
        finally:
            sys.stderr = old
        return rc, out.getvalue(), err.getvalue()

    def test_list(self):
        rc, out, _ = self.main("list")
        self.assertEqual(rc, 0)
        self.assertIn("alpha", out)

    def test_generate_all(self):
        rc, out, _ = self.main("generate", "--project", "all")
        self.assertEqual(rc, 0)
        self.assertTrue(os.path.isfile(os.path.join(self.root, "build/alpha/scripts/project.tcl")))
        self.assertTrue(os.path.isfile(os.path.join(self.root, "build/beta/scripts/default/route.tcl")))

    def test_later_phase_commands_say_so(self):
        rc, _, err = self.main("status")
        self.assertEqual(rc, 2)
        self.assertIn("Phase 3", err)

    def test_stage_without_tools_explains_setup(self):
        rc, _, err = self.main("place", "--project", "alpha")
        self.assertEqual(rc, 2)
        self.assertIn("Cannot find vivado 2026.2", err)

    def install_fake(self):
        exe = os.path.join(self.root, "x", "2026.2", "Vivado", "bin", "vivado")
        os.makedirs(os.path.dirname(exe), exist_ok=True)
        with open(exe, "w") as f:
            f.write(FAKE)
        os.chmod(exe, 0o755)
        self.write(".dutchman.local.toml", f'[tools]\ninstall_root = "{os.path.join(self.root, "x")}"\n')

    def calls_for_hw(self, project):
        self.install_fake()
        calls = os.path.join(self.root, "calls.txt")
        old = dict(os.environ)
        os.environ["FAKE_CALLS"] = calls
        try:
            out, err = io.StringIO(), io.StringIO()
            sys.stderr, saved = err, sys.stderr
            try:
                rc = cli.main(["hw", "--project", project, "--root", self.root], out=out)
            finally:
                sys.stderr = saved
        finally:
            os.environ.clear()
            os.environ.update(old)
        with open(calls) as f:
            return rc, [os.path.basename(line.strip()) for line in f], out.getvalue()

    def test_hw_runs_one_session_by_default(self):
        rc, calls, out = self.calls_for_hw("alpha")
        self.assertEqual(rc, 1)  # the fake writes no outputs
        self.assertEqual(calls, ["hw.tcl"])
        self.assertIn("alpha: hw FAILED (missing outputs", out)

    def test_hw_per_stage_runs_a_process_per_stage(self):
        self.project("prj/c", MINIMAL.replace('"demo"', '"gamma"') + '[build]\nhw_session = "per_stage"\n')
        rc, calls, _ = self.calls_for_hw("gamma")
        self.assertEqual(rc, 1)
        self.assertEqual(calls, ["project.tcl"])  # stops at the first stage's missing outputs

    def test_stage_needs_previous_checkpoint(self):
        self.install_fake()
        rc, _, err = self.main("place", "--project", "alpha")
        self.assertEqual(rc, 2)
        self.assertIn("place needs", err)
        self.assertIn("make opt", err)

    def test_unqualified_version(self):
        self.project("prj/c", MINIMAL.replace('"demo"', '"gamma"').replace("2026.2", "2019.1"))
        rc, _, err = self.main("generate", "--project", "gamma")
        self.assertEqual(rc, 2)
        self.assertIn("not qualified", err)

    def test_clean_removes_build_folder_contents(self):
        self.main("generate", "--project", "alpha")
        rc, _, _ = self.main("clean", "--project", "alpha")
        self.assertEqual(rc, 0)
        # The ownership marker and the lock stay, so the folder remains owned.
        self.assertEqual(sorted(os.listdir(os.path.join(self.root, "build/alpha"))),
                         [".dutchman-workspace", ".lock"])


class MakeTests(unittest.TestCase):
    """The Make fragment works from any folder."""

    def test_make_list_from_another_folder(self):
        for args in (["-C", EXAMPLES], ["-f", os.path.join(EXAMPLES, "Makefile")]):
            proc = subprocess.run(["make", "--no-print-directory", *args, "list"], cwd="/",
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("blinky", proc.stdout)

    def test_make_reports_errors_with_nonzero_exit(self):
        proc = subprocess.run(["make", "-C", EXAMPLES, "status"], capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("not available yet", proc.stderr)


if __name__ == "__main__":
    unittest.main()
