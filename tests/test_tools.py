import os
import unittest
from dataclasses import replace

from helpers import TempConsumer

from dutchman.shared.config import load_project
from dutchman.vivado.generate import generate

from dutchman.vivado.paths import VivadoPaths
from dutchman.vivado.reports import parse_timing_summary
from dutchman.vivado.run import child_environment


class ToolTests(TempConsumer):
    def test_child_environment_drops_display(self):
        env = child_environment({"DISPLAY": ":0", "A": "b"})
        self.assertEqual(env, {"A": "b"})

    def test_max_threads_clamped(self):
        project = load_project(self.project())
        for jobs, expected in [(1, 1), (16, 8)]:
            paths = VivadoPaths(self.root, replace(project, jobs=jobs))
            self.assertIn(
                f"set_param general.maxThreads {expected}\n", generate(paths, ("project",)).text
            )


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
