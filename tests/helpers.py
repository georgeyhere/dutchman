import importlib.util
import os
import shutil
import tempfile
import textwrap
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLES = os.path.join(REPO, "examples", "zybo_demo")

# The Make entry point shares its filename with the package.
spec = importlib.util.spec_from_file_location("dutchman_entry", os.path.join(REPO, "dutchman.py"))
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)

MINIMAL = """\
name = "demo"
[tools]
vivado = "2026.2"
[device]
part = "xc7z020clg400-1"
[sources]
top = "top"
rtl = ["rtl/top.v"]
constraints = ["c/a.xdc"]
"""


def vendor_root(executable, version="2026.2"):
    """Add vendor metadata beside a temporary bin directory."""
    root = os.path.dirname(os.path.dirname(executable))
    data = os.path.join(root, "data")
    os.makedirs(data, exist_ok=True)
    with open(os.path.join(data, "version.sh"), "w") as metadata:
        metadata.write(f"XILINX_VERSION_DEFAULT={version}\nXILINX_VERSION_VITIS={version}\n")
    return root


class TempConsumer(unittest.TestCase):
    """A throwaway consumer repo per test."""

    folder_name = "consumer"

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="dutchman-test-")
        self.root = os.path.join(self._tmp, self.folder_name)
        os.makedirs(self.root)

    def tearDown(self):
        shutil.rmtree(self._tmp, ignore_errors=True)

    def write(self, rel, text=""):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(textwrap.dedent(text))
        return path

    def project(self, folder="prj/demo", config=MINIMAL, files=("rtl/top.v", "c/a.xdc")):
        for f in files:
            self.write(os.path.join(folder, f), "// test\n")
        return self.write(os.path.join(folder, "dutchman.toml"), config)


# Physical design states as Vivado 2026.2 writes them in a DCP's
# <top>_rda.json report_header.designstate (2N native evidence).
DESIGN_STATES = {"synth": "Synthesized", "opt": "Optimized", "place": "Fully Placed",
                 "phys_opt": "Physopt postPlace", "route": "Routed"}


def fake_dcp(path, part="xc7z020clg400-1", stage="opt", top="top", design_state=None,
             metadata=True):
    """Write a zip shaped like a Vivado 2026.2 checkpoint's metadata members.

    stage picks the design state; design_state overrides it. metadata=False
    writes an archive without the metadata members (facts unknown offline).
    """
    import json
    import zipfile
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        if metadata:
            z.writestr("dcp.xml", f'<?xml version="1.0"?>\n<DCP>\n  <Part Name="{part}"/>\n</DCP>\n')
            state = design_state or DESIGN_STATES[stage]
            z.writestr(f"{top}_rda.json", json.dumps({"report_header": {"designstate": state}}))
        z.writestr(f"{top}.edf", "netlist\n")
    return path


def record_success(layout, stage, content=b"product\n"):
    """Write the current products and result of a simulated local stage."""
    import secrets
    from dutchman.shared.build_directory import workspace_writer
    from dutchman.shared.results import Result, SUCCESS, load_build_state, save_build_state
    from dutchman.vivado.generate import previous_stage
    from dutchman.vivado.paths import required_products

    with workspace_writer(os.path.dirname(layout.root), layout.project):
        state = load_build_state(layout.root)
        pred = previous_stage(layout.project, stage)
        upstream = {pred: state[pred].run_id} if pred in state else {}
        outputs = {}
        for kind, path in required_products(layout, stage):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as stream:
                stream.write(content)
            outputs[kind] = len(content)
        run_id = secrets.token_hex(12)
        state[stage] = Result(SUCCESS, run_id, upstream, outputs)
        save_build_state(layout.root, state)
        return run_id


def record_chain(layout, last):
    """Current results for every enabled stage up to and including last."""
    from dutchman.vivado.generate import stages_for
    ids = {}
    for stage in stages_for(layout.project):
        ids[stage] = record_success(layout, stage)
        if stage == last:
            return ids
    raise ValueError(last)


def script_stages(script):
    """Stage order in a generated batch script."""
    with open(script, encoding="utf-8") as stream:
        prefix = "set ::dutchman::cfg(stages) [list "
        line = next(line for line in stream if line.startswith(prefix))
        return line[len(prefix) :].rstrip().removesuffix("]").split()


# The shell fake simulates the selected stage events. The Tcl harness tests
# the real template markers, including order and early failure.
FAKE_MARKERS = r"""
if [ -n "$log" ] && [ -z "$FAKE_NO_MARKERS" ]; then
  : > "$log"
  stages=$(sed -n 's/^set ::dutchman::cfg(stages) \[list \(.*\)\]$/\1/p' "$script")
  for stage in $stages; do
    printf 'DUTCHMAN: %s %s starting\n' "$DUTCHMAN_RUN_ID" "$stage" >> "$log"
    if [ "$stage" = "$FAKE_STOP_AT" ]; then break; fi
    printf 'DUTCHMAN: %s %s complete\n' "$DUTCHMAN_RUN_ID" "$stage" >> "$log"
  done
fi
"""
