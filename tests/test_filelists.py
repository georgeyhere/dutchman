"""Tool-free tests for .f HDL filelist expansion."""

import os
import unittest

from dutchman.shared.build_directory import project_inputs
from dutchman.shared.config import load_project
from dutchman.shared.errors import ConfigError
from dutchman.vivado.generate import generate as generate_vivado
from dutchman.vivado.paths import VivadoPaths
from helpers import TempConsumer


class FilelistTests(TempConsumer):
    def test_filelist_expands_nested_globs_comments_and_incdir(self):
        self.write("prj/demo/rtl/common/defs.svh", "`define WIDTH 4\n")
        self.write("prj/demo/rtl/common/pkg.sv", "package p; endpackage\n")
        self.write(
            "prj/demo/rtl/common/common.f",
            "# shared types\n+incdir+.\npkg.sv  // compile first\ndefs.svh\n",
        )
        self.write("prj/demo/rtl/block/a.sv", "module a; endmodule\n")
        self.write("prj/demo/rtl/block/b.sv", "module b; endmodule\n")
        self.write("prj/demo/rtl/block/block.f", "-f ../common/common.f\n*.sv\n")
        self.write("prj/demo/rtl/top.sv", "module top; endmodule\n")
        self.write("prj/demo/c/a.xdc", "# pin\n")
        cfg = self.write(
            "prj/demo/dutchman.toml",
            """
name = "demo"
[device]
part = "xc7z020clg400-1"
[sources]
top = "top"
rtl = ["rtl/block/block.f", "rtl/top.sv"]
constraints = ["c/a.xdc"]
""",
        )
        project = load_project(cfg)
        rels = [os.path.relpath(p, project.root) for p in project.rtl]
        self.assertEqual(
            rels,
            [
                "rtl/common/pkg.sv",
                "rtl/common/defs.svh",
                "rtl/block/a.sv",
                "rtl/block/b.sv",
                "rtl/top.sv",
            ],
        )
        self.assertEqual(
            [os.path.relpath(d, project.root) for d in project.rtl_include],
            ["rtl/common"],
        )
        self.assertEqual(
            sorted(os.path.relpath(p, project.root) for p in project.filelists),
            ["rtl/block/block.f", "rtl/common/common.f"],
        )
        recipe = generate_vivado(
            VivadoPaths(os.path.join(self.root, "build"), project), ("project",)
        )
        self.assertIn("set ::dutchman::cfg(include_dirs)", recipe.text)
        self.assertIn("set_property include_dirs $cfg(include_dirs)", recipe.text)
        files, folders = project_inputs(project)
        self.assertIn(os.path.realpath(os.path.join(project.root, "rtl/common/pkg.sv")), files)
        self.assertIn(os.path.realpath(os.path.join(project.root, "rtl/block/block.f")), files)
        self.assertIn(os.path.realpath(os.path.join(project.root, "rtl/common")), folders)

    def test_filelist_cycle_and_bad_option_are_rejected(self):
        self.write("prj/demo/rtl/a.f", "-f b.f\n")
        self.write("prj/demo/rtl/b.f", "a.f\n+badflag\n")
        cfg = self.write(
            "prj/demo/dutchman.toml",
            """
name = "demo"
[device]
part = "xc7z020clg400-1"
[sources]
top = "top"
rtl = ["rtl/a.f"]
""",
        )
        with self.assertRaises(ConfigError) as exc:
            load_project(cfg)
        msg = str(exc.exception)
        self.assertIn("filelist cycle", msg)
        self.assertIn("unsupported filelist option '+badflag'", msg)


if __name__ == "__main__":
    unittest.main()
