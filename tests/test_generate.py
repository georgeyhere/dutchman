import os
import shutil
import subprocess
import sys
import unittest

from dutchman.shared.config import load_project
from dutchman.vivado.generate import generate, stages_for
from dutchman.shared.files import write_if_changed
from dutchman.vivado.paths import VivadoPaths, required_products
from dutchman.shared.tcl import quote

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

    def run_fake(self, stage, bd_result="", env=None):
        sc = self.hw() if stage == "hw" else generate(self.layout, (stage,))
        write_if_changed(sc.path, sc.text)
        follow = ""
        env = dict(FAKE_DCP_PART=self.p.part, FAKE_DCP_ROUTED="1", FAKE_DCP_PLACED="1", **(env or {}))
        proc = subprocess.run([TCLSH, HARNESS, sc.path, bd_result, follow],
                              capture_output=True, text=True, env={**os.environ, **(env or {})})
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

        # Project hooks surround source setup and run before the early XSA
        script = generate(paths, stages).text
        hooks = project.step("project").hooks
        self.assertLess(script.index(quote(hooks.pre[0])), script.index("add_files"))
        self.assertLess(script.index("update_compile_order"), script.index(quote(hooks.post[0])))
        self.assertLess(script.index(quote(hooks.post[0])), script.index("write_hw_platform"))

        # Bitstream hooks surround both the bitstream and final XSA
        hooks = project.step("bitstream").hooks
        self.assertLess(script.index(quote(hooks.pre[0])), script.index("write_bitstream"))
        self.assertLess(script.index("-include_bit"), script.index(quote(hooks.post[0])))

    def test_deterministic(self):
        self.assertEqual(self.hw(), self.hw())

    def test_write_only_touches_changed_files(self):
        recipe = self.hw()
        self.assertTrue(write_if_changed(recipe.path, recipe.text))
        self.assertFalse(write_if_changed(recipe.path, recipe.text))

    def test_scripts_name_the_vivado_commands(self):
        place = self.text("place")
        self.assertIn("place_design -directive ExtraNetDelay_high", place)
        self.assertIn("open_checkpoint", place)
        self.assertIn("write_checkpoint -force", place)
        self.assertNotIn("proc ", place)

    def test_one_linear_script(self):
        text = self.hw().text
        self.assertEqual(text.count("open_checkpoint "), 1)
        self.assertEqual(text.count("set_param general.maxThreads"), 1)
        self.assertNotIn("source -notrace", text)
        self.assertNotIn("dutchman_chain", text)
        self.assertNotIn("proc ", text)
        for stage in stages_for(self.p):
            self.assertEqual(text.count(f"$dutchman_run {stage} complete"), 1)

    def test_route_reads_phys_opt_when_enabled(self):
        self.assertIn(self.layout.checkpoint("phys_opt"), generate(self.layout, ("route",)).stages[0].inputs)

    def test_flat_stage_folders(self):
        # One active result per stage, each in its own folder; no attempt names.
        root = self.layout.root
        self.assertEqual(self.layout.checkpoint("place"), os.path.join(root, "place", "place.dcp"))
        self.assertEqual(self.layout.checkpoint("route"), os.path.join(root, "route", "route.dcp"))
        self.assertEqual(self.layout.bitstream, os.path.join(root, "bit", "top.bit"))
        self.assertEqual(self.layout.script, os.path.join(root,"scripts","build.tcl"))

    def test_synth_writes_linked_checkpoint_after_open_run(self):
        t = self.text("synth")
        self.assertLess(t.index("open_run synth_1"), t.index("write_checkpoint"))
        self.assertLess(t.index("set_param board.repoPaths"), t.index("open_project"))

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

    def test_early_and_final_exports_stay_separate(self):
        early = dict(required_products(self.layout, "project"))["early_xsa"]
        final = dict(required_products(self.layout, "bitstream"))["final_xsa"]
        self.assertNotEqual(early, final)
        self.assertIn("write_hw_platform -fixed -force -file", self.text("project"))
        self.assertNotIn("-include_bit", self.text("project"))
        self.assertNotIn(quote(early), self.text("bitstream"))
        bit = self.text("bitstream")
        self.assertIn(f"write_hw_platform -fixed -include_bit -force -file {quote(final)}", bit)
        self.assertLess(bit.index("write_bitstream"), bit.index("-include_bit"))
        self.assertNotIn(quote(final), self.text("project"))

    def test_plain_rtl_project_has_no_xsa(self):
        p = load_project(self.project(config=MINIMAL, files=()))
        layout = VivadoPaths(os.path.join(self.root, "plain"), p)
        self.assertEqual([k for k, _ in required_products(layout, "project")], ["project"])
        self.assertEqual([k for k, _ in required_products(layout, "bitstream")], ["bitstream"])
        for stage in ("project", "bitstream"):
            self.assertNotIn("write_hw_platform", generate(layout, (stage,)).text)

    def test_declared_outputs_are_the_required_products(self):
        for stage in self.hw().stages:
            self.assertEqual(stage.outputs,tuple(p for _,p in required_products(self.layout,stage.stage)))

    def test_every_report_is_written_and_checked_by_its_producer(self):
        for stage in ("synth", "opt", "place", "phys_opt", "route"):
            t = self.text(stage)
            for kind, path in required_products(self.layout, stage):
                if kind.startswith("report:"):
                    self.assertIn(f"-file {quote(path)}", t, (stage, kind))
            self.assertIn("Required report was not written", t, stage)
            self.assertLess(t.index("Required report was not written"), t.rindex("DUTCHMAN: "))
        self.assertIn("report_route_status -file", self.text("route"))
        self.assertIn("report_drc -file", self.text("route"))
        self.assertNotIn("report_drc", self.text("place"))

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

    def test_synth_refreshes_compile_order_before_launching(self):
        t = self.text("synth")
        self.assertLess(t.index("open_project"), t.index("update_compile_order -fileset sources_1"))
        self.assertLess(t.index("update_compile_order -fileset sources_1"), t.index("launch_runs"))
        self.assertLess(t.index("open_run synth_1"), t.index("write_checkpoint"))

    def test_opt_always_reopens_the_linked_checkpoint(self):
        t = self.text("opt")
        line = f"open_checkpoint {quote(self.layout.checkpoint('synth'))}"
        self.assertIn(line, t)
        self.assertNotIn("dutchman_chain", t.split(line)[0].splitlines()[-1])  # unguarded
        # The chained design is closed by synth, so no later guard can skip the reopen.
        self.assertIn("\nclose_project\n", self.text("synth"))
        self.assertNotIn("close_project", t)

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
        for name in ("blinky", "ps_gpio"):
            cfg = os.path.join(EXAMPLES, name, "dutchman.toml")
            if name == "ps_gpio" and not os.path.isdir(os.path.join(EXAMPLES, "deps", "vivado-boards")):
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
