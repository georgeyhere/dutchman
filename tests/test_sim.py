"""Tool-free tests for .f filelists and Verilator/XSim simulation support."""

import io
import os
import subprocess
import sys
import unittest
from pathlib import Path

from dutchman.shared.config import load_project
from dutchman.shared.errors import ConfigError
from dutchman.shared.results import FAILED, SUCCESS, load_build_state
from helpers import TempConsumer
from test_consumer_commands import ConsumerCmdBase

FAKE_VERILATOR = r"""#!/usr/bin/env python3
import os, stat, sys
from pathlib import Path

args = sys.argv[1:]
if os.environ.get("FAKE_CALLS"):
    with open(os.environ["FAKE_CALLS"], "a", encoding="utf-8") as fh:
        fh.write("verilator " + " ".join(args) + "\n")

if os.environ.get("FAKE_COMPILE_FAIL") == "1":
    print("Error: simulated compile failure")
    sys.exit(2)

mdir = args[args.index("-Mdir") + 1]
top = args[args.index("--top-module") + 1]
Path(mdir).mkdir(parents=True, exist_ok=True)
binary = Path(mdir) / f"V{top}"
binary.write_text(r'''#!/usr/bin/env python3
import os, sys, time
from pathlib import Path

plus = dict(a[1:].split("=", 1) for a in sys.argv[1:] if a.startswith("+") and "=" in a)
if os.environ.get("FAKE_CALLS"):
    with open(os.environ["FAKE_CALLS"], "a", encoding="utf-8") as fh:
        fh.write("sim " + " ".join(sys.argv[1:]) + "\n")

if "WAVES" in plus:
    Path(plus["WAVES"]).write_text("$end\n", encoding="utf-8")

test = plus.get("TEST")
if os.environ.get("FAKE_SLEEP"):
    time.sleep(float(os.environ["FAKE_SLEEP"]))
if os.environ.get("FAKE_NO_VERDICT") == "1":
    print("finished without verdict")
    sys.exit(0)
if os.environ.get("FAKE_FAIL_TEST") and test == os.environ["FAKE_FAIL_TEST"]:
    print(f"DUTCHMAN: FAIL {test} mismatch")
    sys.exit(0)
if test:
    print(f"DUTCHMAN: PASS {test}")
else:
    print("DUTCHMAN: PASS")
''', encoding="utf-8")
binary.chmod(binary.stat().st_mode | stat.S_IXUSR)
"""

FAKE_XVLOG = """\
#!/usr/bin/env python3
import os, sys
if os.environ.get("FAKE_CALLS"):
    with open(os.environ["FAKE_CALLS"], "a", encoding="utf-8") as fh:
        fh.write("xvlog " + " ".join(sys.argv[1:]) + "\\n")
"""

FAKE_XVHDL = """\
#!/usr/bin/env python3
import os, sys
if os.environ.get("FAKE_CALLS"):
    with open(os.environ["FAKE_CALLS"], "a", encoding="utf-8") as fh:
        fh.write("xvhdl " + " ".join(sys.argv[1:]) + "\\n")
"""

FAKE_XELAB = """\
#!/usr/bin/env python3
import os, sys
if os.environ.get("FAKE_CALLS"):
    with open(os.environ["FAKE_CALLS"], "a", encoding="utf-8") as fh:
        fh.write("xelab " + " ".join(sys.argv[1:]) + "\\n")
"""

FAKE_XSIM = """\
#!/usr/bin/env python3
import os, sys
from pathlib import Path

args = sys.argv[1:]
if os.environ.get("FAKE_CALLS"):
    with open(os.environ["FAKE_CALLS"], "a", encoding="utf-8") as fh:
        fh.write("xsim " + " ".join(args) + "\\n")

plus = {}
for idx, tok in enumerate(args):
    if tok == "-testplusarg" and idx + 1 < len(args) and "=" in args[idx + 1]:
        k, v = args[idx + 1].split("=", 1)
        plus[k] = v
if "WAVES" in plus:
    Path(plus["WAVES"]).write_text("$end\\n", encoding="utf-8")
test = plus.get("TEST")
if test:
    print(f"DUTCHMAN: PASS {test}")
else:
    print("DUTCHMAN: PASS")
"""


class SimConfigTests(TempConsumer):
    def test_rtl_only_sim_project_needs_no_device_or_vivado(self):
        self.write("prj/ip/rtl/dut.sv", "module dut; endmodule\n")
        self.write("prj/ip/sim/tb.sv", "module tb; endmodule\n")
        cfg = self.write(
            "prj/ip/dutchman.toml",
            """
name = "ip"
[sources]
rtl = ["rtl/dut.sv"]

[sim.unit]
simulator = "verilator"
top = "tb"
testbench = ["sim/tb.sv"]
tests = ["reset", "basic"]

[sim.unit.regressions]
smoke = ["reset"]
""",
        )
        project = load_project(cfg, operation="test")
        self.assertEqual(len(project.sims), 1)
        sim = project.sims[0]
        self.assertEqual(sim.name, "unit")
        self.assertEqual(sim.tests, ("reset", "basic"))
        self.assertEqual(sim.regressions, (("smoke", ("reset",)),))
        self.assertEqual([os.path.basename(p) for p in sim.rtl], ["dut.sv"])

    def test_invalid_sim_schema_and_regressions_are_rejected(self):
        self.write("prj/ip/sim/tb.sv", "module tb; endmodule\n")
        cfg = self.write(
            "prj/ip/dutchman.toml",
            """
name = "ip"
[sim.unit]
simulator = "bogus"
top = "tb"
testbench = ["sim/tb.sv"]
tests = ["a"]
timeout_s = 0

[sim.unit.regressions]
empty = []
bad = ["missing"]
""",
        )
        with self.assertRaises(ConfigError) as exc:
            load_project(cfg, operation="test")
        msg = str(exc.exception)
        self.assertIn("must be one of 'verilator', 'xsim'", msg)
        self.assertIn("timeout_s: must be at least 1", msg)
        self.assertIn("requires at least one test name", msg)
        self.assertIn("unknown test 'missing'", msg)


class SimRunnerTests(ConsumerCmdBase):
    def setUp(self):
        super().setUp()
        self.sim_bin = os.path.join(self._tmp, "simbin")
        os.makedirs(self.sim_bin)
        for name, script in (
            ("verilator", FAKE_VERILATOR),
            ("xvlog", FAKE_XVLOG),
            ("xvhdl", FAKE_XVHDL),
            ("xelab", FAKE_XELAB),
            ("xsim", FAKE_XSIM),
        ):
            path = Path(self.sim_bin, name)
            path.write_text(script, encoding="utf-8")
            path.chmod(0o755)
        self.calls_log = os.path.join(self._tmp, "sim_calls.log")
        self.project(
            "dsp",
            config="""
name = "dsp"
[device]
part = "xc7z020clg400-1"

[sources]
top = "top"
rtl = ["rtl/common.f", "rtl/top.sv"]

[sim.unit]
simulator = "verilator"
top = "tb_unit"
rtl = ["rtl/common.f"]
testbench = ["sim/helper.svh", "sim/tb_unit.sv"]
tests = ["reset", "math", "wrap"]
timeout_s = 10

[sim.unit.regressions]
smoke = ["reset", "wrap"]

[sim.pipe]
simulator = "xsim"
top = "tb_pipe"
rtl = ["rtl/common.f", "rtl/legacy.vhd"]
testbench = ["sim/tb_pipe.sv"]
timeout_s = 10
""",
        )
        for rel in (
            "rtl/defs.svh",
            "rtl/core.sv",
            "rtl/top.sv",
            "rtl/legacy.vhd",
            "sim/helper.svh",
            "sim/tb_unit.sv",
            "sim/tb_pipe.sv",
        ):
            self.write(f"prj/dsp/{rel}", f"// {rel}\n")
        self.write("prj/dsp/rtl/common.f", "+incdir+.\ncore.sv\ndefs.svh\n")

    def make(self, *args, env=None):
        if not any(a.startswith("PROJECT=") for a in args):
            args = (*args, "PROJECT=dsp")
        return self.run_make("-C", self.root, *args, env=env)

    def sim_env(self, **extra):
        env = {
            "PATH": self.sim_bin + os.pathsep + os.environ.get("PATH", ""),
            "FAKE_CALLS": self.calls_log,
        }
        env.update(extra)
        return env

    def calls(self):
        if not os.path.exists(self.calls_log):
            return []
        return Path(self.calls_log).read_text(encoding="utf-8").splitlines()

    def test_dry_run_and_generate_flow_sim_write_nothing_or_only_script(self):
        proc = self.make("test", "DRYRUN=1", env=self.sim_env())
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("RUN      sim:unit/reset (verilator, seed 1)", proc.stdout)
        self.assertIn("RUN      sim:pipe/default (xsim, seed 1)", proc.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.root, "build")))
        self.assertEqual(self.calls(), [])

        proc = self.make("generate", "FLOW=sim", "SIM=unit", "REGRESSION=smoke", env=self.sim_env())
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(os.path.isfile(os.path.join(self.build("dsp"), "scripts", "sim.py")))
        self.assertEqual(self.calls(), [])

    def test_verilator_regression_waves_and_clean_flow_sim(self):
        proc = self.make(
            "test",
            "SIM=unit",
            "REGRESSION=smoke",
            "SEED=42",
            "WAVES=1",
            env=self.sim_env(),
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS  unit/reset  (verilator, seed 42)", proc.stdout)
        self.assertIn("PASS  unit/wrap  (verilator, seed 42)", proc.stdout)
        self.assertIn("2 passed, 0 failed", proc.stdout)
        self.assertIn("waves.vcd", proc.stdout)

        # Compiled once, ran twice; header .svh files are excluded from positional sources.
        recorded = self.calls()
        verilator_calls = [c for c in recorded if c.startswith("verilator ")]
        sim_calls = [c for c in recorded if c.startswith("sim ")]
        self.assertEqual(len(verilator_calls), 1)
        self.assertIn("--trace", verilator_calls[0])
        self.assertNotIn("defs.svh", verilator_calls[0])
        self.assertNotIn("helper.svh", verilator_calls[0])
        self.assertEqual(len(sim_calls), 2)
        self.assertIn("+SEED=42", sim_calls[0])
        self.assertIn("+TEST=reset", sim_calls[0])
        self.assertIn("+TEST=wrap", sim_calls[1])

        state = load_build_state(self.build("dsp"))
        self.assertEqual(state["sim:unit:reset"].state, SUCCESS)
        self.assertEqual(state["sim:unit:wrap"].state, SUCCESS)

        # Scoped FLOW=sim clean removes sim artifacts and sim:* state only.
        proc = self.make("clean", "FLOW=sim", env=self.sim_env())
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.build("dsp"), "sim")))
        self.assertEqual(load_build_state(self.build("dsp")), {})

    def test_xsim_runs_mixed_vhdl_and_sv_and_verilator_rejects_vhdl(self):
        proc = self.make("test", "SIM=pipe", "WAVES=1", env=self.sim_env())
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS  pipe/default  (xsim, seed 1)", proc.stdout)
        recorded = self.calls()
        self.assertTrue(any(c.startswith("xvlog --sv ") for c in recorded))
        self.assertTrue(any(c.startswith("xvhdl ") and "legacy.vhd" in c for c in recorded))
        self.assertTrue(any(c.startswith("xelab tb_pipe -s dutchman_pipe -debug typical") for c in recorded))
        self.assertTrue(any(c.startswith("xsim dutchman_pipe -runall") for c in recorded))

        # Overriding SIMULATOR=verilator on a VHDL-containing set fails loudly.
        proc = self.make("test", "SIM=pipe", "SIMULATOR=verilator", env=self.sim_env())
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("VHDL sources require SIMULATOR=xsim", proc.stdout)

    def test_failure_continues_other_cases_and_missing_verdict_or_timeout_fails(self):
        proc = self.make(
            "test",
            "SIM=unit",
            "REGRESSION=smoke",
            env=self.sim_env(FAKE_FAIL_TEST="reset"),
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("FAIL  unit/reset", proc.stdout)
        self.assertIn("PASS  unit/wrap", proc.stdout)
        self.assertIn("1 passed, 1 failed", proc.stdout)
        self.assertIn("Replay with make test PROJECT=dsp SIM=unit SIMULATOR=verilator TEST=reset", proc.stdout)
        state = load_build_state(self.build("dsp"))
        self.assertEqual(state["sim:unit:reset"].state, FAILED)
        self.assertEqual(state["sim:unit:wrap"].state, SUCCESS)

        # Zero exit without explicit DUTCHMAN: PASS fails.
        proc = self.make("test", "TEST=math", env=self.sim_env(FAKE_NO_VERDICT="1"))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("missing pass verdict 'DUTCHMAN: PASS math'", proc.stdout)

        # Timeout kills the simulator and marks the case failed.
        self.project(
            "slow",
            config="""
name = "slow"
[sim.unit]
simulator = "verilator"
top = "tb_slow"
rtl = ["rtl/dut.sv"]
testbench = ["sim/tb_slow.sv"]
timeout_s = 1
""",
        )
        self.write("prj/slow/rtl/dut.sv", "// dut\n")
        self.write("prj/slow/sim/tb_slow.sv", "// tb\n")
        proc = self.make("test", "PROJECT=slow", env=self.sim_env(FAKE_SLEEP="2"))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("timeout after 1s", proc.stdout)

    def test_selector_validation_errors(self):
        for args, needle in (
            (("test", "TEST=reset", "REGRESSION=smoke", "SIM=unit"), "not both"),
            (("test", "REGRESSION=smoke"), "requires SIM="),
            (("test", "SEED=abc"), "non-negative integer"),
            (("test", "SIMULATOR=iverilog"), "Unknown SIMULATOR=iverilog"),
            (("test", "WAVES=maybe"), "WAVES= must be 0 or 1"),
            (("build", "FLOW=sim"), "Use make test"),
            (("test", "SIM=unknown"), "unknown simulation set"),
            (("test", "SIM=unit", "TEST=nope"), "unknown test 'nope'"),
            (("test", "SIM=unit", "REGRESSION=nope"), "unknown regression 'nope'"),
        ):
            with self.subTest(args=args):
                proc = self.make(*args, env=self.sim_env())
                self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
                self.assertIn(needle, proc.stderr)


if __name__ == "__main__":
    unittest.main()
