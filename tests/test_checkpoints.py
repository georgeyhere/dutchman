"""Phase 2F: flat stage paths, separate build roots and DCP= checkpoint inputs.

Each project keeps one active result per stage under build/<project>/; a
second set of results needs a second build root. DCP= replaces one stage's
input for one project, after path safety, part and minimum physical state
checks, and yields provenance for the run record. Fake checkpoints are zips
shaped like Vivado 2026.2's metadata members (2N native evidence); the native
Tcl guard is exercised under tclsh with fake_vivado.tcl.
"""

import hashlib
import io
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from dutchman_core import cli, build
from dutchman_core.vivado import build as vivado_build
from dutchman_core.vivado.dcp import check_input
from dutchman_core.shared.config import load_project
from dutchman_core.build import plan_build
from dutchman_core.shared.errors import ConfigError, DutchmanError
from dutchman_core.vivado.generate import generate
from dutchman_core.vivado.paths import VivadoPaths
from dutchman_core.arguments import parse_command
from helpers import MINIMAL, REPO, TempConsumer, driver_sources, fake_dcp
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
        self.assertEqual([os.path.basename(c) for c in calls], ["hw.tcl", "hw.tcl"])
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
                self.assertIn(f"input:   {want}", proc.stdout)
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
                self.assertIn("origin:  external file", proc.stdout)
                self.assertIn("does not certify local upstream stages", proc.stdout)

    def test_lower_physical_states_are_rejected(self):
        cases = [("phys_opt", "opt", "gamma"), ("route", "opt", "alpha"),
                 ("route", "synth", "gamma"), ("bit", "place", "alpha"),
                 ("bit", "phys_opt", "alpha")]
        for target, state, project in cases:
            with self.subTest(target=target, state=state):
                path = self.dcp(f"{target}-{state}.dcp", stage=state)
                before = self.snapshot()
                proc = self.make(target, f"PROJECT={project}", f"DCP={path}")
                self.assert_unchanged(before, proc, ok=False, needle="needs at least a")
                self.assertIn("Nothing was changed", proc.stderr)

    def test_part_must_match_device_part(self):
        path = self.dcp("z010.dcp", part="xc7z010clg400-1")
        before = self.snapshot()
        proc = self.make("place", f"DCP={path}", "DRYRUN=1")
        self.assert_unchanged(before, proc, ok=False,
                              needle="is for part xc7z010clg400-1, but [device] part is "
                                     "xc7z020clg400-1")
        speed = self.dcp("speed.dcp", part="xc7z020clg400-2")
        proc = self.make("place", f"DCP={speed}", "DRYRUN=1")
        self.assertNotEqual(proc.returncode, 0)
        upper = self.dcp("upper.dcp", part="XC7Z020CLG400-1")
        proc = self.make("place", f"DCP={upper}", "DRYRUN=1")
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_unknown_offline_facts_are_left_to_the_native_check(self):
        for kw, note in (({"design_state": "Physopt postRoute"}, "unrecognised design state"),
                         ({"metadata": False}, "offline metadata incomplete")):
            with self.subTest(kw=kw):
                path = self.dcp("unknown.dcp", **kw)
                proc = self.make("route", f"DCP={path}", "DRYRUN=1")
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn(note, proc.stdout)
                self.assertIn("verified natively when the stage opens the checkpoint", proc.stdout)

    def test_file_that_is_not_a_checkpoint_archive_is_rejected(self):
        path = os.path.join(self.caller, "inputs", "text.dcp")
        os.makedirs(os.path.dirname(path))
        Path(path).write_text("not a zip\n")
        before = self.snapshot()
        proc = self.make("place", f"DCP={path}", "DRYRUN=1")
        self.assert_unchanged(before, proc, ok=False, needle="not a Vivado checkpoint archive")

    def test_phys_opt_dcp_requires_phys_opt_enabled(self):
        path = self.dcp(stage="place")
        before = self.snapshot()
        proc = self.make("phys_opt", "PROJECT=alpha", f"DCP={path}", "DRYRUN=1")
        self.assert_unchanged(before, proc, ok=False, needle="disabled")
        with self.assertRaises(DutchmanError) as exc:
            p = load_project(os.path.join(self.root, "prj", "alpha", "dutchman.toml"))
            check_input(path, p, os.path.join(self.root, "build"), "phys_opt")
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
        self.assertIn("not readable", proc.stderr)
        self.assertEqual(self.vivado_calls(), [])

    def baseline_opt(self):
        """An opt checkpoint inside a marked Dutchman workspace in another root."""
        baseline = os.path.join(self._tmp, "roots", "baseline")
        proc = self.make("tcl", f"DUTCHMAN_BUILD_DIR={baseline}")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return baseline, fake_dcp(os.path.join(baseline, "alpha", "opt", "opt.dcp"), stage="opt")

    def test_provenance_fields(self):
        baseline, opt = self.baseline_opt()
        explore = os.path.join(self._tmp, "roots", "explore")
        request = parse_command("place", root=self.root, search=["prj/*"], project="alpha",
                          build_dir=explore, selectors=[f"DCP={opt}"])
        pv = request.checkpoint.provenance
        digest = hashlib.sha256(Path(opt).read_bytes()).hexdigest()
        # Marker and path shape give only a candidate; without verified producer
        # evidence (2H1) the effective origin stays external.
        self.assertEqual(pv.record(), {
            "origin": "external", "path": opt, "realpath": os.path.realpath(opt),
            "sha256": digest, "size": os.path.getsize(opt),
            "candidate_origin": "dutchman", "candidate_build_root": baseline,
            "candidate_project": "alpha", "candidate_stage": "opt",
            "candidate_status": "unverified", "certifies_local_ancestry": False})
        self.assertEqual(request.checkpoint.min_state, "unplaced")
        self.assertEqual(request.checkpoint.offline_part, "xc7z020clg400-1")
        outside = self.dcp(stage="opt")
        request = parse_command("place", root=self.root, search=["prj/*"], project="alpha",
                          build_dir=explore, selectors=[f"DCP={outside}"])
        pv = request.checkpoint.provenance
        self.assertEqual((pv.origin, pv.candidate_origin, pv.candidate_build_root,
                          pv.candidate_project, pv.candidate_stage, pv.candidate_status),
                         ("external", None, None, None, None, None))
        self.assertFalse(pv.certifies_local_ancestry)
        # A copy of a Dutchman checkpoint outside any workspace is external.
        unmarked = os.path.join(self._tmp, "loose", "alpha", "opt", "opt.dcp")
        fake_dcp(unmarked, stage="opt")
        request = parse_command("place", root=self.root, search=["prj/*"], project="alpha",
                          build_dir=explore, selectors=[f"DCP={unmarked}"])
        self.assertEqual(request.checkpoint.provenance.origin, "external")
        self.assertIsNone(request.checkpoint.provenance.candidate_origin)

    def test_copy_from_another_marked_workspace_is_a_candidate_only(self):
        """A checkpoint copied into another build root's marked workspace records
        a candidate Dutchman origin, an effective external origin and no local
        ancestry certification."""
        other = os.path.join(self._tmp, "roots", "other")
        proc = self.make("tcl", f"DUTCHMAN_BUILD_DIR={other}")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        source = self.dcp("route source.dcp", stage="place")
        copied = os.path.join(other, "alpha", "place", "place.dcp")
        os.makedirs(os.path.dirname(copied))
        shutil.copyfile(source, copied)
        request = parse_command("route", root=self.root, search=["prj/*"], project="alpha",
                          selectors=[f"DCP={copied}"])
        pv = request.checkpoint.provenance
        self.assertEqual(pv.origin, "external")
        self.assertEqual((pv.candidate_origin, pv.candidate_build_root, pv.candidate_project,
                          pv.candidate_stage, pv.candidate_status),
                         ("dutchman", other, "alpha", "place", "unverified"))
        self.assertFalse(pv.certifies_local_ancestry)
        proc = self.make("route", f"DCP={copied}", "DRYRUN=1")
        self.assertIn("origin:  external file", proc.stdout)
        self.assertIn(f"candidate: Dutchman alpha/place in {other} (unverified; needs "
                      "producer evidence)", proc.stdout)

    def test_explicit_place_runs_from_another_root_and_feeds_route(self):
        baseline, opt = self.baseline_opt()
        explore = os.path.join(self._tmp, "roots", "explore")
        snapshot = {str(p): p.read_bytes() for p in Path(baseline).rglob("*") if p.is_file()}
        proc = self.make("place", f"DCP={opt}", f"DUTCHMAN_BUILD_DIR={explore}", "DRYRUN=1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("origin:  external file", proc.stdout)
        self.assertIn(f"candidate: Dutchman alpha/opt in {baseline} (unverified",
                      proc.stdout)
        self.assertEqual(self.vivado_calls(), [])
        proc = self.make("place", f"DCP={opt}", f"DUTCHMAN_BUILD_DIR={explore}",
                         env={"FAKE_TOUCH_ALL": "1"})
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        script = os.path.join(explore, "alpha", "scripts", "dcp", "place.tcl")
        self.assertEqual(len(self.vivado_calls()), 1)
        self.assertEqual(driver_sources(self.vivado_calls()[0]), [script])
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
        proc = self.make("tcl", f"DUTCHMAN_BUILD_DIR={explore}")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        standalone = Path(explore, "alpha", "scripts", "place.tcl").read_text()
        self.assertIn(os.path.join(explore, "alpha", "opt", "opt.dcp"), standalone)
        self.assertNotIn(opt, standalone)
        # A later explicit stage in the same root uses the result locally.
        proc = self.make("route", f"DUTCHMAN_BUILD_DIR={explore}", env={"FAKE_TOUCH_ALL": "1"})
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(driver_sources(self.vivado_calls()[-1]),
                         [os.path.join(explore, "alpha", "scripts", "route.tcl")])

    def environ(self):
        return dict(os.environ, XILINX_VIVADO=self.vendor,
                    FAKE_CALLS=self.calls_file)

    def decided(self, path, stage="place"):
        request = parse_command(stage, root=self.root, search=["prj/*"], project="alpha",
                          selectors=[f"DCP={path}"])
        ops = plan_build(request, self.environ())
        self.assertTrue(all(d.ok for d in ops))
        return request, ops

    def test_dcp_changed_after_the_decision_is_refused_before_the_lock(self):
        path = self.dcp(stage="opt")
        request, ops = self.decided(path)
        fake_dcp(path, stage="route")  # same name, new content
        with self.assertRaises(DutchmanError) as exc:
            build.execute_build(request, ops, io.StringIO(), self.environ())
        self.assertIn("changed before the lock", str(exc.exception))
        fake_dcp(path, part="xc7z010clg400-1")
        with self.assertRaises(DutchmanError) as exc:
            build.execute_build(request, ops, io.StringIO(), self.environ())
        self.assertIn("refused before the lock", str(exc.exception))
        self.assertEqual(self.vivado_calls(), [])
        self.assertFalse(os.path.exists(self.build("alpha")))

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
                self.assert_unchanged(before, proc, ok=False, needle="(a hard link)")
                self.assertIn(log, proc.stderr)
        self.assertEqual(Path(log).read_bytes(), b"previous console\n")
        self.assertEqual(Path(alias).read_bytes(), b"previous console\n")
        # A link made after the op is refused too, before any launch.
        os.unlink(alias)
        path = self.dcp("late.dcp", stage="opt")
        request, ops = self.decided(path)
        os.unlink(log)
        os.link(path, log)
        with self.assertRaises(DutchmanError) as exc:
            build.execute_build(request, ops, io.StringIO(), self.environ())
        self.assertIn("(a hard link)", str(exc.exception))
        self.assertEqual(self.vivado_calls(), [])
        # An unrelated hard link outside the workspace is accepted.
        outside = os.path.join(self.caller, "inputs", "second name.dcp")
        os.link(path, outside)
        os.unlink(log)
        proc = self.make("place", f"DCP={outside}", "DRYRUN=1")
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def owned_with_sentinels(self):
        self.owned_build()  # leaves build/alpha/opt/opt.dcp
        placed = Path(self.build("alpha"), "place", "place.dcp")
        placed.parent.mkdir()
        placed.write_bytes(b"old placement\n")
        return placed

    def patch_execution_generator(self, replacement):
        # Planning also generates scripts. Inject the race only during execution.
        run_stages = vivado_build.run_stages

        def run_with_swap(*args, **kwargs):
            with mock.patch.object(vivado_build, "generate", replacement):
                return run_stages(*args, **kwargs)

        return mock.patch.object(vivado_build, "run_stages", run_with_swap)

    def test_dcp_swapped_after_the_locked_check_is_refused_before_launch(self):
        real_recheck, real_generate = build._recheck, vivado_build.generate
        placed = self.owned_with_sentinels()
        for name in ("_recheck", "generate"):
            with self.subTest(swapped_during=name):
                path = self.dcp(f"swap {name}.dcp", stage="opt")
                request, ops = self.decided(path)

                def swap_then(real):
                    def wrapper(*a, **kw):
                        res = real(*a, **kw)
                        fake_dcp(path, stage="route")  # new content, same name
                        return res
                    return wrapper
                target = swap_then(real_recheck if name == "_recheck" else real_generate)
                patch = (
                    mock.patch.object(build, name, target)
                    if name == "_recheck"
                    else self.patch_execution_generator(target)
                )
                with patch:
                    with self.assertRaises(DutchmanError) as exc:
                        build.execute_build(request, ops, io.StringIO(), self.environ())
                when = ("after the locked check" if name == "_recheck"
                        else "before the stage started")
                self.assertIn(f"changed {when}", str(exc.exception))
                self.assertIn("nothing was run", str(exc.exception))
                self.assertEqual(self.vivado_calls(), [])
                self.assertEqual(placed.read_bytes(), b"old placement\n")
                self.assertFalse(os.path.exists(os.path.join(self.build("alpha"), "logs")))

    def test_dcp_swap_during_generate_on_new_workspace_rolls_back_and_leaves_no_scripts(self):
        path = self.dcp("swap new.dcp", stage="opt")
        request, ops = self.decided(path)
        self.assertFalse(os.path.exists(self.build("alpha")))
        real_generate = vivado_build.generate

        def swap_during_generate(*a, **kw):
            sc = real_generate(*a, **kw)
            fake_dcp(path, stage="route")
            return sc

        with self.patch_execution_generator(swap_during_generate):
            with self.assertRaises(DutchmanError) as exc:
                build.execute_build(request, ops, io.StringIO(), self.environ())
        self.assertIn("changed before the stage started", str(exc.exception))
        self.assertFalse(os.path.exists(self.build("alpha")))

    def test_dcp_run_leaves_standalone_scripts_untouched(self):
        self.owned_build()
        project_tcl = Path(self.build("alpha"), "scripts", "project.tcl")
        project_tcl.parent.mkdir(parents=True, exist_ok=True)
        project_tcl.write_text("# standalone sentinel\n", encoding="utf-8")
        path = self.dcp("external.dcp", stage="opt")
        request, ops = self.decided(path)
        build.execute_build(request, ops, io.StringIO(), self.environ())
        self.assertEqual(project_tcl.read_text(encoding="utf-8"), "# standalone sentinel\n")
        self.assertTrue(Path(self.build("alpha"), "scripts", "dcp", "place.tcl").is_file())

    def test_first_use_refusal_under_the_lock_leaves_no_workspace(self):
        path = self.dcp(stage="opt")
        request, ops = self.decided(path)
        self.assertFalse(os.path.exists(os.path.join(self.root, "build")))
        real_writer = build.workspace_writer
        created = []

        def swap_while_waiting(*a, **kw):
            gen = real_writer(*a, **kw)

            class Wrapped:
                def __enter__(self):
                    ws = gen.__enter__()
                    created.append(os.path.isfile(os.path.join(ws.root, ".dutchman-workspace")))
                    fake_dcp(path, part="xc7z010clg400-1")  # changed while waiting
                    return ws

                def __exit__(self, *exc):
                    return gen.__exit__(*exc)
            return Wrapped()
        with mock.patch.object(build, "workspace_writer", swap_while_waiting):
            with self.assertRaises(DutchmanError) as exc:
                build.execute_build(request, ops, io.StringIO(), self.environ())
        self.assertIn("Refused under the lock", str(exc.exception))
        self.assertEqual(created, [True])  # the writer had created and marked it
        self.assertFalse(os.path.exists(self.build("alpha")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "build")))
        self.assertEqual(self.vivado_calls(), [])
        # An offline refusal never creates the workspace either.
        proc = self.make("place", f"DCP={path}")
        self.assertNotEqual(proc.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.root, "build")))

    def test_check_reports_checkpoint_facts(self):
        path = self.dcp(stage="place")
        before = self.snapshot()
        proc = self.make("check", "GOAL=route", f"DCP={path}")
        self.assert_unchanged(before, proc, ok=True, needle="external origin, sha256")
        self.assertIn("needs part xc7z020clg400-1 and at least a placed checkpoint", proc.stdout)
        self.assertIn("offline metadata: part xc7z020clg400-1, state placed", proc.stdout)


@unittest.skipUnless(TCLSH, "tclsh not installed")
class NativeGuardTests(TempConsumer):
    """The guard in a DCP= script, run under tclsh with fake_vivado.tcl."""

    def setUp(self):
        super().setUp()
        self.p = load_project(self.project(config=MINIMAL + PHYS_OPT_ON))
        self.layout = VivadoPaths(os.path.join(self.root, "build"), self.p)

    def run_guard(self, stage, dcp_stage, part="xc7z020clg400-1", placed="0", routed="0"):
        dcp = fake_dcp(os.path.join(self.root, "in put", f"{dcp_stage}.dcp"), stage=dcp_stage)
        checkpoint = check_input(dcp, self.p, os.path.join(self.root, "build"), stage)
        sc = generate(self.layout, stage, checkpoint)
        self.assertEqual(sc.path, self.layout.script(stage, external=True))
        self.assertEqual(sc.inputs, (dcp,))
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
