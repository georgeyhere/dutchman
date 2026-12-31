import os
import shutil
import subprocess
import sys
import unittest
from dataclasses import replace

from dutchman.shared.config import load_project
from dutchman.vivado.generate import generate, stages_for
from dutchman.shared.files import write_if_changed
from dutchman.vivado.paths import VivadoPaths, required_products

from helpers import EXAMPLES, MINIMAL, REPO, TempConsumer

TCLSH = shutil.which("tclsh")
HARNESS = os.path.join(REPO, "tests", "fake_vivado.tcl")

FULL = MINIMAL.replace('rtl = ["rtl/top.v"]',
                       'rtl = ["rtl/top.v"]\nblock_designs = ["bd/system.tcl"]').replace(
    'part = "xc7z020clg400-1"', 'part = "xc7z020clg400-1"\nboard_part = "digilentinc.com:zybo-z7-20:part0:1.2"') + """
[repositories]
boards = ["boards"]
[synth]
directive = "Default"
[place]
directive = "ExtraNetDelay_high"
hooks.pre = ["hooks/pre place.tcl"]
hooks.post = ["hooks/post.tcl"]
[phys_opt]
enabled = true
"""


RUN_ID = "20261226-000000-abcdef"


class GenerateTests(TempConsumer):
    # Exercise shell and Tcl metacharacters in the generated paths.
    folder_name = "my consumer's [x] $y"

    def setUp(self):
        super().setUp()
        os.makedirs(os.path.join(self.root, "prj/demo/boards"))
        path = self.project(config=FULL, files=("rtl/top.v", "c/a.xdc", "bd/system.tcl",
                                                "hooks/pre place.tcl", "hooks/post.tcl"))
        self.p = load_project(path)
        self.layout = VivadoPaths(os.path.join(self.root, "build"), self.p)

    def text(self, stage):
        return generate(self.layout, (stage,)).text

    def hw(self):
        return generate(self.layout, tuple(stages_for(self.p)))

    def run_fake(self, stage, bd_result="", env=None, follow=""):
        sc = self.hw() if stage == "hw" else generate(self.layout, (stage,))
        write_if_changed(sc.path, sc.text)
        env = dict(
            FAKE_DCP_PART=self.p.part, FAKE_DCP_ROUTED="1", FAKE_DCP_PLACED="1", **(env or {})
        )
        proc = subprocess.run(
            [TCLSH, HARNESS, sc.path, bd_result, follow],
            capture_output=True,
            text=True,
            env={**os.environ, **(env or {})},
        )
        calls = [self._parse(line) for line in proc.stdout.splitlines()]
        return proc.returncode, calls

    def _parse(self, line):
        # Lines are Tcl lists; let Tcl split them so quoting is checked by Tcl itself.
        out = subprocess.run([TCLSH], input=f"puts [join {{{line}}} \\x1f]", capture_output=True,
                             text=True).stdout.rstrip("\n")
        return out.split("\x1f")

    def test_stage_order_includes_enabled_phys_opt(self):
        self.assertEqual(stages_for(self.p),
                         ["project", "synth", "opt", "place", "phys_opt", "route", "bitstream"])

    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_project_and_bitstream_hooks(self):
        # Add hooks to both ends of the Vivado flow
        config = FULL + """
[project.hooks]
pre = ["hooks/project_pre.tcl"]
post = ["hooks/project_post.tcl"]
[bitstream.hooks]
pre = ["hooks/bit_pre.tcl"]
post = ["hooks/bit_post.tcl"]
"""
        files = (
            "hooks/project_pre.tcl",
            "hooks/project_post.tcl",
            "hooks/bit_pre.tcl",
            "hooks/bit_post.tcl",
        )
        project = load_project(self.project(config=config, files=files))
        paths = VivadoPaths(os.path.join(self.root, "build"), project)
        stages = tuple(stages_for(project))
        self.assertEqual(tuple(project.steps), stages)

        self.layout = paths
        calls = self.commands("hw")
        ordered = [call[1] if call[0] == "source" else call[0] for call in calls]
        project_hooks = project.step("project").hooks
        bit_hooks = project.step("bitstream").hooks
        self.assertLess(ordered.index(project_hooks.pre[0]), ordered.index("add_files"))
        self.assertLess(ordered.index("update_compile_order"), ordered.index(project_hooks.post[0]))
        self.assertLess(ordered.index(project_hooks.post[0]), ordered.index("write_hw_platform"))
        self.assertLess(ordered.index(bit_hooks.pre[0]), ordered.index("write_bitstream"))
        self.assertLess(ordered.index("write_bitstream"), ordered.index(bit_hooks.post[0]))
        self.assertEqual(calls[ordered.index(bit_hooks.post[0]) - 1][0], "write_hw_platform")

    def commands(self, stage):
        rc, calls = self.run_fake(stage)
        self.assertEqual(rc, 0, calls[-1:])
        return [call[1:] for call in calls if call[0] == "CALL"]

    def test_deterministic(self):
        self.assertEqual(self.hw(), self.hw())

    def test_write_only_touches_changed_files(self):
        recipe = self.hw()
        self.assertTrue(write_if_changed(recipe.path, recipe.text))
        self.assertFalse(write_if_changed(recipe.path, recipe.text))

    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_max_threads_clamped(self):
        for jobs, expected in [(1, 1), (16, 8)]:
            self.layout = VivadoPaths(self.root, replace(self.p, jobs=jobs))
            self.assertIn(
                ["set_param", "general.maxThreads", str(expected)], self.commands("project")
            )

    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_hook_scope_and_failure_stop_the_stage(self):
        self.write("prj/demo/hooks/pre place.tcl", "set hook_value 42")
        self.write("prj/demo/hooks/post.tcl", 'error "post hook saw $hook_value"')
        rc, calls = self.run_fake("place", follow=os.path.join(self.p.root, "hooks"))
        self.assertEqual(rc, 1)
        self.assertEqual(calls[-1], ["ERROR", "post hook saw 42"])
        self.assertNotIn("write_checkpoint", [c[1] for c in calls])
        self.assertFalse(any(c[-1] == "complete" for c in calls))

    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_place_directive(self):
        self.assertIn(["place_design", "-directive", "ExtraNetDelay_high"], self.commands("place"))

    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_every_range_emits_only_selected_markers_and_commands(self):
        for enabled in (True, False):
            steps = self.p.steps.copy()
            steps["phys_opt"] = replace(steps["phys_opt"], enabled=enabled)
            layout = VivadoPaths(self.root, replace(self.p, steps=steps))
            stages = stages_for(layout.project)
            for first in range(len(stages)):
                for end in range(first + 1, len(stages) + 1):
                    selected = tuple(stages[first:end])
                    with self.subTest(phys_opt=enabled, selected=selected):
                        self.check_range(layout, selected)

    def check_range(self, layout, selected):
        commands = {
            "project": "create_project",
            "synth": "launch_runs",
            "opt": "opt_design",
            "place": "place_design",
            "phys_opt": "phys_opt_design",
            "route": "route_design",
            "bitstream": "write_bitstream",
        }
        env = dict(
            os.environ,
            FAKE_DCP_PART=self.p.part,
            FAKE_DCP_ROUTED="1",
            FAKE_DCP_PLACED="1",
            DUTCHMAN_RUN_ID=RUN_ID,
        )
        recipe = generate(layout, selected)
        write_if_changed(recipe.path, recipe.text)
        lines = subprocess.check_output(
            [TCLSH, HARNESS, recipe.path, "", ""], env=env, text=True
        ).splitlines()
        events = [line for line in lines if line.startswith("DUTCHMAN:")]
        self.assertEqual(
            events,
            [
                f"DUTCHMAN: {RUN_ID} {stage} {event}"
                for stage in selected
                for event in ("starting", "complete")
            ],
        )
        names = [line.split()[1] for line in lines if line.startswith("CALL ")]
        self.assertEqual(
            [name for name in names if name in commands.values()],
            [commands[stage] for stage in selected],
        )
        opens_dcp = selected[0] not in ("project", "synth") or "opt" in selected
        self.assertEqual(names.count("open_checkpoint"), int(opens_dcp))
        self.assertEqual(names.count("open_project"), int(selected[0] == "synth"))

    def test_route_reads_phys_opt_when_enabled(self):
        self.assertIn(self.layout.checkpoint("phys_opt"), generate(self.layout, ("route",)).stages[0].inputs)

    def test_flat_stage_folders(self):
        # One active result per stage, each in its own folder; no attempt names.
        root = self.layout.root
        self.assertEqual(self.layout.checkpoint("place"), os.path.join(root, "place", "place.dcp"))
        self.assertEqual(self.layout.checkpoint("route"), os.path.join(root, "route", "route.dcp"))
        self.assertEqual(self.layout.bitstream, os.path.join(root, "bit", "top.bit"))
        self.assertEqual(self.layout.script, os.path.join(root,"scripts","build.tcl"))

    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_synthesis_setup_and_linked_checkpoint_order(self):
        calls = self.commands("synth")
        names = [call[0] for call in calls]
        board = next(call for call in calls if call[:2] == ["set_param", "board.repoPaths"])
        self.assertLess(calls.index(board), names.index("open_project"))
        ordered = [
            "open_project",
            "update_compile_order",
            "launch_runs",
            "open_run",
            "write_checkpoint",
            "close_project",
        ]
        self.assertEqual([name for name in names if name in ordered], ordered)

    def test_required_products_on_the_flat_layout(self):
        L, root = self.layout, self.layout.root
        self.assertEqual(required_products(L, "project"),
                         (("project", L.xpr), ("early_xsa", os.path.join(root, "xsa", "early.xsa"))))
        self.assertEqual(required_products(L, "synth"), (
            ("checkpoint", os.path.join(root, "synth", "synth.dcp")),
            ("report:timing", os.path.join(root, "synth", "synth_timing.rpt")),
            ("report:utilization", os.path.join(root, "synth", "synth_utilization.rpt"))))
        self.assertEqual([k for k, _ in required_products(L, "route")],
                         ["checkpoint", "report:timing", "report:utilization",
                          "report:route_status", "report:drc"])
        for stage in ("opt", "place", "phys_opt"):
            self.assertEqual([k for k, _ in required_products(L, stage)],
                             ["checkpoint", "report:timing", "report:utilization"], stage)
        self.assertEqual(required_products(L, "bitstream"), (
            ("bitstream", os.path.join(root, "bit", "top.bit")),
            ("final_xsa", os.path.join(root, "bit", "demo.xsa"))))

    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_early_and_final_exports_stay_separate(self):
        early = self.layout.early_xsa
        final = self.layout.final_xsa
        self.assertNotEqual(early, final)
        project = self.commands("project")
        bit = self.commands("bitstream")
        self.assertEqual(
            [c for c in project if c[0] == "write_hw_platform"],
            [["write_hw_platform", "-fixed", "-force", "-file", early]],
        )
        self.assertEqual(
            [c for c in bit if c[0] == "write_hw_platform"],
            [["write_hw_platform", "-fixed", "-include_bit", "-force", "-file", final]],
        )
        self.assertLess(
            [c[0] for c in bit].index("write_bitstream"),
            [c[0] for c in bit].index("write_hw_platform"),
        )

    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_plain_rtl_project_has_no_xsa(self):
        p = load_project(self.project(config=MINIMAL, files=()))
        self.layout = VivadoPaths(os.path.join(self.root, "plain"), p)
        for stage in ("project", "bitstream"):
            self.assertEqual([k for k, _ in required_products(self.layout, stage)], [stage])
            self.assertNotIn("write_hw_platform", [c[0] for c in self.commands(stage)])

    def test_declared_outputs_are_the_required_products(self):
        for stage in self.hw().stages:
            self.assertEqual(stage.outputs,tuple(p for _,p in required_products(self.layout,stage.stage)))

    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_every_report_is_written_by_its_producer(self):
        for stage in ("synth", "opt", "place", "phys_opt", "route"):
            calls = self.commands(stage)
            reports = [c[-1] for c in calls if c[0].startswith("report_") and "-file" in c]
            expected = [
                path
                for kind, path in required_products(self.layout, stage)
                if kind.startswith("report:")
            ]
            self.assertEqual(reports, expected)

    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_missing_report_fails_the_producing_stage(self):
        for stage, skipped in (("route", "report_drc"), ("route", "report_route_status"),
                               ("synth", "report_utilization"), ("place", "report_timing_summary")):
            shutil.rmtree(self.layout.root, ignore_errors=True)  # the runner clears outputs first
            rc, calls = self.run_fake(stage, env={f"FAKE_SKIP_{skipped}": "1"})
            self.assertEqual(rc, 1, (stage, skipped))
            self.assertEqual(calls[-1][0], "ERROR")
            self.assertIn("Required report was not written", calls[-1][1])
        # The same failure stops a chained session before later stages run.
        shutil.rmtree(self.layout.root, ignore_errors=True)
        rc, calls = self.run_fake("hw", env={"FAKE_SKIP_report_drc": "1"})
        self.assertEqual(rc, 1)
        self.assertNotIn("write_bitstream", [c[1] for c in calls])

    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_chain_writes_every_required_report(self):
        rc, _ = self.run_fake("hw")
        self.assertEqual(rc, 0)
        for stage in stages_for(self.p):
            for kind, path in required_products(self.layout, stage):
                if kind.startswith("report:"):
                    self.assertTrue(os.path.isfile(path), path)

    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_opt_reopens_the_linked_checkpoint(self):
        calls = self.commands("opt")
        self.assertIn(["open_checkpoint", self.layout.checkpoint("synth")], calls)
        self.assertNotIn(["close_project"], calls)

    def test_predecessors_follow_enabled_stages(self):
        L = self.layout
        self.assertEqual(generate(L, ("route",)).stages[0].inputs, (L.checkpoint("phys_opt"),))
        self.assertEqual(generate(L, ("phys_opt",)).stages[0].inputs, (L.checkpoint("place"),))
        self.assertEqual(generate(L, ("bitstream",)).stages[0].inputs, (L.checkpoint("route"),))
        cfg = FULL.replace("enabled = true", "enabled = false")
        p = load_project(self.project(config=cfg, files=()))
        off = VivadoPaths(os.path.join(self.root, "nophys"), p)
        self.assertNotIn("phys_opt", stages_for(p))
        # Disabling phys_opt in hw still permits an explicit make phys_opt.
        self.assertEqual(generate(off, ("phys_opt",)).stages[0].inputs, (off.checkpoint("place"),))
        self.assertEqual(generate(off, ("route",)).stages[0].inputs, (off.checkpoint("place"),))
        self.assertNotIn(os.path.join("phys_opt", ""), generate(off, ("route",)).text)
        self.assertFalse(any("phys_opt" in o for sc in generate(off, tuple(stages_for(p))).stages for o in sc.outputs))


    def test_bitstream_has_no_timing_gate_and_reaches_write_bitstream(self):
        t = self.text("bitstream")
        for forbidden in ("require_timing_met", "Timing not met", "get_timing_paths", "waiver"):
            self.assertNotIn(forbidden, t)
        if TCLSH:
            rc, calls = self.run_fake("bitstream", env={"FAKE_WNS": "-0.327"})
            self.assertEqual(rc, 0, calls[-1:])
            self.assertIn("write_bitstream", [c[1] for c in calls if c[0] == "CALL"])
            rc, calls = self.run_fake("hw", env={"FAKE_WNS": "-0.327"})
            self.assertEqual(rc, 0, calls[-1:])
            self.assertIn("write_bitstream", [c[1] for c in calls if c[0] == "CALL"])

    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_every_script_runs_under_tcl_with_paths_intact(self):
        for stage in stages_for(self.p):
            rc, calls = self.run_fake(stage)
            self.assertEqual(rc, 0, f"{stage}: {calls[-1:]}")
            self.assertTrue(calls, stage)



    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_standalone_stages_open_and_close_their_design(self):
        def names(stage):
            return [c[1] for c in self.run_fake(stage)[1] if c[0] == "CALL"]
        self.assertIn("open_project", names("synth"))
        self.assertIn("close_project", names("synth"))
        self.assertIn("close_project", names("project"))
        for stage in ("opt", "place", "phys_opt", "route", "bitstream"):
            self.assertIn("open_checkpoint", names(stage), stage)

    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_hw_chain_keeps_the_design_open_and_writes_every_checkpoint(self):
        rc, calls = self.run_fake("hw")
        self.assertEqual(rc, 0, calls[-1:])
        names = [c[1] for c in calls if c[0] == "CALL"]
        self.assertEqual(names.count("create_project"), 1)
        self.assertNotIn("open_project", names)
        # synth closes its project; opt reopens synth.dcp; nothing else reopens.
        self.assertEqual(names.count("close_project"), 1)
        opened = [c[-1] for c in calls if c[1] == "open_checkpoint"]
        self.assertEqual(opened, [self.layout.checkpoint("synth")])
        written = [c[-1] for c in calls if c[1] == "write_checkpoint"]
        self.assertEqual(written, [self.layout.checkpoint(st) for st in
                                   ("synth", "opt", "place", "phys_opt", "route")])
        steps = [n for n in names if n in ("launch_runs", "opt_design", "place_design",
                                           "phys_opt_design", "route_design", "write_bitstream")]
        self.assertEqual(steps, ["launch_runs", "opt_design", "place_design",
                                 "phys_opt_design", "route_design", "write_bitstream"])
        # Hooks are still sourced (recorded), not followed.
        self.assertIn(["CALL", "source", os.path.join(self.p.root, "hooks", "pre place.tcl")], calls)

    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_place_hooks_are_sourced_in_order_around_the_step(self):
        rc, calls = self.run_fake("place")
        names = [c[1] for c in calls]
        pre = [c for c in calls if c[1] == "source"][0][2]
        self.assertEqual(pre, os.path.join(self.p.root, "hooks", "pre place.tcl"))
        self.assertLess(names.index("source"), names.index("place_design"))
        self.assertEqual(names[names.index("place_design") + 1], "source")

    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_project_adds_files_as_one_list_argument_each(self):
        rc, calls = self.run_fake("project")
        self.assertEqual(rc, 0)
        add = [c for c in calls if c[1] == "add_files" and "constrs_1" in c]
        # A one-element Tcl list: Vivado file commands need a list, not a bare word.
        self.assertEqual(self._parse(add[0][-1]), [os.path.join(self.p.root, "c", "a.xdc")])
        board = [c for c in calls if c[1:3] == ["set_param", "board.repoPaths"]][0]
        self.assertEqual(self._parse(board[3]), [os.path.join(self.p.root, "boards")])

    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_exported_bd_failure_result_stops_the_script(self):
        rc, calls = self.run_fake("project", bd_result="1")
        self.assertEqual(rc, 1)
        self.assertEqual(calls[-1][0], "ERROR")
        self.assertIn("returned 1", calls[-1][1])
        self.assertNotIn("write_hw_platform", [c[1] for c in calls if c[0] == "CALL"])

    @unittest.skipUnless(TCLSH, "tclsh not installed")
    def test_exported_bd_object_result_is_not_failure(self):
        rc, _ = self.run_fake("project", bd_result="/gen/system.bd")
        self.assertEqual(rc, 0)


class ExampleScriptsTests(unittest.TestCase):
    """Exit gate: the two sample projects generate stable, readable scripts."""

    def test_examples_generate_stable_scripts(self):
        has_boards = os.path.isdir(os.path.join(EXAMPLES, "deps", "vivado-boards"))
        for name in ("blinky", "ps_gpio", "rtl_ip", "ps_custom_ip"):
            cfg = os.path.join(EXAMPLES, name, "dutchman.toml")
            if name in ("ps_gpio", "ps_custom_ip") and not has_boards:
                continue  # needs the Digilent board files checked out
            p = load_project(cfg)
            first = generate(VivadoPaths("/b", p), tuple(stages_for(p)))
            self.assertEqual(first, generate(VivadoPaths("/b", p), tuple(stages_for(p))))

if __name__ == "__main__":
    unittest.main()


class ReferenceTclTests(unittest.TestCase):
    def test_blinky_reference_tcl_matches_generated_output(self):
        p = load_project(os.path.join(EXAMPLES, "blinky", "dutchman.toml"))
        layout = VivadoPaths(os.path.join(EXAMPLES, "build"), p)
        ref_dir = os.path.join(EXAMPLES, "reference-tcl", "blinky")
        for sc in [generate(layout, tuple(stages_for(p)))]:
            rel = os.path.relpath(sc.path, os.path.join(layout.root, "scripts"))
            with open(os.path.join(ref_dir, rel), encoding="utf-8") as f:
                self.assertEqual(f.read(), sc.text.replace(REPO, "<repo>"), rel)

    def test_ps_gpio_reference_bitstream_has_no_timing_gate(self):
        path = os.path.join(EXAMPLES, "reference-tcl", "ps_gpio", "build.tcl")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        for forbidden in ("require_timing_met", "Timing not met", "get_timing_paths"):
            self.assertNotIn(forbidden, text)
        self.assertIn("write_bitstream -force", text)

    def test_checked_in_reference_tcl_is_current(self):
        if not os.path.isdir(os.path.join(EXAMPLES, "deps", "vivado-boards")):
            self.skipTest("needs the Digilent board files for ps_gpio")
        proc = subprocess.run([sys.executable, os.path.join(REPO, "tools", "update_reference_tcl.py"),
                               "--check"], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout)
