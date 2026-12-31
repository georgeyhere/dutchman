"""Tool-free tests for the Vivado XSim backend and mixed-simulator projects."""

import os
import subprocess
import unittest
from pathlib import Path

from dutchman.shared.results import FAILED, SUCCESS, load_build_state
from test_consumer_commands import ConsumerCmdBase
from test_verilator import FAKE_VERILATOR

FAKE_XVLOG = r"""#!/usr/bin/env python3
import os, sys
if os.environ.get("FAKE_CALLS"):
    with open(os.environ["FAKE_CALLS"], "a", encoding="utf-8") as fh:
        fh.write("xvlog " + " ".join(sys.argv[1:]) + "\n")
if os.environ.get("FAKE_XVLOG_FAIL") == "1":
    print("ERROR: [VRFC 10-1] simulated xvlog error")
    sys.exit(1)
"""

FAKE_XVHDL = r"""#!/usr/bin/env python3
import os, sys
if os.environ.get("FAKE_CALLS"):
    with open(os.environ["FAKE_CALLS"], "a", encoding="utf-8") as fh:
        fh.write("xvhdl " + " ".join(sys.argv[1:]) + "\n")
if os.environ.get("FAKE_XVHDL_FAIL") == "1":
    print("ERROR: simulated xvhdl error")
    sys.exit(1)
"""

FAKE_XELAB = r"""#!/usr/bin/env python3
import os, sys
if os.environ.get("FAKE_CALLS"):
    with open(os.environ["FAKE_CALLS"], "a", encoding="utf-8") as fh:
        fh.write("xelab " + " ".join(sys.argv[1:]) + "\n")
if os.environ.get("FAKE_XELAB_FAIL") == "1":
    print("ERROR: [VRFC 10-2] simulated xelab error")
    sys.exit(1)
"""

FAKE_XSIM = r"""#!/usr/bin/env python3
import os, sys, time
from pathlib import Path

args = sys.argv[1:]
if os.environ.get("FAKE_CALLS"):
    with open(os.environ["FAKE_CALLS"], "a", encoding="utf-8") as fh:
        fh.write("xsim " + " ".join(args) + "\n")

plus = {}
wdb = None
for idx, arg in enumerate(args):
    if arg == "-testplusarg" and idx + 1 < len(args) and "=" in args[idx + 1]:
        k, v = args[idx + 1].split("=", 1)
        plus[k] = v
    elif arg == "-wdb" and idx + 1 < len(args):
        wdb = args[idx + 1]

if wdb:
    Path(wdb).write_text("WDB\n", encoding="utf-8")

if os.environ.get("FAKE_SLEEP"):
    time.sleep(float(os.environ["FAKE_SLEEP"]))
if os.environ.get("FAKE_VHDL_FAILURE") == "1":
    print("Failure: simulated VHDL assertion failure")
    print("DUTCHMAN: PASS boot")
    sys.exit(0)
if os.environ.get("FAKE_NO_VERDICT") == "1":
    print("finished without verdict")
    sys.exit(0)
test = plus.get("TEST")
if os.environ.get("FAKE_FAIL_TEST") and test == os.environ["FAKE_FAIL_TEST"]:
    print(f"DUTCHMAN: FAIL {test} mismatch")
    sys.exit(0)
if test:
    print(f"DUTCHMAN: PASS {test}")
else:
    print("DUTCHMAN: PASS")
"""


class XSimRunnerTests(ConsumerCmdBase):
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
            exe = Path(self.sim_bin, name)
            exe.write_text(script, encoding="utf-8")
            exe.chmod(0o755)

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
tests = ["reset", "wrap"]
timeout_s = 10

[sim.pipe]
simulator = "xsim"
top = "tb_pipe"
rtl = ["rtl/common.f", "rtl/legacy.v", "rtl/legacy.vhd"]
testbench = ["sim/helper.svh", "sim/tb_pipe.sv"]
tests = ["boot", "burst"]
timeout_s = 10

[sim.pipe.regressions]
smoke = ["boot"]
""",
        )
        for rel in (
            "rtl/defs.svh",
            "rtl/core.sv",
            "rtl/top.sv",
            "rtl/legacy.v",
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

    def test_xsim_runs_mixed_v_sv_vhdl_with_wdb_waves_and_clears_stale_xsim_dir(self):
        stale = Path(self.build("dsp"), "sim", "pipe", "xsim_waves", "xsim.dir", "stale.txt")
        # Create a valid owned build workspace first via generate.
        proc = self.make("generate", "FLOW=sim", "SIM=pipe", "WAVES=1", env=self.sim_env())
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        stale.parent.mkdir(parents=True, exist_ok=True)
        stale.write_text("stale\n", encoding="utf-8")

        proc = self.make(
            "test",
            "SIM=pipe",
            "REGRESSION=smoke",
            "SEED=7",
            "WAVES=1",
            env=self.sim_env(),
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS  pipe/boot  (xsim, seed 7)", proc.stdout)
        self.assertIn("1 passed, 0 failed", proc.stdout)
        self.assertIn("waves.wdb", proc.stdout)
        self.assertFalse(stale.exists())

        recorded = self.calls()
        xvlog_calls = [c for c in recorded if c.startswith("xvlog ")]
        xvhdl_calls = [c for c in recorded if c.startswith("xvhdl ")]
        xelab_calls = [c for c in recorded if c.startswith("xelab ")]
        xsim_calls = [c for c in recorded if c.startswith("xsim ")]

        # .v compiled without -sv, .sv compiled with -sv; headers excluded.
        self.assertEqual(len(xvlog_calls), 2)
        self.assertIn("-relax -nolog", xvlog_calls[0])
        self.assertNotIn(" -sv ", xvlog_calls[0])
        self.assertIn("legacy.v", xvlog_calls[0])
        self.assertIn("-sv -relax -nolog", xvlog_calls[1])
        self.assertIn("core.sv", xvlog_calls[1])
        self.assertNotIn("defs.svh", xvlog_calls[1])
        self.assertNotIn("helper.svh", xvlog_calls[1])

        self.assertEqual(len(xvhdl_calls), 1)
        self.assertIn("-2008 -relax -nolog", xvhdl_calls[0])
        self.assertIn("legacy.vhd", xvhdl_calls[0])

        self.assertEqual(len(xelab_calls), 1)
        self.assertIn(
            "tb_pipe -s dutchman_pipe -relax -mt auto -nolog -debug typical",
            xelab_calls[0],
        )

        self.assertEqual(len(xsim_calls), 1)
        self.assertIn("-onfinish quit -onerror quit -nolog", xsim_calls[0])
        self.assertIn("-sv_seed 7", xsim_calls[0])
        self.assertIn("-testplusarg SEED=7", xsim_calls[0])
        self.assertIn("-testplusarg TEST=boot", xsim_calls[0])
        self.assertIn("-tclbatch ", xsim_calls[0])
        self.assertIn("-wdb ", xsim_calls[0])
        self.assertIn("waves.wdb", xsim_calls[0])
        self.assertNotIn("-runall", xsim_calls[0])

        tcl_files = list(Path(self.build("dsp"), "sim", "pipe", "boot", "xsim", "7").glob("run-*/run.tcl"))
        self.assertEqual(len(tcl_files), 1)
        self.assertEqual(
            tcl_files[0].read_text(encoding="utf-8"),
            "log_wave -recursive *\nrun all\nquit\n",
        )

        script = Path(self.build("dsp"), "scripts", "sim_xsim.py").read_text(encoding="utf-8")
        self.assertIn("compile_xsim", script)
        self.assertNotIn("verilator", script)

        state = load_build_state(self.build("dsp"))
        self.assertEqual(state["sim:pipe:boot"].state, SUCCESS)

    def test_mixed_simulator_project_runs_both_backends_and_cleans_both(self):
        proc = self.make("test", "DRYRUN=1", env=self.sim_env())
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("scripts/sim_verilator.py", proc.stdout)
        self.assertIn("scripts/sim_xsim.py", proc.stdout)
        self.assertIn("RUN      sim:unit/reset (verilator, seed 1)", proc.stdout)
        self.assertIn("RUN      sim:pipe/boot (xsim, seed 1)", proc.stdout)

        proc = self.make("test", env=self.sim_env())
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS  unit/reset  (verilator, seed 1)", proc.stdout)
        self.assertIn("PASS  unit/wrap  (verilator, seed 1)", proc.stdout)
        self.assertIn("PASS  pipe/boot  (xsim, seed 1)", proc.stdout)
        self.assertIn("PASS  pipe/burst  (xsim, seed 1)", proc.stdout)

        # Without WAVES=1, XSim uses -runall and no -tclbatch/-wdb.
        xsim_calls = [c for c in self.calls() if c.startswith("xsim ")]
        self.assertTrue(xsim_calls)
        self.assertIn("-runall", xsim_calls[0])
        self.assertNotIn("-tclbatch", xsim_calls[0])

        scripts_dir = Path(self.build("dsp"), "scripts")
        verilator_script = (scripts_dir / "sim_verilator.py").read_text(encoding="utf-8")
        xsim_script = (scripts_dir / "sim_xsim.py").read_text(encoding="utf-8")
        self.assertNotIn("xvlog", verilator_script)
        self.assertNotIn("verilator", xsim_script)

        state = load_build_state(self.build("dsp"))
        self.assertEqual(state["sim:unit:reset"].state, SUCCESS)
        self.assertEqual(state["sim:unit:wrap"].state, SUCCESS)
        self.assertEqual(state["sim:pipe:boot"].state, SUCCESS)
        self.assertEqual(state["sim:pipe:burst"].state, SUCCESS)

        proc = self.make("clean", "FLOW=sim", env=self.sim_env())
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertFalse((scripts_dir / "sim_verilator.py").exists())
        self.assertFalse((scripts_dir / "sim_xsim.py").exists())
        self.assertFalse(Path(self.build("dsp"), "sim").exists())
        self.assertEqual(load_build_state(self.build("dsp")), {})

    def test_simulator_overrides_and_verilator_vhdl_dry_run_refusal(self):
        proc = self.make("test", "SIM=unit", "TEST=reset", "SIMULATOR=xsim", env=self.sim_env())
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS  unit/reset  (xsim, seed 1)", proc.stdout)
        self.assertTrue(any(c.startswith("xelab tb_unit -s dutchman_unit") for c in self.calls()))

        proc = self.make("test", "SIM=pipe", "SIMULATOR=verilator", "DRYRUN=1", env=self.sim_env())
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("VHDL sources", proc.stderr)

    def test_xsim_failures_elab_verdict_vhdl_failure_and_timeout(self):
        proc = self.make("test", "SIM=pipe", env=self.sim_env(FAKE_XELAB_FAIL="1"))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("xelab failed", proc.stdout)
        self.assertIn("Replay with make test PROJECT=dsp SIM=pipe SIMULATOR=xsim TEST=boot", proc.stdout)
        state = load_build_state(self.build("dsp"))
        self.assertEqual(state["sim:pipe:boot"].state, FAILED)
        self.assertEqual(state["sim:pipe:burst"].state, FAILED)

        proc = self.make("test", "SIM=pipe", env=self.sim_env(FAKE_FAIL_TEST="boot"))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("FAIL  pipe/boot", proc.stdout)
        self.assertIn("PASS  pipe/burst", proc.stdout)
        self.assertIn("1 passed, 1 failed", proc.stdout)

        proc = self.make("test", "SIM=pipe", "TEST=boot", env=self.sim_env(FAKE_VHDL_FAILURE="1"))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("Failure: simulated VHDL assertion failure", proc.stdout)

        proc = self.make("test", "SIM=pipe", "TEST=boot", env=self.sim_env(FAKE_NO_VERDICT="1"))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("missing pass verdict 'DUTCHMAN: PASS boot'", proc.stdout)

        self.project(
            "slow",
            config="""
name = "slow"
[sim.pipe]
simulator = "xsim"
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


class PsCustomIpExampleSimTests(unittest.TestCase):
    def test_example_ps_custom_ip_sim_dry_run_plans_both_verilator_and_xsim(self):
        demo = str(Path(__file__).resolve().parent.parent / "examples" / "zybo_demo")
        proc = subprocess.run(
            ["make", "-C", demo, "test", "PROJECT=ps_custom_ip", "DRYRUN=1"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("scripts/sim_verilator.py", proc.stdout)
        self.assertIn("scripts/sim_xsim.py", proc.stdout)
        self.assertIn("RUN      sim:led_ctrl/reset (verilator, seed 1)", proc.stdout)
        self.assertIn("RUN      sim:led_ctrl/slverr (verilator, seed 1)", proc.stdout)
        self.assertIn("RUN      sim:fpga_core/default (xsim, seed 1)", proc.stdout)

        # Regression selection limits to led_ctrl on Verilator only.
        proc = subprocess.run(
            [
                "make",
                "-C",
                demo,
                "test",
                "PROJECT=ps_custom_ip",
                "SIM=led_ctrl",
                "REGRESSION=smoke",
                "DRYRUN=1",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("scripts/sim_verilator.py", proc.stdout)
        self.assertNotIn("scripts/sim_xsim.py", proc.stdout)
        self.assertIn("RUN      sim:led_ctrl/reset (verilator, seed 1)", proc.stdout)
        self.assertIn("RUN      sim:led_ctrl/magic (verilator, seed 1)", proc.stdout)
        self.assertIn("RUN      sim:led_ctrl/leds (verilator, seed 1)", proc.stdout)
        self.assertNotIn("slverr", proc.stdout)

        # SIMULATOR= overrides all selected sets onto one backend.
        for sim_tool, expected_script, excluded_script in (
            ("verilator", "scripts/sim_verilator.py", "scripts/sim_xsim.py"),
            ("xsim", "scripts/sim_xsim.py", "scripts/sim_verilator.py"),
        ):
            with self.subTest(simulator=sim_tool):
                proc = subprocess.run(
                    [
                        "make",
                        "-C",
                        demo,
                        "test",
                        "PROJECT=ps_custom_ip",
                        f"SIMULATOR={sim_tool}",
                        "DRYRUN=1",
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                self.assertIn(expected_script, proc.stdout)
                self.assertNotIn(excluded_script, proc.stdout)
                self.assertIn(f"RUN      sim:led_ctrl/reset ({sim_tool}, seed 1)", proc.stdout)
                self.assertIn(f"RUN      sim:fpga_core/default ({sim_tool}, seed 1)", proc.stdout)


if __name__ == "__main__":
    unittest.main()
