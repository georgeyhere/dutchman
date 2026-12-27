import os
import stat
import unittest
from dataclasses import replace

from helpers import TempConsumer, vendor_root

from dutchman_core.shared.config import load_project
from dutchman_core.shared.errors import DutchmanError
from dutchman_core.vivado.generate import generate
from dutchman_core.vivado.installation import resolve_executable
from dutchman_core.vivado.paths import VivadoPaths
from dutchman_core.vivado.reports import parse_timing_summary
from dutchman_core.vivado.run import child_environment


def make_exe(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("#!/bin/sh\nexit 0\n")
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
    return path


class ToolTests(TempConsumer):
    def test_matching_unqualified_installation_is_usable(self):
        exe = make_exe(os.path.join(self.root, "bin", "vivado"))
        env = {"XILINX_VIVADO": vendor_root(exe, "2025.1")}
        self.assertEqual(resolve_executable("vivado", "2025.1", env), exe)

    def test_sourced_vendor_roots(self):
        for tool in ("vivado", "vitis"):
            exe = make_exe(os.path.join(self.root, "vendor tools", tool, "bin", tool))
            env = {"XILINX_" + tool.upper(): vendor_root(exe)}
            self.assertEqual(resolve_executable(tool, "2026.2", env), exe)

    def test_missing_or_relative_root_is_refused(self):
        for root in ("", "./tools"):
            with self.assertRaisesRegex(DutchmanError, "XILINX_VIVADO"):
                resolve_executable("vivado", "2026.2", {"XILINX_VIVADO": root})

    def test_wrong_version_is_refused(self):
        exe = make_exe(os.path.join(self.root, "bin", "vivado"))
        with self.assertRaisesRegex(DutchmanError, "found 2025.2"):
            resolve_executable("vivado", "2026.2", {"XILINX_VIVADO": vendor_root(exe, "2025.2")})

    def test_setup_is_never_loaded_implicitly(self):
        self.write("setup.env", "exit 1")
        self.write(".dutchman.local.toml", "invalid TOML")
        with self.assertRaisesRegex(DutchmanError, "source|Source"):
            resolve_executable("vivado", "2026.2", {})

    def test_missing_executable_after_version_check(self):
        root = vendor_root(os.path.join(self.root, "bin", "vivado"))
        with self.assertRaisesRegex(DutchmanError, "bin/vivado"):
            resolve_executable("vivado", "2026.2", {"XILINX_VIVADO": root})

    def test_metadata_is_read_without_execution(self):
        exe = make_exe(os.path.join(self.root, "bin", "vivado"))
        root = vendor_root(exe)
        sentinel = os.path.join(root, "executed")
        self.write("data/version.sh", f'touch "{sentinel}"')
        with self.assertRaisesRegex(DutchmanError, "unknown"):
            resolve_executable("vivado", "2026.2", {"XILINX_VIVADO": root})
        self.assertFalse(os.path.exists(sentinel))

    def test_child_environment_drops_display(self):
        env = child_environment({"DISPLAY": ":0", "A": "b"})
        self.assertEqual(env, {"A": "b"})

    def test_max_threads_clamped(self):
        project = load_project(self.project())
        for jobs, expected in [(1, 1), (16, 8)]:
            paths = VivadoPaths(self.root, replace(project, jobs=jobs))
            self.assertIn(
                f"set_param general.maxThreads {expected}\n", generate(paths, "project").text
            )

    def test_ambiguous_metadata_is_refused_even_for_unqualified_release(self):
        exe = make_exe(os.path.join(self.root, "bin", "vivado"))
        root = vendor_root(exe, "2025.1")
        with open(os.path.join(root, "data", "version.sh"), "a") as metadata:
            metadata.write("XILINX_VERSION_DEFAULT=2025.1\n")
        with self.assertRaisesRegex(DutchmanError, "found unknown"):
            resolve_executable("vivado", "2025.1", {"XILINX_VIVADO": root})

    def test_parse_timing_summary_uses_dash_row_columns(self):
        report = (
            "------------------------------------------------------------------------------------------------\n"
            "| Design Timing Summary\n"
            "| ---------------------\n"
            "------------------------------------------------------------------------------------------------\n"
            "\n"
            "    WNS(ns)      TNS(ns)  TNS Failing Endpoints  TNS Total Endpoints      WHS(ns)      THS(ns)  THS Failing Endpoints  THS Total Endpoints     WPWS(ns)     TPWS(ns)  TPWS Failing Endpoints  TPWS Total Endpoints\n"
            "    -------      -------  ---------------------  -------------------      -------      -------  ---------------------  -------------------     --------     --------  ----------------------  --------------------\n"
            "      5.436        0.000                      0                   27        0.252        0.000                      0                   27        3.500        0.000                       0                    28\n"
            "\n"
            "All user specified timing constraints are met.\n"
        )
        p = self.write("route_timing.rpt", report)
        self.assertEqual(parse_timing_summary(p), {"wns": 5.436, "whs": 0.252})

    def test_parse_timing_summary_negative_slack_and_missing_values(self):
        neg = (
            "| Design Timing Summary\n"
            "| ---------------------\n"
            "    WNS(ns)      TNS(ns)  TNS Failing Endpoints  TNS Total Endpoints      WHS(ns)      THS(ns)\n"
            "    -------      -------  ---------------------  -------------------      -------      -------\n"
            "     -0.327      -28.484                     27                   27        0.248        0.000\n"
        )
        self.assertEqual(
            parse_timing_summary(self.write("neg.rpt", neg)), {"wns": -0.327, "whs": 0.248}
        )
        na = (
            "| Design Timing Summary\n"
            "| ---------------------\n"
            "    WNS(ns)      TNS(ns)      WHS(ns)      THS(ns)\n"
            "    -------      -------      -------      -------\n"
            "         NA           NA        0.100        0.000\n"
        )
        self.assertEqual(parse_timing_summary(self.write("na.rpt", na)), {"whs": 0.1})
        self.assertEqual(parse_timing_summary(self.write("empty.rpt", "no summary here\n")), {})
        self.assertEqual(parse_timing_summary(os.path.join(self.root, "missing.rpt")), {})


if __name__ == "__main__":
    unittest.main()
