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


def record_success(layout, stage, content=b"product\n", upstream=None):
    """Write a stage's required products and a success record, as a verified run would.

    upstream defaults to the predecessor's latest run id, when it has one.
    Returns the new result run id.
    """
    from dutchman_core.shared.results import file_identity, store
    from dutchman_core.vivado.paths import required_products
    from dutchman_core.shared.results import SUCCESS
    from dutchman_core.shared.build_directory import workspace_writer
    with workspace_writer(os.path.dirname(layout.root), layout.project):
        return _record(layout, stage, content, upstream, file_identity, store,
                       required_products, SUCCESS)


def _record(layout, stage, content, upstream, file_identity, store, required_products, SUCCESS):
    if upstream is None:
        from dutchman_core.vivado.stages import previous_stage
        pred = previous_stage(layout.project, stage)
        upstream = {}
        if pred is not None:
            latest = store(layout, pred).read().latest
            if latest is not None:
                upstream = {pred: latest["run_id"]}
    outputs = {}
    for kind, path in required_products(layout, stage):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(content)
    results = store(layout, stage)
    run = results.start(effective_inputs={}, producer={"tool": "test"},
                        upstream_run_ids=upstream, git={})
    for kind, path in required_products(layout, stage):
        outputs[kind] = file_identity(path)
    results.finish(run, state=SUCCESS, outputs=outputs, metrics={}, evidence_paths={})
    return run.run_id


def record_chain(layout, last):
    """Current results for every enabled stage up to and including last."""
    from dutchman_core.vivado.stages import stages_for
    ids = {}
    for stage in stages_for(layout.project):
        ids[stage] = record_success(layout, stage)
        if stage == last:
            return ids
    raise ValueError(last)


def driver_sources(driver):
    """Standalone stage scripts a run driver sources, in order."""
    out = []
    with open(driver, encoding="utf-8") as f:
        for line in f:
            if line.startswith("source -notrace "):
                word = line[len("source -notrace "):].strip()
                out.append(word[1:-1] if word.startswith("{") else word)
    return out


# Shell lines a fake vivado uses to copy a run driver's markers into its -log,
# as real Vivado logs the driver's puts output. FAKE_STOP_AT=<stage> stops
# after that stage's starting marker, as a crash would; FAKE_NO_MARKERS=1
# leaves the log without any.
FAKE_MARKERS = r"""
if [ -n "$log" ] && [ -z "$FAKE_NO_MARKERS" ]; then
  : > "$log"
  sed -n 's/^puts {\(DUTCHMAN: .*\)}$/\1/p' "$script" | while IFS= read -r line; do
    printf '%s\n' "$line" >> "$log"
    case "$line" in *" $FAKE_STOP_AT starting") break ;; esac
  done
fi
"""
