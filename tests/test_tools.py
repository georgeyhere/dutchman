import os
import stat
import unittest

from dutchman import adapters
from dutchman.errors import ConfigError, DutchmanError
from dutchman.local import LocalSettings, load_local

from helpers import TempConsumer


def make_exe(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("#!/bin/sh\nexit 0\n")
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
    return path


class AdapterTests(TempConsumer):
    def test_unqualified_version_fails_clearly(self):
        with self.assertRaises(DutchmanError) as cm:
            adapters.adapter_for("2019.1")
        self.assertIn("not qualified", str(cm.exception))
        self.assertIn("2026.2", str(cm.exception))

    def test_2026_2_layout_under_install_root(self):
        exe = make_exe(os.path.join(self.root, "x", "2026.2", "Vivado", "bin", "vivado"))
        local = LocalSettings(install_root=os.path.join(self.root, "x"))
        self.assertEqual(adapters.resolve_executable("vivado", "2026.2", local, environ={}), exe)

    def test_env_wins_over_local_file(self):
        exe = make_exe(os.path.join(self.root, "env", "vivado"))
        local = LocalSettings(executables={"vivado": {"2026.2": "/nonexistent"}})
        got = adapters.resolve_executable("vivado", "2026.2", local,
                                          environ={"DUTCHMAN_VIVADO_2026_2": exe})
        self.assertEqual(got, exe)

    def test_not_found_says_what_to_set(self):
        with self.assertRaises(DutchmanError) as cm:
            adapters.resolve_executable("vivado", "2026.2", LocalSettings(),
                                        environ={"DUTCHMAN_XILINX_ROOT": "/nonexistent"})
        msg = str(cm.exception)
        self.assertIn("/nonexistent/2026.2/Vivado/bin/vivado", msg)
        self.assertIn("DUTCHMAN_VIVADO_2026_2", msg)

    def test_child_environment_drops_display(self):
        env = adapters.adapter_for("2026.2").child_environment({"DISPLAY": ":0", "A": "b"})
        self.assertEqual(env, {"A": "b"})

    def test_max_threads_clamped(self):
        a = adapters.adapter_for("2026.2")
        self.assertEqual((a.max_threads(1), a.max_threads(16)), (1, 8))

    def test_parse_timing_summary_uses_dash_row_columns(self):
        a = adapters.adapter_for("2026.2")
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
        self.assertEqual(a.parse_timing_summary(p), {"wns": 5.436, "whs": 0.252})

    def test_parse_timing_summary_negative_slack_and_missing_values(self):
        a = adapters.adapter_for("2026.2")
        neg = (
            "| Design Timing Summary\n"
            "| ---------------------\n"
            "    WNS(ns)      TNS(ns)  TNS Failing Endpoints  TNS Total Endpoints      WHS(ns)      THS(ns)\n"
            "    -------      -------  ---------------------  -------------------      -------      -------\n"
            "     -0.327      -28.484                     27                   27        0.248        0.000\n"
        )
        self.assertEqual(a.parse_timing_summary(self.write("neg.rpt", neg)),
                         {"wns": -0.327, "whs": 0.248})
        na = (
            "| Design Timing Summary\n"
            "| ---------------------\n"
            "    WNS(ns)      TNS(ns)      WHS(ns)      THS(ns)\n"
            "    -------      -------      -------      -------\n"
            "         NA           NA        0.100        0.000\n"
        )
        self.assertEqual(a.parse_timing_summary(self.write("na.rpt", na)), {"whs": 0.1})
        self.assertEqual(a.parse_timing_summary(self.write("empty.rpt", "no summary here\n")), {})
        self.assertEqual(a.parse_timing_summary(os.path.join(self.root, "missing.rpt")), {})


class LocalFileTests(TempConsumer):
    def test_reads_local_file(self):
        self.write(".dutchman.local.toml", '[tools]\ninstall_root = "/tools/Xilinx"\n'
                                           '[tools.vivado]\n"2026.2" = "/opt/v"\n')
        local = load_local(self.root)
        self.assertEqual(local.install_root, "/tools/Xilinx")
        self.assertEqual(local.explicit("vivado", "2026.2", environ={})[0], "/opt/v")

    def test_unknown_key_in_local_file(self):
        self.write(".dutchman.local.toml", '[tools]\ninstal_root = "/x"\n')
        with self.assertRaises(ConfigError):
            load_local(self.root)

    def test_absent_local_file_is_fine(self):
        self.assertIsNone(load_local(self.root).install_root)


if __name__ == "__main__":
    unittest.main()
