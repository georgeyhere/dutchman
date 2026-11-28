import json
from pathlib import Path

import pytest

from dutchman.artifacts import validate_package
from dutchman.records import file_hash


pytestmark = pytest.mark.native


def test_two_projects_consume_owned_published_package(native_consumer, cli):
    root = native_consumer
    source = root / "components/skid_buffer/rtl/skid_buffer.sv"
    before = file_hash(source)
    results = []
    for project, profile, label in [("zybo_minimal", "with_ip", "first"), ("zybo_ip_reuse", "dev", "second")]:
        result = cli(root, "build", "--project", project, "--profile", profile, "--label", label, "--target", "xsa")
        assert [op["action"] for op in result["operations"]] == ["packaged", "created", "exported"]
        receipt = json.loads(Path(result["operations"][0]["receipt"]).read_text())
        package = next(Path(p).parent for p in receipt["outputs"] if p.endswith("component.xml"))
        assert package.is_relative_to(root / "build" / label)
        validate_package(package, "george:user:skid_buffer:1.0")
        project_receipt = json.loads(Path(result["operations"][1]["receipt"]).read_text())
        inventory = json.loads(Path(project_receipt["evidence"]["inventory"]).read_text())["values"]
        assert inventory["cell:/skid_inst:VLNV"] == "george:user:skid_buffer:1.0"
        again = cli(root, "build", "--label", label)
        assert [op["action"] for op in again["operations"]] == ["reused", "reused", "reused"]
        results.append(package)
    assert results[0] != results[1]
    assert file_hash(source) == before
    source.write_text(source.read_text() + "\n// component development edit\n")
    changed = file_hash(source)
    rebuilt = cli(root, "build", "--label", "second")
    assert [op["action"] for op in rebuilt["operations"]] == ["packaged", "created", "exported"]
    assert file_hash(source) == changed
    status = cli(root, "status", "--label", "first")
    assert status["changed_inputs"]
    assert all(op["state"] == "stale" for op in status["operations"])
