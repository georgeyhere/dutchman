import os
import unittest

from helpers import TempConsumer

from dutchman.vivado.reports import parse_timing_summary
from dutchman.vivado.run import child_environment


class ToolTests(TempConsumer):
    def test_child_environment_drops_display(self):
        env = child_environment({"DISPLAY": ":0", "A": "b"})
        self.assertEqual(env, {"A": "b"})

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
        self.assertEqual(
            parse_timing_summary(p),
            {"wns": 5.436, "whs": 0.252, "wpws": 3.5, "met": True},
        )

    def test_parse_timing_summary_pulse_width_only_failure(self):
        report = (
            "| Design Timing Summary\n"
            "| ---------------------\n"
            "    WNS(ns)      TNS(ns)  TNS Failing Endpoints  TNS Total Endpoints      WHS(ns)      THS(ns)  THS Failing Endpoints  THS Total Endpoints     WPWS(ns)     TPWS(ns)  TPWS Failing Endpoints  TPWS Total Endpoints\n"
            "    -------      -------  ---------------------  -------------------      -------      -------  ---------------------  -------------------     --------     --------  ----------------------  --------------------\n"
            "      0.216        0.000                      0                27309        0.051        0.000                      0                27233       -0.489       -0.489                       1                 13037\n"
            "\n"
            "Timing constraints are not met.\n"
        )
        p = self.write("pw_fail.rpt", report)
        self.assertEqual(
            parse_timing_summary(p),
            {"wns": 0.216, "whs": 0.051, "wpws": -0.489, "met": False},
        )

    def test_parse_timing_summary_uses_report_status_not_rounded_slack(self):
        rounded = (
            "| Design Timing Summary\n"
            "| ---------------------\n"
            "    WNS(ns)      TNS(ns)  TNS Failing Endpoints  TNS Total Endpoints      WHS(ns)      THS(ns)  THS Failing Endpoints  THS Total Endpoints     WPWS(ns)     TPWS(ns)  TPWS Failing Endpoints  TPWS Total Endpoints\n"
            "    -------      -------  ---------------------  -------------------      -------      -------  ---------------------  -------------------     --------     --------  ----------------------  --------------------\n"
            "      0.000        0.000                      0                   10        0.000        0.000                      0                   10        0.000        0.000                       1                    10\n"
            "\n"
            "Timing constraints are not met.\n"
        )
        self.assertEqual(
            parse_timing_summary(self.write("rounded.rpt", rounded)),
            {"wns": 0.0, "whs": 0.0, "wpws": 0.0, "met": False},
        )

        no_status_line = rounded.replace("Timing constraints are not met.\n", "")
        self.assertEqual(
            parse_timing_summary(self.write("no_status.rpt", no_status_line)),
            {"wns": 0.0, "whs": 0.0, "wpws": 0.0, "met": False},
        )

        no_status_no_fail = no_status_line.replace(
            "                       1", "                       0"
        )
        self.assertEqual(
            parse_timing_summary(self.write("unknown.rpt", no_status_no_fail)),
            {"wns": 0.0, "whs": 0.0, "wpws": 0.0},
        )

    def test_parse_timing_summary_stops_status_scan_at_next_section(self):
        table = (
            "| Design Timing Summary\n"
            "| ---------------------\n"
            "    WNS(ns)      TNS(ns)  TNS Failing Endpoints  TNS Total Endpoints      WHS(ns)      THS(ns)  THS Failing Endpoints  THS Total Endpoints     WPWS(ns)     TPWS(ns)  TPWS Failing Endpoints  TPWS Total Endpoints\n"
            "    -------      -------  ---------------------  -------------------      -------      -------  ---------------------  -------------------     --------     --------  ----------------------  --------------------\n"
            "      0.216        0.000                      0                   10        0.051        0.000                      0                   10        0.538        0.000                       0                    10\n"
            "\n"
        )
        after_rule = (
            table
            + "------------------------------------------------------------------------------------------------\n"
            "| Clock Summary\n"
            "All user specified timing constraints are met.\n"
        )
        after_pipe = table + "| Clock Summary\nTiming constraints are not met.\n"
        self.assertEqual(
            parse_timing_summary(self.write("after_rule.rpt", after_rule)),
            {"wns": 0.216, "whs": 0.051, "wpws": 0.538},
        )
        self.assertEqual(
            parse_timing_summary(self.write("after_pipe.rpt", after_pipe)),
            {"wns": 0.216, "whs": 0.051, "wpws": 0.538},
        )

    def test_parse_timing_summary_negative_slack_and_missing_values(self):
        neg = (
            "| Design Timing Summary\n"
            "| ---------------------\n"
            "    WNS(ns)      TNS(ns)  TNS Failing Endpoints  TNS Total Endpoints      WHS(ns)      THS(ns)\n"
            "    -------      -------  ---------------------  -------------------      -------      -------\n"
            "     -0.327      -28.484                     27                   27        0.248        0.000\n"
        )
        self.assertEqual(
            parse_timing_summary(self.write("neg.rpt", neg)),
            {"wns": -0.327, "whs": 0.248, "met": False},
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
