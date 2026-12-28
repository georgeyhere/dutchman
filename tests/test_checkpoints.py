"""Checkpoint path safety and Vivado-native validation under tclsh."""

import io
import os
import shutil
import subprocess
import unittest
from pathlib import Path

from dutchman import cli, build

from dutchman.vivado.generate import check_input
from dutchman.shared.config import load_project
from dutchman.shared.errors import ConfigError, DutchmanError
from dutchman.vivado.generate import generate
from dutchman.vivado.paths import VivadoPaths
from dutchman.arguments import parse_command
from helpers import MINIMAL, REPO, TempConsumer, script_stages, fake_dcp
from test_requests import RequestCase

TCLSH = shutil.which("tclsh")
HARNESS = os.path.join(REPO, "tests", "fake_vivado.tcl")
PHYS_OPT_ON = "\n[phys_opt]\nenabled = true\n"


class ObsoleteConfigTests(TempConsumer):
    def test_attempt_tables_fail_with_migration_guidance(self):
        for extra in ('\n[attempts.edh]\nplace = "Explore"\n', '\n[build]\nattempt = "edh"\n',
                      '\nattempt = "edh"\n'):
            with self.subTest(extra=extra):
                cfg = self.project(config=(extra + MINIMAL) if extra.startswith("\nattempt")
                                   else MINIMAL + extra)
                with self.assertRaises(ConfigError) as exc:
                    load_project(cfg, operation="hw")
                text = str(exc.exception)
                self.assertIn("is obsolete", text)
                self.assertIn("one active result per stage", text)
                self.assertIn("DUTCHMAN_BUILD_DIR", text)
                self.assertIn("DCP=", text)

    def test_list_surfaces_obsolete_keys(self):
        self.project(config=MINIMAL + '\n[attempts.edh]\nplace = "Explore"\n')
        out = io.StringIO()
        self.assertEqual(cli.main(["list", "--root", self.root, "--search", "prj/*"], out=out), 0)
        self.assertIn("attempts: is obsolete", out.getvalue())


class FlatLayoutTests(RequestCase):
    def roots(self):
        return (os.path.join(self._tmp, "roots", "baseline"),
                os.path.join(self._tmp, "roots", "explore"))

    def test_separate_build_roots_hold_independent_outputs(self):
        baseline, explore = self.roots()
        proc = self.make("hw", f"DUTCHMAN_BUILD_DIR={baseline}", env={"FAKE_TOUCH_ALL": "1"})
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        placed = Path(baseline, "alpha", "place", "place.dcp")
        placed.write_bytes(b"baseline placement\n")
        before = sorted(str(p) for p in Path(baseline).rglob("*"))
        proc = self.make("hw", f"DUTCHMAN_BUILD_DIR={explore}", env={"FAKE_TOUCH_ALL": "1"})
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        for root in (baseline, explore):
            for rel in ("place/place.dcp", "route/route.dcp", "bit/top.bit"):
                self.assertTrue(os.path.isfile(os.path.join(root, "alpha", rel)), (root, rel))
            self.assertFalse(os.path.exists(os.path.join(root, "alpha", "attempts")))
        calls = self.vivado_calls()
        self.assertEqual([c.split(os.sep + "alpha" + os.sep)[0] for c in calls], [baseline, explore])
        self.assertEqual([os.path.basename(c) for c in calls], ["build.tcl", "build.tcl"])
        proc = self.make("clean", f"DUTCHMAN_BUILD_DIR={explore}")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertFalse(os.path.exists(os.path.join(explore, "alpha", "place")))
        self.assertEqual(sorted(str(p) for p in Path(baseline).rglob("*")), before)
        self.assertEqual(placed.read_bytes(), b"baseline placement\n")

    def test_route_reads_the_enabled_predecessor(self):
        self.project("gamma", extra=PHYS_OPT_ON)
        for project, stage in (("alpha", "place"), ("gamma", "phys_opt")):
            with self.subTest(project=project):
                proc = self.make("route", f"PROJECT={project}", "DRYRUN=1")
                want = os.path.join(self.build(project), stage, f"{stage}.dcp")
                self.assertIn(f"route needs {want}", proc.stdout)
        proc = self.make("hw", "PROJECT=gamma", "DRYRUN=1")
        self.assertIn("RUN      phys_opt", proc.stdout)
        self.assertIn(f"input:   {os.path.join(self.build('gamma'), 'phys_opt', 'phys_opt.dcp')}",
                      proc.stdout)


class DcpInputTests(RequestCase):
    def setUp(self):
        super().setUp()
        self.project("gamma", extra=PHYS_OPT_ON)

    def dcp(self, name="input.dcp", **kw):
        return fake_dcp(os.path.join(self.caller, "inputs", name), **kw)

    def test_each_stage_accepts_its_minimum_state_and_above(self):
        cases = [("opt", "synth", "alpha"), ("opt", "opt", "alpha"), ("place", "opt", "alpha"),
                 ("place", "route", "alpha"), ("phys_opt", "place", "gamma"),
                 ("phys_opt", "route", "gamma"), ("route", "place", "alpha"),
                 ("route", "phys_opt", "gamma"), ("route", "route", "alpha"),
                 ("bit", "route", "alpha")]
        before = None
        for target, state, project in cases:
            with self.subTest(target=target, state=state):
                path = self.dcp(f"{target}-{state}.dcp", stage=state)
                before = self.snapshot()
                proc = self.make(target, f"PROJECT={project}", f"DCP={path}", "DRYRUN=1")
                self.assert_unchanged(before, proc, ok=True, needle=f"input:   {path}")
                self.assertIn("external, read-only", proc.stdout)

    def test_dry_run_defers_content_checks_to_vivado(self):
        path = self.dcp()
        Path(path).write_bytes(b"opaque checkpoint")
        before = self.snapshot()
        proc = self.make("place",f"DCP={path}","DRYRUN=1")
        self.assert_unchanged(before, proc, ok=True)
        self.assertNotIn("sha256",proc.stdout)

    def test_phys_opt_dcp_requires_phys_opt_enabled(self):
        path = self.dcp(stage="place")
        before = self.snapshot()
        proc = self.make("phys_opt", "PROJECT=alpha", f"DCP={path}", "DRYRUN=1")
        self.assert_unchanged(before, proc, ok=False, needle="disabled")
        with self.assertRaises(DutchmanError) as exc:
            p = load_project(os.path.join(self.root, "prj", "alpha", "dutchman.toml"))
            check_input(path, VivadoPaths(os.path.join(self.root, "build"),p), "phys_opt")
        self.assertIn("requires [phys_opt] enabled = true", str(exc.exception))

    def test_dcp_inside_the_selected_workspace_is_rejected(self):
        self.owned_build()  # leaves build/alpha/opt/opt.dcp
        own = os.path.join(self.build("alpha"), "opt", "opt.dcp")
        fake_dcp(own, stage="opt")
        link = os.path.join(self.caller, "inputs", "alias.dcp")
        os.makedirs(os.path.dirname(link))
        os.symlink(own, link)
        before = self.snapshot()
        for path in (own, link):
            with self.subTest(path=path):
                proc = self.make("place", f"DCP={path}", "DRYRUN=1")
                self.assert_unchanged(before, proc, ok=False, needle="own workspace")

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root reads anything")
    def test_unreadable_dcp_is_rejected(self):
        path = self.dcp(stage="opt")
        os.chmod(path, 0)
        self.addCleanup(os.chmod, path, 0o644)
        proc = self.make("place", f"DCP={path}", "DRYRUN=1")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("not a readable", proc.stderr)
        self.assertEqual(self.vivado_calls(), [])

    def baseline_opt(self):
        """An opt checkpoint inside a marked Dutchman workspace in another root."""
        baseline = os.path.join(self._tmp, "roots", "baseline")
        proc = self.make("generate", f"DUTCHMAN_BUILD_DIR={baseline}")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return baseline, fake_dcp(os.path.join(baseline, "alpha", "opt", "opt.dcp"), stage="opt")

    def test_explicit_place_runs_from_another_root_and_feeds_route(self):
        baseline, opt = self.baseline_opt()
        explore = os.path.join(self._tmp, "roots", "explore")
        snapshot = {str(p): p.read_bytes() for p in Path(baseline).rglob("*") if p.is_file()}
        proc = self.make("place", f"DCP={opt}", f"DUTCHMAN_BUILD_DIR={explore}", "DRYRUN=1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.vivado_calls(), [])
        proc = self.make("place", f"DCP={opt}", f"DUTCHMAN_BUILD_DIR={explore}",
                         env={"FAKE_TOUCH_ALL": "1"})
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        script = os.path.join(explore, "alpha", "scripts", "build.tcl")
        self.assertEqual(len(self.vivado_calls()), 1)
        self.assertEqual(script_stages(self.vivado_calls()[0]), ["place"])
        text = Path(script).read_text()
        self.assertIn(f"open_checkpoint {{{opt}}}" if " " in opt else f"open_checkpoint {opt}",
                      text)
        self.assertIn("get_property PART [current_design]", text)
        self.assertNotIn("dutchman_chain", text)
        # The DCP= run writes only scripts/dcp/place.tcl, leaving standalone scripts untouched.
        self.assertFalse(Path(explore, "alpha", "scripts", "place.tcl").exists())
        self.assertEqual({str(p): p.read_bytes() for p in Path(baseline).rglob("*")
                          if p.is_file()}, snapshot)
        # Generating standalone scripts keeps the local predecessor, not DCP=.
        proc = self.make("generate", f"DUTCHMAN_BUILD_DIR={explore}")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        standalone = Path(explore, "alpha", "scripts", "build.tcl").read_text()
        self.assertIn(os.path.join(explore, "alpha", "opt", "opt.dcp"), standalone)
        self.assertNotIn(opt, standalone)
        # A later explicit stage in the same root uses the result locally.
        proc = self.make("route", f"DUTCHMAN_BUILD_DIR={explore}", env={"FAKE_TOUCH_ALL": "1"})
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(script_stages(self.vivado_calls()[-1]),
                         ["route"])

    def environ(self):
        return dict(os.environ, PATH=self.vendor + "/bin:" + os.defpath,
                    FAKE_CALLS=self.calls_file)

    def decided(self, path, stage="place"):
        request = parse_command(stage, root=self.root, search=["prj/*"], project="alpha",
                          selectors=[f"DCP={path}"])
        return request

    def test_hard_link_into_the_workspace_is_refused(self):
        """A DCP= hard-linked to a file the run would truncate (the stage's
        console log) is refused before any tool launch; both names keep their bytes."""
        self.owned_build()
        log = os.path.join(self.build("alpha"), "logs", "place.log.stdout")
        os.makedirs(os.path.dirname(log))
        Path(log).write_bytes(b"previous console\n")
        alias = os.path.join(self.caller, "inputs", "alias.dcp")
        os.makedirs(os.path.dirname(alias))
        os.link(log, alias)
        before = self.snapshot()
        for args in (("DRYRUN=1",), ()):
            with self.subTest(args=args):
                proc = self.make("place", f"DCP={alias}", *args)
                self.assert_unchanged(before, proc, ok=False, needle="hard link")
                self.assertIn(log, proc.stderr)
        self.assertEqual(Path(log).read_bytes(), b"previous console\n")
        self.assertEqual(Path(alias).read_bytes(), b"previous console\n")
        # A link made after the op is refused too, before any launch.
        os.unlink(alias)
        path = self.dcp("late.dcp", stage="opt")
        request = self.decided(path)
        os.unlink(log)
        os.link(path, log)
        with self.assertRaises(DutchmanError) as exc:
            build.build(request, io.StringIO(), self.environ())
        self.assertIn("hard link", str(exc.exception))
        self.assertEqual(self.vivado_calls(), [])
        # An unrelated hard link outside the workspace is accepted.
        outside = os.path.join(self.caller, "inputs", "second name.dcp")
        os.link(path, outside)
        os.unlink(log)
        proc = self.make("place", f"DCP={outside}", "DRYRUN=1")
        self.assertEqual(proc.returncode, 0, proc.stderr)

@unittest.skipUnless(TCLSH, "tclsh not installed")
class NativeGuardTests(TempConsumer):
    """The guard in a DCP= script, run under tclsh with fake_vivado.tcl."""

    def setUp(self):
        super().setUp()
        self.p = load_project(self.project(config=MINIMAL + PHYS_OPT_ON))
        self.layout = VivadoPaths(os.path.join(self.root, "build"), self.p)

    def run_guard(self, stage, dcp_stage, part="xc7z020clg400-1", placed="0", routed="0"):
        dcp = fake_dcp(os.path.join(self.root, "in put", f"{dcp_stage}.dcp"), stage=dcp_stage)
        sc = generate(self.layout, (stage,), dcp)
        self.assertEqual(sc.path, self.layout.script)
        self.assertEqual(sc.stages[0].inputs, (dcp,))
        os.makedirs(os.path.dirname(sc.path), exist_ok=True)
        Path(sc.path).write_text(sc.text)
        env = dict(os.environ, FAKE_DCP_PART=part, FAKE_DCP_PLACED=placed, FAKE_DCP_ROUTED=routed)
        proc = subprocess.run([TCLSH, HARNESS, sc.path, "", ""], capture_output=True, text=True,
                              env=env)
        return proc, dcp

    def test_matching_checkpoints_run_their_stage(self):
        for stage, dcp_stage, placed, routed, cmd in (
                ("opt", "synth", "0", "0", "opt_design"),
                ("place", "opt", "0", "0", "place_design"),
                ("phys_opt", "place", "1", "0", "phys_opt_design"),
                ("route", "phys_opt", "1", "0", "route_design"),
                ("bitstream", "route", "1", "1", "write_bitstream")):
            with self.subTest(stage=stage):
                proc, dcp = self.run_guard(stage, dcp_stage, placed=placed, routed=routed)
                self.assertEqual(proc.returncode, 0, proc.stdout)
                lines = proc.stdout.splitlines()
                first_open = next(line for line in lines if "open_checkpoint" in line)
                self.assertIn(dcp, first_open)
                self.assertNotIn("-part", first_open)
                self.assertTrue(any(cmd in line for line in lines), lines)

    def test_mismatches_stop_before_the_stage_command(self):
        for stage, dcp_stage, kw, message, cmd in (
                ("place", "opt", {"part": "xc7z010clg400-1"}, "is for part xc7z010clg400-1",
                 "place_design"),
                ("route", "place", {"placed": "0", "routed": "1"}, "not fully placed",
                 "route_design"),
                ("bitstream", "route", {"placed": "1", "routed": "0"}, "not fully routed",
                 "write_bitstream")):
            with self.subTest(stage=stage):
                proc, _ = self.run_guard(stage, dcp_stage, **kw)
                self.assertEqual(proc.returncode, 1, proc.stdout)
                self.assertIn(message, proc.stdout)
                self.assertNotIn(cmd, proc.stdout)
                self.assertNotIn("write_checkpoint", proc.stdout)


if __name__ == "__main__":
    unittest.main()
