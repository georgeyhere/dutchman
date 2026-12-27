"""Dry runs, execution parity and changes between validation and locking."""

import dataclasses
import io
import os
from pathlib import Path
from unittest import mock

from dutchman import cli, build
from dutchman.vivado import build as vivado_build
from dutchman.shared.config import load_project
from dutchman.shared.errors import DutchmanError
from dutchman.vivado.generate import generate
from dutchman.vivado.stages import stages_for
from dutchman.vivado.paths import VivadoPaths
from dutchman.arguments import parse_command
from helpers import driver_sources, fake_dcp, record_chain
from test_requests import PER_STAGE, RequestCase, before_lock


class BuildCase(RequestCase):
    def setUp(self):
        super().setUp()
        self.project("gamma", extra=PER_STAGE)

    def request(self, command, project="alpha", selectors=(), build_dir=""):
        return parse_command(
            command,
            root=self.root,
            search=["prj/*"],
            project=project,
            selectors=list(selectors),
            build_dir=build_dir,
        )

    def environ(self, **extra):
        return dict(os.environ, XILINX_VIVADO=self.vendor, FAKE_CALLS=self.calls_file, **extra)

    def layout(self, project="alpha"):
        manifest = os.path.join(self.root, "prj", project, "dutchman.toml")
        return VivadoPaths(os.path.join(self.root, "build"), load_project(manifest))

    def preview(self, request):
        out = io.StringIO()
        build.build(dataclasses.replace(request, dry_run=True), out, self.environ())
        return out.getvalue()

    def previewed_runs(self, request):
        return [
            line.split()[1]
            for line in self.preview(request).splitlines()
            if line.strip().startswith("RUN ")
        ]

    def refusal(self, target):
        with self.assertRaises(DutchmanError) as exc:
            self.preview(self.request(target))
        return str(exc.exception)


class ProjectChecks(BuildCase):
    def test_later_refusal_leaves_first_project_untouched(self):
        self.owned_build("alpha")
        self.write("build/beta/foreign.txt", "unowned")
        before = self.snapshot()
        for target in ("clean", "hw", "generate"):
            with self.subTest(target=target):
                proc = self.make(target, "PROJECT=all")
                self.assert_unchanged(before, proc, ok=False, needle="does not own it")

    def test_unreadable_script_is_refused_during_preview(self):
        self.owned_build("beta")
        Path(self.build("beta"), "scripts", "place.tcl").write_bytes(b"\xff")
        before = self.snapshot()
        proc = self.make("generate", "PROJECT=beta", "DRYRUN=1")
        self.assert_unchanged(before, proc, ok=False, needle="Cannot compare generated file")


class GenerationTests(BuildCase):
    def test_hw_generates_each_stage_script_once(self):
        stages = stages_for(self.layout().project)
        with mock.patch.object(vivado_build, "generate", wraps=generate) as counted:
            self.assertEqual(self.previewed_runs(self.request("hw")), stages)
        self.assertEqual([call.args[1] for call in counted.call_args_list], stages)

    def test_explicit_stage_generates_only_its_own_script(self):
        self.owned_build()
        with mock.patch.object(vivado_build, "generate", wraps=generate) as counted:
            self.assertEqual(self.previewed_runs(self.request("place")), ["place"])
        self.assertEqual([call.args[1] for call in counted.call_args_list], ["place"])


class ParityTests(BuildCase):
    def scripts(self, project):
        return os.path.join(self.build(project), "scripts")

    def test_single_session_preview_matches_execution(self):
        request = self.request("hw")
        previewed = self.previewed_runs(request)
        self.assertEqual(build.build(request, io.StringIO(), self.environ(FAKE_TOUCH_ALL="1")), 0)
        calls = self.vivado_calls()
        self.assertEqual(len(calls), 1)
        self.assertEqual(os.path.basename(calls[0]), "hw.tcl")
        self.assertEqual(
            driver_sources(calls[0]),
            [os.path.join(self.scripts("alpha"), f"{st}.tcl") for st in previewed],
        )

    def test_per_stage_preview_matches_execution(self):
        request = self.request("hw", project="gamma")
        previewed = self.previewed_runs(request)
        self.assertEqual(build.build(request, io.StringIO(), self.environ(FAKE_TOUCH_ALL="1")), 0)
        calls = self.vivado_calls()
        self.assertEqual([os.path.basename(c)[: -len(".tcl")] for c in calls], previewed)
        self.assertEqual(
            [driver_sources(c) for c in calls],
            [[os.path.join(self.scripts("gamma"), f"{st}.tcl")] for st in previewed],
        )

    def test_explicit_stage_is_never_part_of_a_shared_session(self):
        self.owned_build()
        request = self.request("place")  # alpha runs hw in one session
        self.assertEqual(self.previewed_runs(request), ["place"])
        self.assertEqual(build.build(request, io.StringIO(), self.environ(FAKE_TOUCH_ALL="1")), 0)
        self.assertEqual(
            [driver_sources(c) for c in self.vivado_calls()],
            [[os.path.join(self.scripts("alpha"), "place.tcl")]],
        )


class PredecessorTests(BuildCase):
    def test_missing_predecessor_names_the_repair(self):
        opt = os.path.join(self.build("alpha"), "opt", "opt.dcp")
        self.assertIn(
            f"alpha: place needs {opt}, which does not exist. Run make opt PROJECT=alpha first.",
            self.refusal("place"),
        )

    def test_missing_predecessor_explains_its_record(self):
        record_chain(self.layout(), "opt")
        os.remove(self.layout().checkpoint("opt"))
        error = self.refusal("place")
        self.assertIn(" Its record says ", error)
        self.assertTrue(error.endswith(" Run make opt PROJECT=alpha first."))

    def test_unrecorded_predecessor_is_not_current(self):
        record_chain(self.layout(), "synth")
        opt = Path(self.layout().checkpoint("opt"))
        opt.parent.mkdir()
        opt.write_bytes(b"made by hand")
        error = self.refusal("place")
        self.assertIn("alpha: place needs a current opt result, but ", error)
        self.assertTrue(error.endswith("Run make opt PROJECT=alpha first."))

    def test_current_predecessor_is_recorded_as_upstream(self):
        ids = record_chain(self.layout(), "opt")
        self.assertIn(f"opt run {ids['opt']} (current)", self.preview(self.request("place")))

    def test_hw_reads_inputs_its_earlier_stages_produce(self):
        self.assertNotIn("uses:", self.preview(self.request("hw")))


class RefusedWorkspaceTests(BuildCase):
    def setUp(self):
        super().setUp()
        self.write("build/alpha/notes.txt", "foreign\n")

    def test_hardware_preview_stops_at_workspace_refusal(self):
        with mock.patch.object(vivado_build, "check_inputs") as check:
            self.assertIn("does not own it", self.refusal("hw"))
            check.assert_not_called()

    def test_explicit_stage_does_not_read_records_through_a_refusal(self):
        with mock.patch.object(vivado_build, "stage_status") as status:
            self.assertIn("does not own it", self.refusal("place"))
            status.assert_not_called()

    def test_scripts_and_clean_are_blocked_without_listing_outputs(self):
        for target in ("generate", "clean"):
            with self.subTest(target=target):
                out = io.StringIO()
                request = dataclasses.replace(self.request(target), dry_run=True)
                with self.assertRaisesRegex(DutchmanError, "does not own it"):
                    build.build(request, out, self.environ())
                self.assertNotIn("output:", out.getvalue())
                self.assertNotIn("remove:", out.getvalue())

    def test_execution_is_refused_before_any_change(self):
        before = self.snapshot()
        for command in ("hw", "place", "generate", "clean"):
            with self.subTest(command=command):
                with self.assertRaises(DutchmanError) as exc:
                    cli._run(_args(self, command), io.StringIO(), self.environ())
                self.assertIn("Nothing was changed.", str(exc.exception))
                self.assertIn("does not own it", str(exc.exception))
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(self.vivado_calls(), [])


def _args(case, command):
    return cli._parser().parse_args(
        [command, "--root", case.root, "--search", "prj/*", "--project", "alpha"]
    )


class LockTests(BuildCase):
    def test_supplied_checkpoint_replaces_the_local_predecessor(self):
        path = fake_dcp(os.path.join(self.caller, "inputs", "opt.dcp"), stage="opt")
        preview = self.preview(self.request("place", selectors=[f"DCP={path}"]))
        self.assertIn(f"input:   {path}", preview)
        self.assertNotIn("uses:", preview)
        self.assertIn("origin:  external file", preview)
        self.assertIn("unchecked:", preview)

    def test_checkpoint_replaced_while_waiting_for_the_lock_is_refused(self):
        path = fake_dcp(os.path.join(self.caller, "inputs", "opt.dcp"), stage="opt")
        command = self.request("place", selectors=[f"DCP={path}"])
        with before_lock(lambda: fake_dcp(path, stage="route")):
            with self.assertRaisesRegex(DutchmanError, "changed under the lock"):
                build.build(command, io.StringIO(), self.environ())
        self.assertEqual(self.vivado_calls(), [])
        self.assertFalse(os.path.exists(self.build("alpha")))

    def test_new_successful_predecessor_under_lock_is_refused(self):
        self.owned_build()
        command = self.request("place")
        with before_lock(lambda: record_chain(self.layout(), "opt")):
            with self.assertRaisesRegex(DutchmanError, "Vivado inputs changed"):
                build.build(command, io.StringIO(), self.environ())
        self.assertEqual(self.vivado_calls(), [])

    def test_other_tool_installation_under_lock_is_refused(self):
        import shutil

        env = self.environ()
        other = os.path.join(self.root, "other-installation")
        for directory in ("bin", "data"):
            shutil.copytree(os.path.join(self.vendor, directory), os.path.join(other, directory))
        with before_lock(lambda: env.update(XILINX_VIVADO=other)):
            with self.assertRaisesRegex(DutchmanError, "Vivado inputs changed"):
                build.build(self.request("hw"), io.StringIO(), env)
        self.assertFalse(os.path.exists(self.build("alpha")))
        self.assertEqual(self.vivado_calls(), [])
