"""BuildStep resolution and its execution contract (F10).

plan_project() builds clean, script and hardware ops separately. These
tests check that a preview and its execution consume the same ops in both
session modes, that each requested stage script is generated once per
resolution, and that missing predecessors, refused workspaces and a supplied
checkpoint changed while waiting for the lock all block or refuse with their
existing messages and launch no tool.
"""

import dataclasses
import io
import os
from pathlib import Path
from unittest import mock

from dutchman_core import cli, build
from dutchman_core.vivado import build as vivado_build
from dutchman_core.shared.config import load_project
from dutchman_core.shared.errors import DutchmanError
from dutchman_core.vivado.generate import generate
from dutchman_core.vivado.stages import stages_for
from dutchman_core.vivado.paths import VivadoPaths
from dutchman_core.arguments import parse_command
from helpers import driver_sources, fake_dcp, record_chain
from test_requests import PER_STAGE, RequestCase


class OpsCase(RequestCase):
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

    def previewed_runs(self, request, resolved):
        out = io.StringIO()
        build.show_plan(request, resolved, out)
        return [
            line.split()[1]
            for line in out.getvalue().splitlines()
            if line.strip().startswith("RUN ")
        ]


class GenerationTests(OpsCase):
    def test_hw_generates_each_stage_script_once(self):
        stages = stages_for(self.layout().project)
        with (
            mock.patch.object(vivado_build, "generate", wraps=generate) as counted,
            mock.patch.object(vivado_build, "generate_all", side_effect=AssertionError("generate_all")),
        ):
            resolved = build.plan_build(self.request("hw"), self.environ())
        self.assertEqual([op.result for op in resolved], stages)
        self.assertEqual([c.args[1] for c in counted.call_args_list], stages)

    def test_explicit_stage_generates_only_its_own_script(self):
        with mock.patch.object(vivado_build, "generate", wraps=generate) as counted:
            resolved = build.plan_build(self.request("place"), self.environ())
        self.assertEqual([op.result for op in resolved], ["place"])
        self.assertEqual([c.args[1] for c in counted.call_args_list], ["place"])


class ParityTests(OpsCase):
    def scripts(self, project):
        return os.path.join(self.build(project), "scripts")

    def test_single_session_preview_matches_execution(self):
        request = self.request("hw")
        resolved = build.plan_build(request, self.environ())
        previewed = self.previewed_runs(request, resolved)
        self.assertTrue(all(op.session for op in resolved))
        self.assertEqual(
            build.execute_build(request, resolved, io.StringIO(), self.environ(FAKE_TOUCH_ALL="1")), 0
        )
        calls = self.vivado_calls()
        self.assertEqual(len(calls), 1)
        self.assertEqual(os.path.basename(calls[0]), "hw.tcl")
        self.assertEqual(
            driver_sources(calls[0]),
            [os.path.join(self.scripts("alpha"), f"{st}.tcl") for st in previewed],
        )

    def test_per_stage_preview_matches_execution(self):
        request = self.request("hw", project="gamma")
        resolved = build.plan_build(request, self.environ())
        previewed = self.previewed_runs(request, resolved)
        self.assertTrue(all(op.session is None for op in resolved))
        self.assertEqual(
            build.execute_build(request, resolved, io.StringIO(), self.environ(FAKE_TOUCH_ALL="1")), 0
        )
        calls = self.vivado_calls()
        self.assertEqual([os.path.basename(c)[: -len(".tcl")] for c in calls], previewed)
        self.assertEqual(
            [driver_sources(c) for c in calls],
            [[os.path.join(self.scripts("gamma"), f"{st}.tcl")] for st in previewed],
        )

    def test_explicit_stage_is_never_part_of_a_shared_session(self):
        self.owned_build()
        request = self.request("place")  # alpha runs hw in one session
        resolved = build.plan_build(request, self.environ())
        self.assertEqual([(op.result, op.session) for op in resolved], [("place", None)])
        self.assertEqual(self.previewed_runs(request, resolved), ["place"])
        self.assertEqual(
            build.execute_build(request, resolved, io.StringIO(), self.environ(FAKE_TOUCH_ALL="1")), 0
        )
        self.assertEqual(
            [driver_sources(c) for c in self.vivado_calls()],
            [[os.path.join(self.scripts("alpha"), "place.tcl")]],
        )


class PredecessorTests(OpsCase):
    def test_missing_predecessor_names_the_repair(self):
        (op,) = build.plan_build(self.request("place"), self.environ())
        opt = os.path.join(self.build("alpha"), "opt", "opt.dcp")
        self.assertEqual(
            op.blocked,
            (f"alpha: place needs {opt}, which does not exist. Run make opt PROJECT=alpha first.",),
        )
        self.assertEqual(op.upstream, ())

    def test_missing_predecessor_explains_its_record(self):
        record_chain(self.layout(), "opt")
        os.remove(os.path.join(self.build("alpha"), "opt", "opt.dcp"))
        (op,) = build.plan_build(self.request("place"), self.environ())
        self.assertEqual(len(op.blocked), 1)
        self.assertIn(" Its record says ", op.blocked[0])
        self.assertTrue(op.blocked[0].endswith(" Run make opt PROJECT=alpha first."))

    def test_unrecorded_predecessor_is_not_current(self):
        record_chain(self.layout(), "synth")
        opt = Path(self.build("alpha"), "opt", "opt.dcp")
        opt.parent.mkdir()
        opt.write_bytes(b"made by hand\n")
        (op,) = build.plan_build(self.request("place"), self.environ())
        self.assertEqual(len(op.blocked), 1)
        self.assertTrue(op.blocked[0].startswith("alpha: place needs a current opt result, but "))
        self.assertTrue(op.blocked[0].endswith("Run make opt PROJECT=alpha first."))

    def test_current_predecessor_is_recorded_as_upstream(self):
        ids = record_chain(self.layout(), "opt")
        (op,) = build.plan_build(self.request("place"), self.environ())
        self.assertTrue(op.ok, op.blocked)
        self.assertEqual(op.upstream, (("opt", ids["opt"]),))

    def test_hw_reads_inputs_its_earlier_stages_produce(self):
        resolved = build.plan_build(self.request("hw"), self.environ())
        self.assertTrue(all(op.ok for op in resolved), [op.blocked for op in resolved])
        self.assertTrue(all(op.upstream == () for op in resolved))


class RefusedWorkspaceTests(OpsCase):
    def setUp(self):
        super().setUp()
        self.write("build/alpha/notes.txt", "foreign\n")

    def refusal(self, resolved):
        first = resolved[0].blocked[0]
        self.assertIn("does not own it", first)
        return first

    def test_every_hardware_op_is_blocked_by_the_refusal_first(self):
        resolved = build.plan_build(self.request("hw"), self.environ())
        refusal = self.refusal(resolved)
        self.assertEqual([op.blocked for op in resolved], [(refusal,)] * len(resolved))

    def test_explicit_stage_does_not_read_records_through_a_refusal(self):
        (op,) = build.plan_build(self.request("place"), self.environ())
        refusal = self.refusal([op])
        opt = os.path.join(self.build("alpha"), "opt", "opt.dcp")
        self.assertEqual(
            op.blocked,
            (
                refusal,
                f"alpha: place needs {opt}, which does not exist. Run make opt PROJECT=alpha first.",
            ),
        )

    def test_scripts_and_clean_are_blocked_without_listing_outputs(self):
        for command, action in (("tcl", build.NOTHING), ("clean", build.REMOVE)):
            with self.subTest(command=command):
                (op,) = build.plan_build(self.request(command), self.environ())
                self.refusal([op])
                self.assertEqual((op.action, op.outputs), (action, ()))

    def test_execution_is_refused_before_any_change(self):
        before = self.snapshot()
        for command in ("hw", "place", "tcl", "clean"):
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


class SuppliedCheckpointTests(OpsCase):
    def decided(self, path):
        request = self.request("place", selectors=[f"DCP={path}"])
        resolved = build.plan_build(request, self.environ())
        self.assertTrue(all(op.ok for op in resolved), [op.blocked for op in resolved])
        return request, resolved

    def test_supplied_checkpoint_replaces_the_local_predecessor(self):
        path = fake_dcp(os.path.join(self.caller, "inputs", "opt.dcp"), stage="opt")
        request, (op,) = self.decided(path)
        self.assertEqual(op.inputs, (path,))
        self.assertEqual(op.upstream, ())
        self.assertIsNotNone(op.provenance)
        self.assertTrue(op.unchecked)

    def test_checkpoint_replaced_while_waiting_for_the_lock_is_refused(self):
        """A different but still valid checkpoint is caught by the work comparison."""
        path = fake_dcp(os.path.join(self.caller, "inputs", "opt.dcp"), stage="opt")
        request, resolved = self.decided(path)
        real_writer = build.workspace_writer

        def replace_while_waiting(*a, **kw):
            writer = real_writer(*a, **kw)

            class Wrapped:
                def __enter__(self):
                    ws = writer.__enter__()
                    fake_dcp(path, stage="route")  # valid for place, new content
                    return ws

                def __exit__(self, *exc):
                    return writer.__exit__(*exc)

            return Wrapped()

        with mock.patch.object(build, "workspace_writer", replace_while_waiting):
            with self.assertRaises(DutchmanError) as exc:
                build.execute_build(request, resolved, io.StringIO(), self.environ())
        self.assertIn(
            "alpha: the workspace changed between planning and the lock; nothing was run.",
            str(exc.exception),
        )
        self.assertEqual(self.vivado_calls(), [])
        self.assertFalse(os.path.exists(self.build("alpha")))


class SameWorkTests(OpsCase):
    def test_reason_and_notes_do_not_count_but_the_work_does(self):
        self.owned_build()
        (op,) = build.plan_build(self.request("place"), self.environ())
        self.assertTrue(
            build._same_work(
                [op], [dataclasses.replace(op, reason="other words", unchecked=("note",))]
            )
        )
        for field, value in (
            ("session", "hw.tcl"),
            ("tool", "/other/vivado"),
            ("upstream", (("opt", "another-run"),)),
            ("inputs", ()),
            ("provenance", object()),
            ("action", build.NOTHING),
        ):
            with self.subTest(field=field):
                self.assertFalse(build._same_work([op], [dataclasses.replace(op, **{field: value})]))
        self.assertFalse(build._same_work([op], [op, op]))
