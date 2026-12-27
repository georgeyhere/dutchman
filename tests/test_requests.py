"""Phase 2E: request resolution, guarded writers and dry runs through real Make.

Every command resolves one BuildCommand (command, projects, build root, explicit
inputs, simulation selectors, dry-run) before anything is written. These
tests drive dutchman.mk with a recording Python and a fake Vivado, under a
consumer path with spaces, and check that refusals and previews leave the
whole fixture byte-for-byte unchanged with no tool launched.
"""

import io
import os
import sys
import unittest
from pathlib import Path

from dutchman import cli, build
from unittest import mock
from dutchman.shared.errors import DutchmanError
from dutchman.arguments import OBSOLETE, parse_command
from dutchman.shared.config import load_project
from dutchman.vivado.paths import VivadoPaths
from helpers import vendor_root
from helpers import MINIMAL, TempConsumer, driver_sources, fake_dcp, record_chain
from test_consumer_commands import ConsumerCmdBase

MIGRATION = "ATTEMPT= is obsolete"
PER_STAGE = '\n[build]\nhw_session = "per_stage"\n'


class RequestCase(ConsumerCmdBase):
    folder_name = "consumer with spaces"

    def setUp(self):
        super().setUp()
        self.project("alpha")
        self.project("beta")
        self.caller = os.path.join(self._tmp, "caller dir")
        os.makedirs(self.caller)

    def snapshot(self):
        """Every entry under the fixture except the recorders' own logs."""
        skip = {self.argv_log, self.calls_file}
        tree = {}
        for top, dirs, files in os.walk(self._tmp, followlinks=False):
            for name in dirs + files:
                path = os.path.join(top, name)
                if path in skip:
                    continue
                rel = os.path.relpath(path, self._tmp)
                if os.path.islink(path):
                    tree[rel] = ("link", os.readlink(path))
                elif os.path.isdir(path):
                    tree[rel] = ("dir",)
                else:
                    tree[rel] = ("file", Path(path).read_bytes())
            dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(top, d))]
        return tree

    def make(self, *args, env=None):
        """make -f <consumer>/Makefile from the caller folder: relative paths
        resolve from the caller folder."""
        return self.run_make("-f", os.path.join(self.root, "Makefile"), *args, env=env,
                             cwd=self.caller)

    def make_C(self, *args, env=None):
        """make -C <consumer> from the caller folder: relative paths resolve
        from the -C folder, as make resolves -f."""
        return self.run_make("-C", self.root, *args, env=env, cwd=self.caller)

    def assert_unchanged(self, before, proc, *, ok, needle=None):
        output = proc.stdout + proc.stderr
        if ok:
            self.assertEqual(proc.returncode, 0, output)
        else:
            self.assertNotEqual(proc.returncode, 0, output)
        if needle:
            self.assertIn(needle, output)
        self.assertEqual(self.snapshot(), before, output)
        self.assertEqual(self.vivado_calls(), [], output)

    def owned_build(self, project="alpha"):
        """An owned workspace with output, made by the real tcl command."""
        proc = self.make("tcl", f"PROJECT={project}")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        # Recorded results through opt, so an explicit place previews as runnable.
        layout = VivadoPaths(os.path.join(self.root, "build"),
                        load_project(os.path.join(self.root, "prj", project, "dutchman.toml")))
        record_chain(layout, "opt")
        sentinel = os.path.join(self.build(project), "opt", "opt.dcp")
        return sentinel


class ToolVersionTests(RequestCase):
    def setUp(self):
        super().setUp()
        for name in ("alpha", "beta"):
            self.project(name, config=self.manifest(name).replace("2026.2", "2025.1"))

    def test_unqualified_preview_and_check_warn_once_without_launching(self):
        vendor_root(self.fake_vivado, "2025.1")
        before = self.snapshot()
        for args in (("hw", "DRYRUN=1"), ("check", "GOAL=hw")):
            with self.subTest(args=args):
                proc = self.make(*args, "PROJECT=all")
                self.assert_unchanged(before, proc, ok=True)
                self.assertEqual(proc.stderr.count("Vivado 2025.1 is not qualified"), 1)
                self.assertNotIn("warning:", proc.stdout)

    def test_tcl_warns_without_installation_but_list_and_clean_do_not(self):
        env = {"XILINX_VIVADO": ""}
        for target in ("list", "tcl", "clean"):
            with self.subTest(target=target):
                proc = self.make(target, "PROJECT=all", env=env)
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                self.assertEqual(proc.stderr.count("not qualified"), int(target == "tcl"))
        self.assertEqual(self.vivado_calls(), [])


class ObsoleteSelectorTests(RequestCase):
    def test_attempt_on_clean_is_refused_before_any_mutation(self):
        self.owned_build()
        before = self.snapshot()
        for runner in (self.make_C, self.make):
            proc = runner("clean", "ATTEMPT=old")
            self.assert_unchanged(before, proc, ok=False, needle=MIGRATION)
            self.assertIn("DUTCHMAN_BUILD_DIR", proc.stderr)

    def test_attempt_from_environment_is_refused_too(self):
        self.owned_build()
        before = self.snapshot()
        proc = self.make("clean", "PROJECT=all", env={"ATTEMPT": "old"})
        self.assert_unchanged(before, proc, ok=False, needle=MIGRATION)

    def test_attempt_with_dry_run_and_on_writers_is_refused(self):
        before = self.snapshot()
        for args in (("clean", "DRYRUN=1"), ("hw",), ("tcl",), ("place",), ("list",)):
            with self.subTest(args=args):
                proc = self.make(*args, "ATTEMPT=x")
                self.assert_unchanged(before, proc, ok=False, needle=MIGRATION)

    def test_unknown_selector_and_obsolete_selector_via_cli(self):
        with self.assertRaises(DutchmanError) as exc:
            parse_command("clean", root=self.root, selectors=["ATTEMPT=x"])
        self.assertEqual(str(exc.exception), OBSOLETE["ATTEMPT"])
        with self.assertRaises(DutchmanError) as exc:
            parse_command("hw", root=self.root, selectors=["BOGUS=1"])
        self.assertIn("Unknown selector BOGUS=", str(exc.exception))


class ExplicitInputTests(RequestCase):
    def dcp(self, rel="inputs/opt in.dcp", **kw):
        return fake_dcp(os.path.join(self.caller, rel), **kw)

    def test_dcp_refused_on_aggregate_and_non_checkpoint_targets(self):
        self.dcp()
        before = self.snapshot()
        for target in ("hw", "project", "synth", "tcl", "generate", "clean"):
            with self.subTest(target=target):
                proc = self.make(target, "DCP=inputs/opt in.dcp")
                self.assert_unchanged(before, proc, ok=False, needle="DCP=")
        proc = self.make("check", "GOAL=hw", "DCP=inputs/opt in.dcp")
        self.assert_unchanged(before, proc, ok=False, needle="refused on GOAL=hw")

    def test_dcp_refused_for_several_projects(self):
        self.dcp()
        before = self.snapshot()
        proc = self.make("place", "PROJECT=all", "DCP=inputs/opt in.dcp")
        self.assert_unchanged(before, proc, ok=False, needle="PROJECT=all")

    def test_dcp_resolves_from_caller_folder_with_f_and_C_folder_with_C(self):
        from_caller = self.dcp()
        from_root = fake_dcp(os.path.join(self.root, "inputs", "opt in.dcp"))
        before = self.snapshot()
        for runner, path in ((self.make, from_caller), (self.make_C, from_root)):
            with self.subTest(runner=runner.__name__):
                proc = runner("place", "DCP=inputs/opt in.dcp", "DRYRUN=1")
                self.assert_unchanged(before, proc, ok=True, needle=f"input:   {path}")
                self.assertIn("origin:  external file", proc.stdout)
                self.assertIn("unchecked: part and physical state are verified natively",
                              proc.stdout)

    def test_incompatible_dcp_execution_is_refused_without_mutation(self):
        self.dcp(part="xc7z010clg400-1")
        before = self.snapshot()
        proc = self.make("place", "DCP=inputs/opt in.dcp")
        self.assert_unchanged(before, proc, ok=False, needle="is for part xc7z010clg400-1")

    def test_missing_or_wrong_dcp_is_refused_with_resolved_path(self):
        before = self.snapshot()
        proc = self.make("place", "DCP=inputs/none.dcp")
        self.assert_unchanged(before, proc, ok=False,
                              needle=os.path.join(self.caller, "inputs", "none.dcp"))
        self.assertIn("does not exist", proc.stderr)
        Path(self.caller, "x.txt").write_text("x")
        before = self.snapshot()
        proc = self.make("place", "DCP=x.txt")
        self.assert_unchanged(before, proc, ok=False, needle="must be a .dcp file")

    def test_dcp_aliasing_the_stage_output_is_refused(self):
        self.owned_build()
        own = os.path.join(self.build("alpha"), "place", "place.dcp")
        fake_dcp(own, stage="place")
        before = self.snapshot()
        proc = self.make("place", f"DCP={own}", "DRYRUN=1")
        self.assert_unchanged(before, proc, ok=False, needle="own output")

    def test_xsa_only_on_single_project_sw(self):
        path = os.path.join(self.caller, "hw.xsa")
        Path(path).write_bytes(b"xsa\n")
        before = self.snapshot()
        for args in (("all", "XSA=hw.xsa"), ("hw", "XSA=hw.xsa"), ("place", "XSA=hw.xsa"),
                     ("check", "GOAL=all", "XSA=hw.xsa")):
            with self.subTest(args=args):
                proc = self.make(*args)
                self.assert_unchanged(before, proc, ok=False, needle="XSA=")
        proc = self.make("sw", "PROJECT=all", "XSA=hw.xsa")
        self.assert_unchanged(before, proc, ok=False, needle="PROJECT=all")
        proc = self.make("sw", "XSA=hw.xsa")
        self.assert_unchanged(before, proc, ok=False, needle="Phase 4")

    def test_xsa_resolves_from_caller_folder(self):
        Path(self.caller, "hw.xsa").write_bytes(b"xsa\n")
        request = parse_command("check", root=self.root, caller_dir=self.caller, default_project="alpha",
                          selectors=["GOAL=sw", "XSA=hw.xsa"], discover=False)
        self.assertEqual(request.xsa, os.path.join(self.caller, "hw.xsa"))


class BuildRootTests(RequestCase):
    def test_relative_build_dir_resolves_from_C_folder_with_make_C(self):
        proc = self.make_C("tcl", "DUTCHMAN_BUILD_DIR=out dir")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(os.path.isfile(os.path.join(self.root, "out dir", "alpha",
                                                    "scripts", "project.tcl")))
        self.assertFalse(os.path.exists(os.path.join(self.caller, "out dir")))
        self.assertEqual(os.listdir(self.stale_pwd), [])

    def test_relative_build_dir_resolves_from_caller_with_external_f(self):
        proc = self.make("generate", "PROJECT=beta", "DUTCHMAN_BUILD_DIR=out")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(os.path.isfile(os.path.join(self.caller, "out", "beta",
                                                    "scripts", "project.tcl")))

    def test_repair_command_names_project_and_build_root(self):
        proc = self.make("place", "DUTCHMAN_BUILD_DIR=out")
        self.assertNotEqual(proc.returncode, 0)
        root = os.path.join(self.caller, "out")
        self.assertIn(f"make opt PROJECT=alpha 'DUTCHMAN_BUILD_DIR={root}'", proc.stderr)
        self.assertFalse(os.path.exists(root))


class CommandTests(RequestCase):
    def test_tcl_and_generate_write_the_same_scripts(self):
        proc = self.make("tcl", "DUTCHMAN_BUILD_DIR=a")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        proc = self.make("generate", "DUTCHMAN_BUILD_DIR=b")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        a = os.path.join(self.caller, "a", "alpha", "scripts")
        b = os.path.join(self.caller, "b", "alpha", "scripts")
        names = sorted(os.path.relpath(os.path.join(t, f), a)
                       for t, _, fs in os.walk(a) for f in fs)
        self.assertEqual(names, sorted(os.path.relpath(os.path.join(t, f), b)
                                       for t, _, fs in os.walk(b) for f in fs))
        self.assertIn("project.tcl", names)
        self.assertEqual(self.vivado_calls(), [])

    def test_check_validates_goal_and_writes_nothing(self):
        before = self.snapshot()
        for args in ((), ("GOAL=hw",), ("GOAL=place",), ("GOAL=bit", "PROJECT=all")):
            with self.subTest(args=args):
                proc = self.make("check", *args)
                self.assert_unchanged(before, proc, ok=True, needle="alpha: ok")
                self.assertIn(self.fake_vivado, proc.stdout)

    def test_check_fails_on_bad_goal_missing_tool_or_goal_elsewhere(self):
        before = self.snapshot()
        proc = self.make("check", "GOAL=bogus")
        self.assert_unchanged(before, proc, ok=False, needle="GOAL=bogus is not a goal")
        proc = self.make("hw", "GOAL=hw")
        self.assert_unchanged(before, proc, ok=False, needle="belongs to 'make check'")
        proc = self.make("check", env={"XILINX_VIVADO": os.path.join(self._tmp, "none")})
        self.assert_unchanged(before, proc, ok=False, needle="problem:")

    def test_check_sim_goal_is_a_later_phase(self):
        before = self.snapshot()
        proc = self.make("check", "GOAL=sim", "SIM=counter")
        self.assert_unchanged(before, proc, ok=False, needle="simulation phase")

    def test_simulation_selectors_refused_on_hardware_but_ignored_from_environment(self):
        before = self.snapshot()
        proc = self.make("hw", "TEST=wrap", "DRYRUN=1")
        self.assert_unchanged(before, proc, ok=False, needle="TEST=")
        proc = self.make("hw", "DRYRUN=1", env={"TEST": "wrap", "SEED": "3", "DCP": "x.dcp"})
        self.assert_unchanged(before, proc, ok=True, needle="RUN")

    def test_no_plan_target_and_later_targets_say_so(self):
        proc = self.make("plan")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("No rule to make target", proc.stderr)
        for target in ("sw", "all", "status"):
            proc = self.make(target)
            self.assertIn("not available yet", proc.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.root, "build")))


class DryRunTests(RequestCase):
    def test_dry_runs_create_no_files_locks_or_processes(self):
        before = self.snapshot()
        for args in (("hw",), ("hw", "PROJECT=all"), ("tcl",), ("generate", "PROJECT=all"),
                     ("project",), ("clean",), ("clean", "PROJECT=all")):
            with self.subTest(args=args):
                proc = self.make(*args, "DRYRUN=1")
                self.assert_unchanged(before, proc, ok=True, needle=f"dutchman: {args[0]}\n  build root: ")

    def test_dry_run_of_owned_workspace_changes_nothing(self):
        self.owned_build()
        before = self.snapshot()
        for args in (("hw",), ("tcl",), ("clean",), ("place",)):
            with self.subTest(args=args):
                proc = self.make(*args, "DRYRUN=yes")
                # place needs a current opt result, which owned_build records.
                self.assert_unchanged(before, proc, ok=True, needle=f"dutchman: {args[0]}\n  build root: ")
        proc = self.make("clean", "DRYRUN=1")
        self.assertIn(f"remove:  {os.path.join(self.build('alpha'), 'opt')}", proc.stdout)

    def test_blocked_previews_exit_nonzero_and_create_nothing(self):
        before = self.snapshot()
        proc = self.make("place", "DRYRUN=1")
        self.assert_unchanged(before, proc, ok=False, needle="blocked:")
        proc = self.make("hw", "DRYRUN=1",
                         env={"XILINX_VIVADO": os.path.join(self._tmp, "none")})
        self.assert_unchanged(before, proc, ok=False, needle="BLOCKED")
        self.write("build/alpha/notes.txt", "foreign\n")
        before = self.snapshot()
        for target in ("clean", "tcl", "hw"):
            proc = self.make(target, "DRYRUN=1")
            self.assert_unchanged(before, proc, ok=False, needle="does not own it")

    def test_dryrun_zero_executes(self):
        proc = self.make("tcl", "DRYRUN=0")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(os.path.isdir(self.build("alpha")))

    def test_preview_lists_the_stages_execution_runs(self):
        self.project("gamma", extra=PER_STAGE)
        proc = self.make("hw", "PROJECT=gamma", "DRYRUN=1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        previewed = [line.split()[1] for line in proc.stdout.splitlines()
                     if line.strip().startswith("RUN ")]
        proc = self.make("hw", "PROJECT=gamma", env={"FAKE_TOUCH_ALL": "1"})
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        ran = [os.path.basename(c)[:-len(".tcl")] for c in self.vivado_calls()]
        self.assertEqual(previewed, ran)
        self.assertEqual(ran, ["project", "synth", "opt", "place", "route", "bitstream"])

    def test_single_session_preview_names_the_session_script(self):
        proc = self.make("hw", "DRYRUN=1")
        session = os.path.join(self.build("alpha"), "scripts", "<run-id>", "hw.tcl")
        self.assertIn(f"session: {session}", proc.stdout)
        proc = self.make("hw", env={"FAKE_TOUCH_ALL": "1"})
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(self.drivers("alpha"), ["hw.tcl"])
        scripts = os.path.join(self.build("alpha"), "scripts")
        self.assertEqual(driver_sources(self.vivado_calls()[0]),
                         [os.path.join(scripts, f"{st}.tcl") for st in
                          ("project", "synth", "opt", "place", "route", "bitstream")])


def before_lock(change):
    """Simulate an external change after validation, before the real writer takes its lock."""
    writer = build.workspace_writer

    def changed(*args, **kwargs):
        change()
        return writer(*args, **kwargs)

    return mock.patch.object(build, "workspace_writer", changed)


class GuardedWriterTests(TempConsumer):
    """Execution rechecks each project's inputs under its lock."""

    def setUp(self):
        super().setUp()
        self.project("prj/a", MINIMAL.replace('"demo"', '"alpha"'))
        exe = os.path.join(self.root, "tools", "bin", "vivado")
        os.makedirs(os.path.dirname(exe))
        Path(exe).write_text("#!/bin/sh\necho \"$@\" >> \"$FAKE_LOG\"\nexit 0\n")
        os.chmod(exe, 0o755)
        self.log = os.path.join(self.root, "tools", "calls")
        self.environ = {"XILINX_VIVADO": vendor_root(exe), "FAKE_LOG": self.log,
                        "PATH": os.defpath}

    def request(self, command, **kw):
        return parse_command(command, root=self.root, project="alpha", **kw)

    def test_input_removed_after_planning_refuses_without_running(self):
        opt = os.path.join(self.root, "build", "alpha", "opt", "opt.dcp")
        self.assertEqual(cli.main(["tcl", "--root", self.root], out=io.StringIO()), 0)
        record_chain(VivadoPaths(os.path.join(self.root, "build"),
                            load_project(os.path.join(self.root, "prj", "a", "dutchman.toml"))),
                     "opt")
        request = self.request("place")
        with before_lock(lambda: os.remove(opt)), self.assertRaises(DutchmanError) as exc:
            build.build(request, io.StringIO(), self.environ)
        self.assertIn("Refused under the lock", str(exc.exception))
        self.assertFalse(os.path.exists(self.log))

    def test_generate_is_guarded_by_the_workspace(self):
        self.write("build/alpha/notes.txt", "foreign\n")
        err = io.StringIO()
        old, sys.stderr = sys.stderr, err
        try:
            rc = cli.main(["generate", "--root", self.root], out=io.StringIO())
        finally:
            sys.stderr = old
        self.assertEqual(rc, 2)
        self.assertIn("does not own it", err.getvalue())
        self.assertEqual(os.listdir(os.path.join(self.root, "build", "alpha")), ["notes.txt"])

    def test_request_is_resolved_once_with_all_fields(self):
        request = parse_command("bitstream", root=self.root, project="alpha", build_dir="b",
                          caller_dir=self.root, dry_run=True)
        self.assertEqual(request.target, "bit")
        self.assertEqual(request.build_root, os.path.join(self.root, "b"))
        self.assertEqual([p.name for p in request.projects], ["alpha"])
        self.assertTrue(request.dry_run)
        self.assertIsNone(request.dcp)
        self.assertEqual(request.sim, ())


class StalePwdTests(RequestCase):
    """Finding 2: the caller folder comes from the real working folder, never PWD."""

    def test_generate_and_clean_ignore_a_stale_pwd(self):
        # A genuine owned workspace under the stale folder: the decoy that a
        # PWD-based clean would empty.
        decoy = os.path.join(self.stale_pwd, "rel", "alpha")
        proc = self.run_make("-f", os.path.join(self.root, "Makefile"), "tcl",
                             "DUTCHMAN_BUILD_DIR=rel", cwd=self.stale_pwd)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(os.path.isfile(os.path.join(decoy, "scripts", "project.tcl")))
        decoy_before = {os.path.relpath(os.path.join(t, f), decoy)
                        for t, _, fs in os.walk(decoy) for f in fs}
        stale_bytes = Path(decoy, "scripts", "project.tcl").read_bytes()

        # From the real caller folder, with PWD still naming the stale one.
        real = os.path.join(self.caller, "rel", "alpha")
        proc = self.make("tcl", "DUTCHMAN_BUILD_DIR=rel")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(os.path.isfile(os.path.join(real, "scripts", "project.tcl")))
        proc = self.make("clean", "DUTCHMAN_BUILD_DIR=rel")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(real, proc.stdout)
        self.assertEqual(sorted(os.listdir(real)), [".dutchman-workspace", ".lock"])
        self.assertNotIn(self.stale_pwd, proc.stdout)

        # The stale folder's workspace is untouched.
        self.assertEqual({os.path.relpath(os.path.join(t, f), decoy)
                          for t, _, fs in os.walk(decoy) for f in fs}, decoy_before)
        self.assertEqual(Path(decoy, "scripts", "project.tcl").read_bytes(), stale_bytes)

    def test_make_C_resolves_from_C_folder_despite_stale_pwd(self):
        proc = self.make_C("tcl", "DUTCHMAN_BUILD_DIR=rel")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(os.path.isdir(os.path.join(self.root, "rel", "alpha")))
        self.assertEqual(os.listdir(self.stale_pwd), [])
        self.assertEqual(os.listdir(self.caller), [])
        argv = self.argv_lines()[-1]
        self.assertEqual(argv[argv.index("--caller-dir") + 1], self.root)

    def test_caller_dir_override(self):
        proc = self.make_C("tcl", "DUTCHMAN_BUILD_DIR=rel", f"DUTCHMAN_CALLER_DIR={self.caller}")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(os.path.isdir(os.path.join(self.caller, "rel", "alpha")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "rel")))


class AttemptFormTests(RequestCase):
    """Finding 4: every present ATTEMPT form is refused before any mutation."""

    def test_make_forms_including_empty(self):
        self.owned_build()
        before = self.snapshot()
        forms = [(("ATTEMPT=",), None), (("ATTEMPT=old",), None),
                 ((), {"ATTEMPT": ""}), ((), {"ATTEMPT": "old"})]
        for runner in (self.make, self.make_C):
            for args, env in forms:
                with self.subTest(runner=runner.__name__, args=args, env=env):
                    proc = runner("clean", *args, env=env)
                    self.assert_unchanged(before, proc, ok=False, needle=MIGRATION)

    def cli(self, *args, environ=None):
        err = io.StringIO()
        old, sys.stderr = sys.stderr, err
        try:
            rc = cli.main(["clean", "--root", self.root, "--search", "prj/*",
                           "--project", "alpha", *args], out=io.StringIO(),
                          environ=environ if environ is not None else {})
        finally:
            sys.stderr = old
        return rc, err.getvalue()

    def test_direct_cli_forms(self):
        self.owned_build()
        before = self.snapshot()
        forms = [((), {"ATTEMPT": ""}), ((), {"ATTEMPT": "old"}),
                 (("--attempt", ""), None), (("--attempt", "old"), None),
                 (("--selector", "ATTEMPT="), None), (("--selector", "ATTEMPT=old"), None),
                 (("--selector", "DCP=x.dcp", "--selector", "ATTEMPT="), None),
                 # An earlier selector error must not mask a later ATTEMPT.
                 (("--selector", "malformed", "--selector", "ATTEMPT=old"), None),
                 (("--selector", "=x", "--selector", "ATTEMPT="), None),
                 (("--selector", "BOGUS=1", "--selector", "ATTEMPT=old"), None),
                 (("--selector", "DCP=", "--selector", "ATTEMPT=old"), None),
                 (("--selector", "GOAL=", "--selector", "ATTEMPT"), None),
                 (("--selector", "SIM=a", "--selector", "SIM=b", "--selector", "ATTEMPT="),
                  None)]
        for args, environ in forms:
            with self.subTest(args=args, environ=environ):
                rc, err = self.cli(*args, environ=environ)
                self.assertEqual(rc, 2)
                self.assertIn(MIGRATION, err)
                self.assertEqual(self.snapshot(), before)

    def test_empty_selector_values_are_refused_not_dropped(self):
        self.owned_build()
        before = self.snapshot()
        for name in ("DCP", "XSA", "GOAL", "SIM", "TEST", "SEED"):
            with self.subTest(name=name):
                rc, err = self.cli("--selector", f"{name}=")
                self.assertEqual(rc, 2)
                self.assertIn(f"{name}= is given without a value", err)
                self.assertEqual(self.snapshot(), before)

    def test_make_still_omits_unset_or_empty_selectors(self):
        proc = self.make("tcl", "DCP=", "GOAL=", "SIM=")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn("--selector", self.argv_lines()[-1])


class DecisionRecheckTests(TempConsumer):
    """Finding 3: execution carries out exactly the decided work, or refuses."""

    def setUp(self):
        super().setUp()
        self.project("prj/a", MINIMAL.replace('"demo"', '"alpha"'))
        self.ws = os.path.join(self.root, "build", "alpha")
        self.assertEqual(cli.main(["tcl", "--root", self.root], out=io.StringIO(),
                                  environ={}), 0)

    def tree(self):
        out = {}
        for top, _, files in os.walk(self.ws):
            for f in files:
                path = os.path.join(top, f)
                out[os.path.relpath(path, self.ws)] = Path(path).read_bytes()
        return out

    def test_clean_refuses_when_output_appears_after_the_decision(self):
        Path(self.ws, "synth").mkdir()
        Path(self.ws, "synth", "synth.dcp").write_bytes(b"synth\n")
        request = parse_command("clean", root=self.root, project="alpha")
        before = {}

        def change():
            Path(self.ws, "late.txt").write_bytes(b"late output")
            before.update(self.tree())

        with before_lock(change), self.assertRaises(DutchmanError) as exc:
            build.build(request, io.StringIO(), {})
        self.assertIn("changed before the lock", str(exc.exception))
        self.assertEqual(self.tree(), before)

    def test_clean_removes_exactly_the_decided_paths(self):
        Path(self.ws, "synth").mkdir()
        Path(self.ws, "synth", "synth.dcp").write_bytes(b"synth\n")
        request = parse_command("clean", root=self.root, project="alpha")
        out = io.StringIO()
        self.assertEqual(build.build(request, out, {}), 0)
        removed = [line.split("removed ", 1)[1] for line in out.getvalue().splitlines()]
        self.assertEqual(removed, [os.path.join(self.ws, name) for name in ("scripts", "synth")])
        self.assertEqual(sorted(os.listdir(self.ws)), [".dutchman-workspace", ".lock"])

    def test_generate_refuses_when_scripts_change_after_the_decision(self):
        scripts = os.path.join(self.ws, "scripts")
        Path(scripts, "project.tcl").write_bytes(b"stale project\n")
        request = parse_command("generate", root=self.root, project="alpha")
        before = {}

        def change():
            Path(scripts, "synth.tcl").write_bytes(b"edited script")
            before.update(self.tree())

        with before_lock(change), self.assertRaises(DutchmanError) as exc:
            build.build(request, io.StringIO(), {})
        self.assertIn("changed before the lock", str(exc.exception))
        self.assertEqual(self.tree(), before)

    def test_generate_writes_exactly_the_decided_scripts(self):
        scripts = os.path.join(self.ws, "scripts")
        Path(scripts, "project.tcl").write_bytes(b"stale project\n")
        request = parse_command("generate", root=self.root, project="alpha")
        out = io.StringIO()
        self.assertEqual(build.build(request, out, {}), 0)
        self.assertIn("(1 changed)", out.getvalue())
        self.assertNotEqual(Path(scripts, "project.tcl").read_bytes(), b"stale project\n")


if __name__ == "__main__":
    unittest.main()
