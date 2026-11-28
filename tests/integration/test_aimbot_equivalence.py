import json
import os
import shutil
import signal
import subprocess
from importlib.resources import files
from pathlib import Path

import pytest

from dutchman import tools
from dutchman.artifacts import validate_xsa
from dutchman.records import file_hash


pytestmark = pytest.mark.native
ROOT = Path(__file__).resolve().parents[2]


def test_aimbot_export_matches_versioned_design_intent(tmp_path, cli):
    if os.environ.get("DUTCHMAN_NATIVE") != "1":
        pytest.skip("Set DUTCHMAN_NATIVE=1 for native equivalence qualification")
    source = Path(os.environ.get("DUTCHMAN_AIMBOT_ROOT", str(ROOT.parent / "aimbot")))
    if not (source / "prj/tpg_vdma/bd/tpg_vdma_bd.tcl").is_file():
        pytest.skip("An explicitly available aimbot input checkout is required")
    revision = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    assert revision == "f0cf4ca0d5e555f1216d040d08f36b664445414d", "Requalify the baseline before accepting another revision"
    status_before = subprocess.check_output(["git", "-C", str(source), "status", "--porcelain"], text=True)
    consumer = tmp_path / "aimbot-snapshot"
    original = source / "prj/tpg_vdma"
    project = consumer / "prj/tpg_vdma"
    for relative in ["bd/tpg_vdma_bd.tcl", "constr/tpg_vdma_pin.xdc", "tpg_vdma_defines.tcl"]:
        destination = project / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(original / relative, destination)
    source_hashes = {relative: file_hash(original / relative) for relative in ["bd/tpg_vdma_bd.tcl", "constr/tpg_vdma_pin.xdc", "tpg_vdma_defines.tcl"]}
    (consumer / "deps").mkdir()
    (consumer / "deps/boards").symlink_to((source / "digilent/vivado-boards").resolve(), target_is_directory=True)
    (consumer / "deps/ip").symlink_to((source / "digilent/vivado-library").resolve(), target_is_directory=True)
    for dependency, expected in [("boards", "36f34ab687b7fa9c778b779d027f3bce63b3ace9"), ("ip", "f4613fff005b098065fd5d619a2b88e55720a423")]:
        assert subprocess.check_output(["git", "-C", str(consumer / "deps" / dependency), "rev-parse", "HEAD"], text=True).strip() == expected
    (consumer / "components").mkdir()
    (consumer / "components/digilent.toml").write_text('schema=1\nname="digilent"\nkind="ip-library"\n[repository]\npath="../deps/ip"\n')
    (project / "dutchman.toml").write_text('''schema=1
name="tpg_vdma"
consumer_root="../.."
[toolchain]
vivado="2025.2"
[components.digilent]
manifest="../../components/digilent.toml"
[filesets.constraints]
files=["constr/tpg_vdma_pin.xdc"]
[hardware]
part="xc7z020clg400-1"
board_part="digilentinc.com:zybo-z7-20:part0:1.2"
top="tpg_vdma_bd_wrapper"
components=["digilent"]
constraint_sets=["constraints"]
block_designs=[{name="tpg_vdma_bd", format="vivado-export", script="bd/tpg_vdma_bd.tcl", inputs=[]}]
[hardware.repositories]
boards=[{path="deps/boards/new/board_files", base="consumer"}]
[quality]
critical_warning_waivers=[
 {id="PSU-1",reason="Preserve pinned Digilent preset; physical DDR unqualified"},
 {id="PSU-2",reason="Preserve pinned Digilent preset; physical DDR unqualified"},
 {id="PSU-3",reason="Preserve pinned Digilent preset; physical DDR unqualified"},
 {id="PSU-4",reason="Preserve pinned Digilent preset; physical DDR unqualified"},
]
''')
    result = cli(consumer, "build", "--project", "tpg_vdma", "--label", "dutchman", "--target", "xsa")
    receipt = json.loads(Path(result["operations"][0]["receipt"]).read_text())
    actual = json.loads(Path(receipt["evidence"]["inventory"]).read_text())["values"]
    baseline = consumer / "build/baseline"
    baseline.mkdir(parents=True)
    tool = tools.probe(consumer)
    command = [tool.executable, "-mode", "batch", "-source", str(ROOT / "tests/integration/aimbot_baseline.tcl"),
               "-log", str(baseline / "vivado.log"), "-journal", str(baseline / "vivado.jou"), "-tclargs",
               str(consumer), str(baseline), str(files("dutchman.vivado").joinpath("runtime"))]
    with (baseline / "console.log").open("w") as console:
        child = subprocess.Popen(command, cwd=consumer, env=tool.environment, stdout=console, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            assert child.wait(timeout=240) == 0, str(baseline / "console.log")
        finally:
            if child.poll() is None:
                from dutchman.process import cancel
                cancel(child)
    expected = json.loads((baseline / "inventory.json").read_text())["values"]
    diff = {key: {"baseline": expected.get(key), "generated": actual.get(key)} for key in sorted(expected.keys() | actual.keys()) if expected.get(key) != actual.get(key)}
    (baseline / "inventory-diff.json").write_text(json.dumps(diff, indent=2))
    assert diff == {}, diff
    assert actual["cell:/rgb2dvi_0:VLNV"] == "digilentinc.com:ip:rgb2dvi:1.4"
    assert all(value == "Not started" for key, value in actual.items() if key.startswith("run:") and key.endswith(":STATUS"))
    archive = consumer / "build/dutchman/artifacts/hardware/xsa/no-bitstream/design.xsa"
    validate_xsa(archive, "xc7z020clg400-1", "tpg_vdma_bd_wrapper")
    for relative, digest in source_hashes.items():
        assert file_hash(original / relative) == digest
    assert subprocess.check_output(["git", "-C", str(source), "status", "--porcelain"], text=True) == status_before
