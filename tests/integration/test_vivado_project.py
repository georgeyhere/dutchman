import json
from pathlib import Path

import pytest

from dutchman.artifacts import validate_xsa
from dutchman.records import file_hash


pytestmark = pytest.mark.native


def test_native_one_shot_reuse_refresh_and_failure(native_consumer, cli):
    root = native_consumer
    first = cli(root, "build", "--project", "zybo_minimal", "--label", "dev", "--target", "xsa")
    assert [op["action"] for op in first["operations"]] == ["created", "exported"]
    label = root / "build/dev"
    archive = label / "artifacts/hardware/xsa/no-bitstream/design.xsa"
    handoff = validate_xsa(archive, "xc7z020clg400-1", "system_wrapper")
    assert any(address.get("BASEVALUE") == "0x41200000" for address in handoff["addresses"])
    project_receipt = json.loads(Path(first["operations"][0]["receipt"]).read_text())
    inventory = json.loads(Path(project_receipt["evidence"]["inventory"]).read_text())["values"]
    assert inventory["cell:/ps7:CONFIG.PCW_UART1_UART1_IO"] == "MIO 48 .. 49"
    assert inventory["cell:/ps7:CONFIG.PCW_UART1_BAUD_RATE"] == "115200"
    assert inventory["cell:/ps7:CONFIG.PCW_FPGA0_PERIPHERAL_FREQMHZ"] == "100.000000"
    assert inventory["cell:/reset:CONFIG.C_EXT_RESET_HIGH"] == "0"
    assert all(v == "Not started" for k, v in inventory.items() if k.startswith("run:") and k.endswith(":STATUS"))
    digest = file_hash(archive)
    second = cli(root, "build", "--label", "dev")
    assert [op["action"] for op in second["operations"]] == ["reused", "reused"]
    assert file_hash(archive) == digest
    # Software metadata changes are accepted while keeping hardware valid.
    manifest = root / "prj/zybo_minimal/dutchman.toml"
    manifest.write_text(manifest.read_text().replace('source_mode = "reference"', 'source_mode = "copy"'))
    third = cli(root, "build", "--label", "dev")
    assert [op["action"] for op in third["operations"]] == ["reused", "reused"]
    constraints = root / "prj/zybo_minimal/constr/leds.xdc"
    constraints.write_text(constraints.read_text() + "\n# input edit requiring recreation\n")
    fourth = cli(root, "build", "--label", "dev")
    assert [op["action"] for op in fourth["operations"]] == ["created", "exported"]
    # A failed required hook cannot leave the old archive advertised as current.
    (root / "prj/zybo_minimal/fail.tcl").write_text('error "intentional native failure"\n')
    manifest.write_text(manifest.read_text() + '\n[hooks.post_project]\nscripts=[{path="fail.tcl", language="tcl", inputs=[], outputs=[]}]\n')
    failed = cli(root, "build", "--label", "dev", success=False)
    assert failed["category"] == "native-failure"
    assert json.loads((label / "artifacts/manifest.json").read_text())["operations"] == {}
    assert Path(failed["context"]["logs"]).is_dir()
    assert archive.exists()  # Historical output remains, without a current-success claim.
    proof = root / "evidence"
    proof.mkdir()
    (proof / "project-inventory.json").write_text(json.dumps(inventory, indent=2))
    (proof / "results.json").write_text(json.dumps({"first": first, "repeat": second, "software_edit": third, "hardware_edit": fourth, "failure": failed, "xsa_sha256_before_edit": digest}, indent=2))
    import shutil
    shutil.copytree(Path(failed["context"]["logs"]), proof / "failed-hook-logs")
    lock = root / "build/.dutchman/locks/dev.lock"
    inode = lock.stat().st_ino
    assert cli(root, "clean", "--label", "dev")["outcome"] == "cleaned"
    assert not label.exists()
    assert lock.stat().st_ino == inode
