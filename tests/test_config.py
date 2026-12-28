import os
import unittest

from dutchman.shared.config import load_project, read_manifest, validate_manifest_schema
from dutchman.shared.errors import ConfigError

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
        self.assertIn("[device] part: must be a string, got an integer", probs)
        self.assertIn("[build] jobs: must be at least 1", probs)

    def test_vivado_release_is_optional(self):
        path = self.project(config=MINIMAL.replace('vivado = "2026.2"',''))
        self.assertEqual(load_project(path).name, "demo")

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

    def test_platform_rejects_persistent_xsa_and_unsafe_cpu(self):
        cfg = MINIMAL + '[platform]\ncpu = "../cpu"\nxsa = "old.xsa"\n'
        errors = self.problems(cfg)
        self.assertIn("[platform] xsa: is obsolete. Use FLOW=sw XSA=<file> instead.", errors)
        self.assertIn("[platform] cpu: must be a processor name", errors)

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

    def test_source_globs_sort_matches_and_keep_first_occurrence(self):
        cfg = MINIMAL.replace('["rtl/top.v"]', '["rtl/z.v", "rtl/*.v", "rtl/a.v"]')
        project = load_project(
            self.project(config=cfg, files=("rtl/z.v", "rtl/b.v", "rtl/a.v", "c/a.xdc"))
        )
        self.assertEqual([os.path.basename(path) for path in project.rtl], ["z.v", "a.v", "b.v"])

    def test_sections_aggregate_problems_in_read_order(self):
        cfg = (
            MINIMAL.replace('"c/a.xdc"', '"missing.xdc"')
            + """
[place.hooks]
pre = ["missing.tcl"]
[platform.bsp]
option = []
[apps.console]
sources = ["missing.c"]
"""
        )
        self.assertEqual(
            self.problems(cfg),
            [
                "[sources] constraints: file not found: missing.xdc",
                "[place.hooks] pre: file not found: missing.tcl",
                "[platform] cpu: is required",
                "[platform.bsp] option: must be a string, integer or true/false, got a list",
                "[apps.console] sources: file not found: missing.c",
            ],
        )

    def test_obsolete_quality_table_fails_with_migration_guidance(self):
        for body in ("[quality]\nrequire_timing_met = true\n",
                     "[quality]\nrequire_timing_met = false\n",
                     "[quality]\n"):
            with self.subTest(body=body):
                probs = self.problems(MINIMAL + body)
                self.assertTrue(any("quality: is obsolete" in p and "Remove [quality]" in p
                                    and "require_timing_met" in p for p in probs), probs)
        path = self.project(config=MINIMAL + "[quality]\nrequire_timing_met = false\n")
        for op in ("hw", "route", "discovery"):
            with self.subTest(op=op), self.assertRaisesRegex(ConfigError, "quality: is obsolete"):
                load_project(path, operation=op)


class ExampleConfigTests(unittest.TestCase):
    def test_blinky_example_loads(self):
        p = load_project(os.path.join(EXAMPLES, "blinky/dutchman.toml"))
        self.assertTrue(p.step("phys_opt").enabled)
        self.assertEqual(len(p.step("place").hooks.pre), 1)
        self.assertEqual(len(p.constraints), 2)


class OperationConfigTests(TempConsumer):
    def test_discovery_skips_path_checks_across_sections(self):
        cfg = (
            MINIMAL
            + """
[phys_opt.hooks]
pre = ["hooks/*.tcl"]
[platform]
[apps.console]
sources = ["src/*.c"]
include = ["missing-include"]
"""
        )
        path = self.project(config=cfg, files=())
        validate_manifest_schema(path, read_manifest(path))
        with self.assertRaises(ConfigError) as cm:
            load_project(path, operation="phys_opt")
        self.assertEqual(
            cm.exception.problems,
            [
                "[phys_opt] enabled: stage 'phys_opt' is disabled in the config",
            ],
        )

    def test_missing_app_source_does_not_block_hardware(self):
        cfg = MINIMAL.replace('[device]', 'vitis = "2026.2"\n[device]') + """
[platform]
cpu = "ps7_cortexa9_0"
[apps.console]
sources = ["src/missing.c"]
"""
        path = self.project(config=cfg)
        self.assertEqual(load_project(path, operation="hw").name, "demo")
        for operation in ("sw", "all"):
            with self.subTest(operation=operation), self.assertRaisesRegex(ConfigError, "missing.c"):
                load_project(path, operation=operation)

    def test_only_board_users_need_board_repositories(self):
        cfg = MINIMAL + '[repositories]\nboards = ["missing-boards"]\n'
        path = self.project(config=cfg)
        self.assertEqual(load_project(path, operation="hw").board_repos, ())
        path = self.project(config=cfg.replace("[sources]", 'board_part = "vendor:board:part:1.0"\n[sources]'))
        with self.assertRaisesRegex(ConfigError, "missing-boards"):
            load_project(path, operation="hw")

    def test_route_and_clean_do_not_require_project_sources(self):
        cfg = MINIMAL + '[project.hooks]\npre = ["missing-project.tcl"]\n'
        cfg += '[route.hooks]\npost = ["hooks/route.tcl"]\n'
        cfg += '[phys_opt.hooks]\npre = ["unused.tcl"]\n'
        path = self.project(config=cfg, files=("hooks/route.tcl",))
        self.assertEqual(load_project(path, operation="clean").name, "demo")
        route = load_project(path, operation="route")
        self.assertEqual(route.step("route").hooks.post,
                         (os.path.join(os.path.dirname(path), "hooks/route.tcl"),))
        with self.assertRaisesRegex(ConfigError, "missing-project.tcl"):
            load_project(path, operation="project")
        with self.assertRaisesRegex(ConfigError, "is disabled"):
            load_project(path, operation="phys_opt")
        os.remove(route.step("route").hooks.post[0])
        with self.assertRaisesRegex(ConfigError, "hooks/route.tcl"):
            load_project(path, operation="route")

    def test_unknown_keys_are_errors_even_in_inactive_sections(self):
        path = self.project(config=MINIMAL + '[apps.console]\nsorce = ["missing.c"]\n')
        with self.assertRaisesRegex(ConfigError, "sorce: unknown key"):
            load_project(path, operation="hw")

    def test_globs_work_when_project_folder_contains_glob_metacharacters(self):
        shared = self.write("shared/sub/extra.sv", "module extra; endmodule\n")
        cfg = MINIMAL.replace('"rtl/top.v"', '"rtl/*.v", "../../shared/**/*.sv"')
        path = self.project("prj/demo [x]", config=cfg, files=("rtl/top.v", "c/a.xdc"))
        for operation in (None, "clean"):
            with self.subTest(operation=operation):
                project = load_project(path, operation=operation)
                self.assertEqual(
                    project.rtl,
                    (os.path.join(os.path.dirname(path), "rtl", "top.v"), os.path.normpath(shared)),
                )

    def test_bit_requires_top_while_route_does_not(self):
        cfg = MINIMAL.replace('top = "top"\n', "")
        path = self.project(config=cfg)
        self.assertEqual(load_project(path, operation="route").name, "demo")
        for operation in ("bit", "bitstream"):
            with self.subTest(operation=operation), self.assertRaisesRegex(
                ConfigError, r"\[sources\] top: is required"
            ):
                load_project(path, operation=operation)

    def test_software_only_does_not_require_hardware_inputs(self):
        path = self.project(config="""
name = "demo"
[tools]
vitis = "2026.2"
[platform]
cpu = "ps7_cortexa9_0"
[apps.console]
sources = ["main.c"]
""", files=("main.c",))
        self.assertEqual(load_project(path, operation="sw").apps[0].name, "console")
        with self.assertRaisesRegex(ConfigError, "part: is required"):
            load_project(path, operation="all")


if __name__ == "__main__":
    unittest.main()
