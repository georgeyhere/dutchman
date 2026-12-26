import os
import shutil
import tempfile
import textwrap
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLES = os.path.join(REPO, "examples", "zybo_demo")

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
