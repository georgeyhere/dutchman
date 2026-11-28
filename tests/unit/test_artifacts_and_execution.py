import json
import zipfile
from pathlib import Path

import pytest

from dutchman import api, artifacts
from dutchman.model import BuildError
from dutchman.tools import Vivado
from dutchman.workspace import Workspace
from dutchman.records import read, write, file_hash


def archive(path, *, part="xc7z020clg400-1", bit=False):
    with zipfile.ZipFile(path, "w") as output:
        output.writestr("xsa.json", json.dumps({"devices": [{"part": {"name": part}}], "topModuleName": "system_wrapper"}))
        output.writestr("system.hwh", '<EDKSYSTEM><MODULE MODTYPE="processing_system7"/></EDKSYSTEM>')
        if bit:
            output.writestr("design.bit", "not allowed")


def test_xsa_requires_correct_device_content_and_mode(tmp_path):
    path = tmp_path / "design.xsa"
    archive(path)
    assert artifacts.validate_xsa(path, "xc7z020clg400-1", "system_wrapper")["include_bitstream"] is False
    for kwargs in [{"part": "wrong"}, {"bit": True}]:
        archive(path, **kwargs)
        with pytest.raises(BuildError):
            artifacts.validate_xsa(path, "xc7z020clg400-1", "system_wrapper")
    path.write_bytes(b"not a zip")
    with pytest.raises(BuildError):
        artifacts.validate_xsa(path, "xc7z020clg400-1", "system_wrapper")


def test_required_critical_warning_policy_and_errors(tmp_path):
    log = tmp_path / "console.log"
    log.write_text('CRITICAL WARNING: [PSU-1] board preset\n')
    with pytest.raises(BuildError, match="Unwaived"):
        artifacts.check_logs(log, {})
    policy = {"critical_warning_waivers": [{"id": "PSU-1", "reason": "explicit fixture policy"}]}
    assert artifacts.check_logs(log, policy)["critical_warnings"] == ["PSU-1"]
    log.write_text("ERROR: [BD 1] required setting failed\n")
    with pytest.raises(BuildError, match="errors"):
        artifacts.check_logs(log, policy)


@pytest.mark.parametrize("change", [False, True])
def test_failed_or_changed_native_attempt_cannot_publish(consumer, monkeypatch, change):
    workspace = Workspace(consumer, consumer / "build", "dev")
    monkeypatch.setattr("dutchman.tools.probe", lambda root: Vivado("unused", {}, {"release": "2025.2", "build": "test"}))
    def failed(*args, **kwargs):
        if change:
            (consumer / "bd.tcl").write_text("# changed during native execution\n")
            return 0
        return 17
    monkeypatch.setattr("dutchman.process.run", failed)
    with pytest.raises(BuildError) as error:
        api.run(workspace, project_name="demo", targets=["xsa"])
    assert error.value.category == ("stale-input" if change else "native-failure")
    manifest = json.loads((workspace.root / "artifacts/manifest.json").read_text())
    assert manifest["operations"] == {}
    assert not list((workspace.root / "state/receipts").rglob("*.json"))


def test_stale_advertisements_are_removed_before_failed_tool_probe(consumer, monkeypatch):
    workspace = Workspace(consumer, consumer / "build", "dev")
    api.run(workspace, command="generate", project_name="demo", targets=["xsa"])
    resolved = api.resolve(api.request(workspace))
    product = workspace.root / "work/vivado/demo.xpr"
    product.parent.mkdir(parents=True)
    product.write_text("native product from an earlier successful invocation")
    pointers = {}
    for key in ["project", "xsa/no-bitstream"]:
        receipt = workspace.root / "state/receipts" / key / "previous.json"
        write(receipt, {"schema": 1, "operation": key, "input_identity": resolved.project_identity, "outputs": {str(product): file_hash(product)}, "quality": {"critical_warnings": []}})
        pointers[key] = str(receipt.relative_to(workspace.root))
    write(workspace.root / "artifacts/manifest.json", {"schema": 1, "operations": pointers})
    (consumer / "bd.tcl").write_text("# changed since the previous native success\n")
    def unavailable(root):
        raise BuildError("tool-unavailable", "intentional unavailable tool")
    monkeypatch.setattr("dutchman.tools.probe", unavailable)
    with pytest.raises(BuildError, match="unavailable"):
        api.run(workspace)
    assert read(workspace.root / "artifacts/manifest.json")["operations"] == {}
    assert product.is_file()  # Historical evidence is preserved.


def test_package_cannot_reference_external_sources(tmp_path):
    directory = tmp_path / "package"
    directory.mkdir()
    (tmp_path / "outside.sv").write_text("module outside; endmodule")
    (directory / "component.xml").write_text('''<component xmlns="urn:ip">
<vendor>local</vendor><library>user</library><name>core</name><version>1.0</version>
<fileSets><fileSet><file><name>../outside.sv</name></file></fileSet></fileSets>
</component>''')
    with pytest.raises(BuildError, match="external"):
        artifacts.validate_package(directory, "local:user:core:1.0")


def test_stale_declared_hook_output_is_removed_before_native(consumer, monkeypatch):
    workspace = Workspace(consumer, consumer / "build", "dev")
    api.run(workspace, command="generate", project_name="demo", targets=["project"])
    output = workspace.root / "work/hooks/report.txt"
    output.parent.mkdir(parents=True)
    output.write_text("stale report from an earlier run")
    (consumer / "hook.tcl").write_text("# deliberately generates nothing\n")
    manifest = consumer / "dutchman.toml"
    manifest.write_text(manifest.read_text() + '\n[hooks.post_project]\nscripts=[{path="hook.tcl",language="tcl",inputs=[],outputs=["report.txt"]}]\n')
    monkeypatch.setattr("dutchman.tools.probe", lambda root: Vivado("unused", {}, {"release": "2025.2", "build": "test"}))
    def native(*args, **kwargs):
        assert not output.exists()
        return 17
    monkeypatch.setattr("dutchman.process.run", native)
    with pytest.raises(BuildError):
        api.run(workspace)
    assert read(workspace.root / "artifacts/manifest.json")["operations"] == {}


@pytest.mark.parametrize("change", ["edit", "remove"])
def test_mid_export_input_change_invalidates_already_accepted_project(consumer, monkeypatch, change):
    workspace = Workspace(consumer, consumer / "build", "dev")
    monkeypatch.setattr("dutchman.tools.probe", lambda root: Vivado("unused", {}, {"release": "2025.2", "build": "test"}))
    def native(argv, environment, cwd, logs, active, invocation):
        results = Path(argv[-1])
        logs.mkdir(parents=True, exist_ok=True)
        (logs / "console.log").write_text("")
        if Path(argv[argv.index("-source") + 1]).name == "xsa.tcl":
            assert "project" in read(workspace.root / "artifacts/manifest.json")["operations"]
            if change == "edit":
                (consumer / "bd.tcl").write_text("# changed after project acceptance\n")
            else:
                (consumer / "bd.tcl").unlink()
            return 0
        project = workspace.root / "work/vivado"
        project.mkdir(parents=True)
        for name in ["demo.xpr", "system.bd", "system_wrapper.v"]:
            (project / name).write_text("host-side publication fixture")
        write(results / "inventory.json", {"protocol": 1, "operation": "inventory", "values": {"part": "xc7z020clg400-1", "top": "system_wrapper"}})
        write(results / "observed.json", {"protocol": 1, "operation": "project", "values": {
            "project_file": str(project / "demo.xpr"), "project": "demo", "part": "xc7z020clg400-1",
            "bd_file": str(project / "system.bd"), "wrappers": json.dumps([str(project / "system_wrapper.v")]),
            "inventory": str(results / "inventory.json"), "tool_version": "2025.2"}})
        return 0
    monkeypatch.setattr("dutchman.process.run", native)
    with pytest.raises(BuildError) as error:
        api.run(workspace, project_name="demo", targets=["xsa"])
    assert error.value.category in {"stale-input", "invalid-request"}
    assert read(workspace.root / "artifacts/manifest.json")["operations"] == {}
