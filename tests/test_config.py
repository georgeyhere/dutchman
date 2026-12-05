import os
import unittest

from dutchman.config import load_project
from dutchman.errors import ConfigError

from helpers import EXAMPLES, MINIMAL, TempConsumer


class ConfigTests(TempConsumer):
    def problems(self, config, files=("rtl/top.v", "c/a.xdc")):
        path = self.project(config=config, files=files)
        with self.assertRaises(ConfigError) as cm:
            load_project(path)
        return cm.exception.problems

    def test_minimal_loads_with_defaults_and_absolute_paths(self):
        p = load_project(self.project())
        self.assertEqual(p.name, "demo")
        self.assertEqual(p.jobs, 4)
        self.assertTrue(p.require_timing_met)
        self.assertEqual(p.hw_session, "single")
        self.assertFalse(p.step("phys_opt").enabled)
        self.assertTrue(p.step("place").enabled)
        self.assertEqual(p.rtl, (os.path.join(self.root, "prj/demo/rtl/top.v"),))
        self.assertTrue(all(os.path.isabs(c) for c in p.constraints))

    def test_unknown_key_suggests_spelling(self):
        probs = self.problems(MINIMAL + '[place]\ndirectve = "Explore"\n')
        self.assertIn("[place] directve: unknown key (did you mean 'directive'?)", probs)

    def test_unknown_top_level_table(self):
        probs = self.problems(MINIMAL + '[plaec]\ndirective = "x"\n')
        self.assertTrue(any("plaec: unknown key (did you mean 'place'?)" in p for p in probs), probs)

    def test_missing_file_and_empty_glob_are_reported(self):
        probs = self.problems(MINIMAL.replace('"rtl/top.v"', '"rtl/top.v", "rtl/nope.v", "gen/*.sv"'))
        self.assertIn("[sources] rtl: file not found: rtl/nope.v", probs)
        self.assertIn("[sources] rtl: 'gen/*.sv' matches no files", probs)

    def test_all_problems_reported_together(self):
        cfg = MINIMAL.replace('part = "xc7z020clg400-1"', "part = 7") + "[build]\njobs = 0\n"
        probs = self.problems(cfg.replace('vivado = "2026.2"\n', ""))
        self.assertIn("[tools] vivado: is required", probs)
        self.assertIn("[device] part: must be a string, got an integer", probs)
        self.assertIn("[build] jobs: must be at least 1", probs)

    def test_hw_session_must_be_known(self):
        self.assertIn("[build] hw_session: must be one of 'single', 'per_stage'",
                      self.problems(MINIMAL + '[build]\nhw_session = "chained"\n'))

    def test_bool_is_not_an_integer(self):
        self.assertIn("[build] jobs: must be an integer, got true/false",
                      self.problems(MINIMAL + "[build]\njobs = true\n"))

    def test_invalid_toml(self):
        probs = self.problems("name = \n")
        self.assertTrue(probs[0].startswith("invalid TOML"))

    def test_bad_name(self):
        self.assertTrue(any("name: must start with a letter" in p
                            for p in self.problems(MINIMAL.replace('"demo"', '"9 demo"'))))

    def test_enabled_only_for_phys_opt(self):
        probs = self.problems(MINIMAL + "[route]\nenabled = false\n")
        self.assertIn("[route] enabled: is only allowed for phys_opt; route always runs", probs)

    def test_synth_args_use_vivado_property_names(self):
        p = load_project(self.project(config=MINIMAL + '[synth]\ndirective = "Default"\n'
                                      'resource_sharing = "auto"\nmore_options = "-verbose"\n'))
        self.assertEqual(dict(p.step("synth").args),
                         {"DIRECTIVE": "Default", "RESOURCE_SHARING": "auto",
                          "MORE OPTIONS": "-verbose"})

    def test_unknown_synth_arg(self):
        self.assertIn("[synth] resource_shareing: unknown key (did you mean 'resource_sharing'?)",
                      self.problems(MINIMAL + '[synth]\nresource_shareing = "auto"\n'))

    def test_hooks_must_exist_and_be_tcl(self):
        probs = self.problems(MINIMAL + '[place]\nhooks.pre = ["t/missing.tcl", "rtl/top.v"]\n')
        self.assertIn("[place.hooks] pre: file not found: t/missing.tcl", probs)
        self.assertTrue(any("unsupported extension" in p for p in probs), probs)

    def test_block_design_forms(self):
        cfg = MINIMAL.replace('rtl = ["rtl/top.v"]',
                              'block_designs = ["bd/a.tcl", { script = "bd/b.tcl", format = "authored" }]')
        p = load_project(self.project(config=cfg, files=("bd/a.tcl", "bd/b.tcl", "c/a.xdc")))
        self.assertEqual([b.format for b in p.block_designs], ["exported", "authored"])

    def test_bad_block_design_format(self):
        cfg = MINIMAL.replace('rtl = ["rtl/top.v"]', 'block_designs = [{ script = "bd/a.tcl", format = "x" }]')
        self.assertIn("[sources.block_designs.1] format: must be 'exported' or 'authored'",
                      self.problems(cfg, files=("bd/a.tcl", "c/a.xdc")))

    def test_sources_must_declare_something(self):
        probs = self.problems(MINIMAL.replace('rtl = ["rtl/top.v"]\n', ""))
        self.assertIn("[sources]: declares no rtl, ip or block_designs", probs)

    def test_apps_need_platform(self):
        cfg = MINIMAL + '[apps.hello]\nsources = ["sw/*.c"]\n'
        self.assertIn("apps: need a [platform] table",
                      self.problems(cfg, files=("rtl/top.v", "c/a.xdc", "sw/main.c")))

    def test_repository_folders_must_exist(self):
        self.assertIn("[repositories] ip: folder not found: ../ip",
                      self.problems(MINIMAL + '[repositories]\nip = ["../ip"]\n'))

    def test_constraint_order_is_kept(self):
        cfg = MINIMAL.replace('["c/a.xdc"]', '["c/z.xdc", "c/a.xdc"]')
        p = load_project(self.project(config=cfg, files=("rtl/top.v", "c/a.xdc", "c/z.xdc")))
        self.assertEqual([os.path.basename(c) for c in p.constraints], ["z.xdc", "a.xdc"])


class ExampleConfigTests(unittest.TestCase):
    def test_blinky_example_loads(self):
        p = load_project(os.path.join(EXAMPLES, "blinky/dutchman.toml"))
        self.assertTrue(p.step("phys_opt").enabled)
        self.assertEqual(len(p.step("place").hooks.pre), 1)
        self.assertEqual(len(p.constraints), 2)


if __name__ == "__main__":
    unittest.main()
