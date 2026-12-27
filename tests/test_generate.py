import os
import shutil
import subprocess
import sys
import unittest

from dutchman_core.shared.config import load_project
from dutchman_core.vivado.generate import (generate, generate_all, generate_driver, marker,
                                           write_scripts)
from dutchman_core.vivado.stages import stages_for
from dutchman_core.vivado.paths import VivadoPaths, required_products
from dutchman_core.vivado.script import CHAIN_VAR, Script, _BANNER_WIDTH, _section_banner
from dutchman_core.vivado.tcl import quote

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
        return generate(self.layout, stage).text

    def hw(self):
        """The single-session driver for every enabled stage."""
        return generate_driver(self.layout, RUN_ID, generate_all(self.layout), chain=True)

    def run_fake(self, stage, bd_result="", env=None):
        if stage == "hw":
            scripts = generate_all(self.layout)
            sc = self.hw()
            write_scripts(scripts + [sc])
            follow = os.path.join(self.layout.root, "scripts") + os.sep
        else:
            sc = generate(self.layout, stage)
            write_scripts([sc])
            follow = ""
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

    def test_deterministic(self):
        a = [s.text for s in generate_all(self.layout)]
        b = [s.text for s in generate_all(VivadoPaths(os.path.join(self.root, "build"), self.p))]
        self.assertEqual(a, b)

    def test_write_only_touches_changed_files(self):
        scripts = generate_all(self.layout)
        self.assertEqual(len(write_scripts(scripts)), len(scripts))
        self.assertEqual(write_scripts(scripts), [])

    def test_scripts_name_the_vivado_commands(self):
        place = self.text("place")
        self.assertIn("place_design -directive ExtraNetDelay_high", place)
        self.assertIn("open_checkpoint", place)
        self.assertIn("write_checkpoint -force", place)
        self.assertNotIn("proc ", place)

    def test_section_banner_formatter_and_traceability(self):
        rule = "#" * _BANNER_WIDTH
        self.assertEqual(
            _section_banner("Hook point bitstream.pre: no hooks declared",
                            "dutchman_core.vivado.script.Script.hooks"),
            [
                rule,
                "# Hook point bitstream.pre: no hooks declared",
                "# Generator: dutchman_core.vivado.script.Script.hooks",
                rule,
            ],
        )
        for stage in stages_for(self.p):
            text = self.text(stage)
            lines = text.splitlines()
            self.assertTrue(text.startswith(f"# Dutchman stage: {stage}"))
            self.assertIn(f"# Generator: dutchman_core.vivado.{stage}.stage_{stage}", lines)
            self.assertIn("# Rerun by hand from any folder:", text)
            command = next(line[4:] for line in text.splitlines()
                           if line.startswith("#   vivado "))
            shell = 'vivado() { printf "%s\\n" "$@"; }; ' + command
            result = subprocess.run(["sh", "-c", shell], capture_output=True, text=True, check=True)
            self.assertEqual(result.stdout.splitlines(),
                             ["-mode", "batch", "-notrace", "-source", self.layout.script(stage)])
            self.assertIn(rule, lines, stage)
            # Every banner has full-width rules above and below its label and generator source.
            rule_indices = [i for i, line in enumerate(lines) if line == rule]
            self.assertEqual(len(rule_indices) % 2, 0, stage)
            for start, end in zip(rule_indices[0::2], rule_indices[1::2]):
                self.assertEqual(end - start, 3, (stage, lines[start:end + 1]))
                self.assertTrue(lines[start + 1].startswith("# "), stage)
                self.assertTrue(lines[start + 2].startswith((
                    f"# Generator: dutchman_core.vivado.{stage}.stage_{stage}",
                    "# Generator: dutchman_core.vivado.script.",
                )), stage)
                # No line numbers or machine paths in generator traceability comments.
                self.assertNotIn(":", lines[start + 2].removeprefix("# Generator: "), stage)
                self.assertNotIn(os.sep, lines[start + 2], stage)

    def test_section_banner_rejects_multiline_and_trailing_backslash(self):
        for bad in ("first\nputs BOOM", "first\rputs BOOM", "first\r\nputs BOOM", "trailing\\"):
            with self.assertRaises(ValueError):
                _section_banner(bad, "dutchman_core.vivado.generate.test")
            with self.assertRaises(ValueError):
                _section_banner("Valid label", bad)

    def test_section_banner_emits_only_comment_lines_for_legal_edge_cases(self):
        cases = (
            ("Setup", "dutchman_core.vivado.script.Script.__init__"),
            ("", "dutchman_core.vivado.generate.test"),
            ("Hook [a] $b {c} \"d\" ; #e", "dutchman_core.vivado.script.Script.hooks"),
            ("Internal\\slash keeps going", "dutchman_core.vivado.generate.test"),
            ("Spaces   and\ttabs", "dutchman_core.vivado.generate.test"),
        )
        for label, source in cases:
            lines = _section_banner(label, source)
            self.assertEqual(len(lines), 4, (label, source))
            for line in lines:
                self.assertTrue(line.startswith("#"), line)
                self.assertNotIn("\n", line)
                self.assertNotIn("\r", line)
                self.assertFalse(line.endswith("\\"), line)

    def test_script_header_rejects_unsafe_comment_text(self):
        for field, bad in (("stage", "opt\nputs BOOM"),
                           ("summary", "bad\rsummary"),
                           ("generator", "gen\\")):
            kwargs = {"stage": "opt", "summary": "summary",
                      "generator": "dutchman_core.vivado.generate.test"}
            kwargs[field] = bad
            with self.assertRaises(ValueError):
                Script(self.layout, **kwargs)
        bad_layout = VivadoPaths(os.path.join(self.root, "bad\nbuild"), self.p)
        with self.assertRaises(ValueError):
            Script(bad_layout, "opt", "summary", "dutchman_core.vivado.generate.test")
        with self.assertRaises(ValueError):
            generate_driver(self.layout, "run\nid", [generate(self.layout, "opt")], chain=False)

    def test_all_stages_label_applicable_sections_and_empty_hooks(self):
        expected = {
            "project": ("# Setup", "# Hook point project.pre", "# Input sources",
                        "# Main command: set top and compile order", "# Hook point project.post",
                        "# Products", "# Close / session handoff"),
            "synth": ("# Setup", "# Input: project", "# Setup: synthesis run",
                      "# Hook point synth.pre", "# Main command: synth_1",
                      "# Hook point synth.post", "# Products", "# Reports",
                      "# Close / session handoff"),
            "opt": ("# Setup", "# Input: synth checkpoint", "# Hook point opt.pre",
                    "# Main command: opt_design", "# Hook point opt.post",
                    "# Products", "# Reports"),
            "place": ("# Setup", "# Input: opt checkpoint", "# Hook point place.pre",
                      "# Main command: place_design", "# Hook point place.post",
                      "# Products", "# Reports"),
            "phys_opt": ("# Setup", "# Input: place checkpoint", "# Hook point phys_opt.pre",
                         "# Main command: phys_opt_design", "# Hook point phys_opt.post",
                         "# Products", "# Reports"),
            "route": ("# Setup", "# Input: phys_opt checkpoint", "# Hook point route.pre",
                      "# Main command: route_design", "# Hook point route.post",
                      "# Products", "# Reports"),
            "bitstream": ("# Setup", "# Input: route checkpoint",
                          "# Hook point bitstream.pre: no hooks declared",
                          "# Main command and products",
                          "# Hook point bitstream.post: no hooks declared"),
        }
        for stage, labels in expected.items():
            text = self.text(stage)
            for label in labels:
                self.assertIn(label, text, (stage, label))
        hw = self.hw()
        self.assertIn("# Generator: dutchman_core.vivado.generate.generate_driver", hw.text)
        self.assertIn("#" * _BANNER_WIDTH, hw.text)
        self.assertIn("# Setup", hw.text)
        self.assertIn("# Main command: source stage scripts", hw.text)

    def test_empty_hook_banner_has_rules_above_and_below(self):
        rule = "#" * _BANNER_WIDTH
        lines = self.text("bitstream").splitlines()
        idx = lines.index("# Hook point bitstream.pre: no hooks declared")
        self.assertEqual(lines[idx - 1], rule)
        self.assertEqual(lines[idx + 1], "# Generator: dutchman_core.vivado.script.Script.hooks")
        self.assertEqual(lines[idx + 2], rule)

    def test_route_reads_phys_opt_when_enabled(self):
        self.assertIn(self.layout.checkpoint("phys_opt"), generate(self.layout, "route").inputs)

    def test_flat_stage_folders(self):
        # One active result per stage, each in its own folder; no attempt names.
        root = self.layout.root
        self.assertEqual(self.layout.checkpoint("place"), os.path.join(root, "place", "place.dcp"))
        self.assertEqual(self.layout.checkpoint("route"), os.path.join(root, "route", "route.dcp"))
        self.assertEqual(self.layout.bitstream, os.path.join(root, "bit", "top.bit"))
        self.assertEqual(self.layout.script("place"), os.path.join(root, "scripts", "place.tcl"))
        self.assertEqual(self.layout.session_log(RUN_ID, "hw"),
                         os.path.join(root, "logs", RUN_ID, "hw.log"))
        self.assertEqual(self.layout.driver(RUN_ID, "route"),
                         os.path.join(root, "scripts", RUN_ID, "route.tcl"))
        for sc in generate_all(self.layout):
            self.assertNotIn("attempt", sc.text.lower(), sc.path)
        self.assertTrue(self.layout.checkpoint("opt").endswith(os.path.join("opt", "opt.dcp")))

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
            self.assertNotIn("write_hw_platform", generate(layout, stage).text)

    def test_declared_outputs_are_the_required_products(self):
        for stage in stages_for(self.p):
            sc = generate(self.layout, stage)
            self.assertEqual(sc.outputs, tuple(p for _, p in required_products(self.layout, stage)))
        hw = self.hw()
        expected = tuple(o for st in stages_for(self.p) for o in generate(self.layout, st).outputs)
        self.assertEqual(hw.outputs, expected)
        self.assertEqual(len(set(hw.outputs)), len(hw.outputs))

    def test_every_report_is_written_and_checked_by_its_producer(self):
        for stage in ("synth", "opt", "place", "phys_opt", "route"):
            t = self.text(stage)
            for kind, path in required_products(self.layout, stage):
                if kind.startswith("report:"):
                    self.assertIn(f"-file {quote(path)}", t, (stage, kind))
            self.assertIn("Required report was not written", t, stage)
            self.assertLess(t.index("Required report was not written"), t.index("DUTCHMAN: "))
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
        self.assertNotIn(CHAIN_VAR + "]", t.split(line)[0].splitlines()[-1])  # unguarded
        # The chained design is closed by synth, so no later guard can skip the reopen.
        self.assertIn("\nclose_project\n", self.text("synth"))
        self.assertNotIn("close_project", t)

    def test_predecessors_follow_enabled_stages(self):
        L = self.layout
        self.assertEqual(generate(L, "route").inputs, (L.checkpoint("phys_opt"),))
        self.assertEqual(generate(L, "phys_opt").inputs, (L.checkpoint("place"),))
        self.assertEqual(generate(L, "bitstream").inputs, (L.checkpoint("route"),))
        cfg = FULL.replace("enabled = true", "enabled = false")
        p = load_project(self.project(config=cfg, files=()))
        off = VivadoPaths(os.path.join(self.root, "nophys"), p)
        self.assertNotIn("phys_opt", stages_for(p))
        # Disabling phys_opt in hw still permits an explicit make phys_opt.
        self.assertEqual(generate(off, "phys_opt").inputs, (off.checkpoint("place"),))
        self.assertEqual(generate(off, "route").inputs, (off.checkpoint("place"),))
        self.assertNotIn(os.path.join("phys_opt", ""), generate(off, "route").text)
        self.assertFalse(any("phys_opt" in o for sc in generate_all(off) for o in sc.outputs))

    def test_standalone_and_chained_scripts_share_products(self):
        # hw.tcl sources the same stage scripts, so it adds no products of its own.
        hw = self.hw()
        for stage in stages_for(self.p):
            self.assertIn(generate(self.layout, stage).path, hw.text)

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

    def test_hw_script_sources_every_stage_in_order(self):
        hw = self.hw()
        self.assertEqual(hw.path, os.path.join(self.layout.root, "scripts", RUN_ID, "hw.tcl"))
        self.assertIn(f"puts {quote(marker(RUN_ID, 'route', 'complete'))}", hw.text)
        sourced = [line for line in hw.text.splitlines() if line.startswith("source ")]
        self.assertEqual(len(sourced), len(stages_for(self.p)))
        for line, stage in zip(sourced, stages_for(self.p)):
            self.assertIn(generate(self.layout, stage).path.split(os.sep)[-1], line)
        self.assertIn(self.layout.checkpoint("route"), hw.outputs)
        self.assertIn(self.layout.bitstream, hw.outputs)

    def test_tcl_writes_no_session_driver(self):
        self.assertNotIn("hw", [s.stage for s in generate_all(self.layout)])
        cfg = FULL + "[build]\nhw_session = \"per_stage\"\n"
        p = load_project(self.project(config=cfg, files=()))
        stages = [s.stage for s in generate_all(VivadoPaths(os.path.join(self.root, "build"), p))]
        self.assertNotIn("hw", stages)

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
            first = [s.text for s in generate_all(VivadoPaths("/b", p))]
            second = [s.text for s in generate_all(VivadoPaths("/b", p))]
            self.assertEqual(first, second)
            for text in first:
                self.assertTrue(text.startswith(("# Dutchman stage:", "# Dutchman: make hw")))
                self.assertIn("Rerun by hand", text)


if __name__ == "__main__":
    unittest.main()


class ReferenceTclTests(unittest.TestCase):
    def test_blinky_reference_tcl_matches_generated_output(self):
        p = load_project(os.path.join(EXAMPLES, "blinky", "dutchman.toml"))
        layout = VivadoPaths(os.path.join(EXAMPLES, "build"), p)
        ref_dir = os.path.join(EXAMPLES, "reference-tcl", "blinky")
        for sc in generate_all(layout):
            rel = os.path.relpath(sc.path, os.path.join(layout.root, "scripts"))
            with open(os.path.join(ref_dir, rel), encoding="utf-8") as f:
                self.assertEqual(f.read(), sc.text.replace(REPO, "<repo>"), rel)

    def test_ps_gpio_reference_bitstream_has_no_timing_gate(self):
        path = os.path.join(EXAMPLES, "reference-tcl", "ps_gpio", "bitstream.tcl")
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
