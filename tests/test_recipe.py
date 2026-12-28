"""Exercise saved and implicit recipes through the consumer Makefile."""

import io
from pathlib import Path

from helpers import cli
from dutchman.shared.errors import DutchmanError
from helpers import fake_dcp
from test_build import BuildCase
from test_requests import before_lock


class RecipeTests(BuildCase):
    def run_ok(self, *args):
        result = self.make(*args, env={"FAKE_TOUCH_ALL": "1"})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def test_generate_build_resume_and_clean(self):
        self.run_ok("generate", "STOP=synth")
        self.assertEqual(self.vivado_calls(), [])
        self.assertEqual(self.previewed_runs(self.request("build")), ["project", "synth"])
        self.run_ok("build")
        self.run_ok("build", "START=opt", "STOP=place")
        self.assertEqual(self.previewed_runs(self.request("build")), ["opt", "place"])
        self.run_ok("clean")
        self.assertEqual(self.previewed_runs(self.request("build"))[-1], "bitstream")

    def test_clean_checkpoint_start_and_other_build_root(self):
        flags = ["DUTCHMAN_BUILD_DIR=trial"]
        fake_dcp(str(Path(self.caller, "inputs/opt in.dcp")))
        self.run_ok("generate", "START=place", "STOP=route", "DCP=inputs/opt in.dcp", *flags)
        self.run_ok("build", *flags)
        self.assertTrue(Path(self.caller, "trial/alpha/route/route.dcp").is_file())
        self.assertFalse(Path(self.build("alpha")).exists())

    def test_invalid_ranges_and_preview_leave_no_files(self):
        before = self.snapshot()
        for flag in ("START=unknown", "START=route", "START=phys_opt"):
            self.assert_unchanged(before, self.make("generate", flag, "STOP=opt"), ok=False)
        self.assert_unchanged(before, self.make("build", "STOP=synth", "DRYRUN=1"), ok=True)

    def test_saved_range_checks_only_selected_hooks(self):
        self.project("alpha", extra='\n[route.hooks]\npre = ["missing.tcl"]\n')
        self.run_ok("generate", "STOP=synth")
        self.run_ok("build")
        self.assertEqual(len(self.vivado_calls()), 1)
        Path(self.calls_file).write_text("")
        before = self.snapshot()
        self.assert_unchanged(before, self.make("build", "STOP=route"), ok=False, needle="missing.tcl")

    def test_checkpoint_range_ignores_missing_project_sources(self):
        Path(self.root, "prj/alpha/rtl/top.v").unlink()
        fake_dcp(str(Path(self.caller, "opt.dcp")))
        self.run_ok("build", "START=place", "STOP=route", "DCP=opt.dcp")
        self.assertTrue(Path(self.build("alpha"), "route/route.dcp").is_file())

    def test_recipe_changed_before_lock(self):
        self.run_ok("generate", "STOP=synth")
        recipe = Path(self.build("alpha"), "scripts", "recipe.json")
        with before_lock(recipe.unlink), self.assertRaises(DutchmanError):
            cli.run_command(self.request("build"), io.StringIO(), self.environ())
        self.assertEqual(self.vivado_calls(), [])

    def test_partial_range_opens_one_input_and_preserves_selection(self):
        self.run_ok("generate", "START=place", "STOP=route")
        folder = Path(self.build("alpha"), "scripts")
        self.assertEqual([file.name for file in folder.glob("*.tcl")], ["build.tcl"])
        script = (folder / "build.tcl").read_text()
        self.assertEqual(script.count("\nopen_checkpoint "), 1)
        self.assertIn("opt/opt.dcp", script)
        self.assertLess(script.index("place_design"), script.index("route_design"))
        self.assertNotIn("write_bitstream", script)
        self.assertNotIn("launch_runs", script)

    def test_generate_then_build_uses_one_script_and_one_process(self):
        self.run_ok("generate", "STOP=synth")
        script = Path(self.build("alpha"), "scripts", "build.tcl")
        before = script.stat()
        self.run_ok("build")
        self.assertEqual(self.vivado_calls(), [str(script)])
        self.assertEqual(script.stat().st_mtime_ns, before.st_mtime_ns)

    def test_malformed_saved_recipe_blocks_launch(self):
        self.run_ok("generate")
        Path(self.build("alpha"), "scripts", "recipe.json").write_text("[]")
        before = self.snapshot()
        self.assert_unchanged(before, self.make("build"), ok=False, needle="Invalid recipe")
