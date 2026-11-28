from pathlib import Path

import pytest

from dutchman import api, config
from dutchman.inputs import Inventory
from dutchman.model import BuildError
from dutchman.sources import resolve_groups, validate_native_scope
from dutchman.workspace import Workspace


def selected(root):
    workspace = Workspace(root, root / "build", "dev")
    return workspace, api.request(workspace, project_name="demo", targets=["xsa"])


def test_full_software_manifest_and_profile(consumer):
    workspace, request = selected(consumer)
    project = api.resolve(request)
    assert project.definition["software"]["apps"]["hello"]["domain"] == "cpu"
    request.profile = "release"
    assert api.resolve(request).definition["resources"]["jobs"] == 4
    assert not workspace.root.exists()


@pytest.mark.parametrize("replacement", ['domain = "missing"', 'domain = 1'])
def test_invalid_software_references_fail_before_native(consumer, replacement):
    path = consumer / "dutchman.toml"
    path.write_text(path.read_text().replace('domain = "cpu"', replacement))
    with pytest.raises(BuildError, match="domain"):
        api.resolve(selected(consumer)[1])


def test_unknown_top_key_is_not_ignored(consumer):
    path = consumer / "dutchman.toml"
    path.write_text('mystery = "no"\n' + path.read_text())
    with pytest.raises(BuildError, match="Unknown keys"):
        api.resolve(selected(consumer)[1])


def test_order_visibility_conditions_and_additions(tmp_path):
    for path in ["rtl/z.sv", "rtl/a.sv", "first/header.vh", "second/header.vh"]:
        file = tmp_path / path
        file.parent.mkdir(exist_ok=True)
        file.write_text("// input\n")
    definition = {"filesets": {"rtl": {"files": ["rtl/z.sv", "rtl/*.sv"], "include_dirs": ["second", "first"], "defines": {"FEATURE": "1"}}, "sim": {"files": ["absent.sv"], "when": {"flows": ["simulation"]}}}}
    context = {"flow": "synthesis", "tool": "vivado", "profile": "dev"}
    inventory, reasons = Inventory(), []
    groups = resolve_groups(definition, tmp_path, "unit", {"source_sets": ["rtl", "sim"]}, context, inventory, reasons)
    assert [Path(f.path).name for f in groups[0].files] == ["z.sv", "a.sv"]
    assert [Path(p).name for p in groups[0].include_dirs] == ["second", "first"]
    assert reasons[-1]["included"] is False
    first = set(inventory.files)
    (tmp_path / "rtl/new.sv").write_text("// added\n")
    newer = Inventory()
    resolve_groups(definition, tmp_path, "unit", {"source_sets": ["rtl"]}, context, newer, [])
    assert set(newer.files) != first


def test_native_scope_rejects_private_context_broadening(tmp_path):
    (tmp_path / "a.sv").write_text("module a; endmodule")
    context = {"flow": "synthesis", "tool": "vivado", "profile": "dev"}
    definition = {"filesets": {"a": {"files": ["a.sv"], "defines": {"VALUE": "1"}}, "b": {"files": ["a.sv"], "defines": {"VALUE": "2"}}}}
    groups = resolve_groups(definition, tmp_path, "unit", {"source_sets": ["a", "b"]}, context, Inventory(), [])
    with pytest.raises(BuildError, match="scope"):
        validate_native_scope(groups)


def test_component_cycle_and_duplicate_vlnv(consumer):
    path = consumer / "component.toml"
    path.write_text('schema=1\nname="cycle"\nkind="rtl"\nrequires=["component.toml"]\n')
    manifest = consumer / "dutchman.toml"
    manifest.write_text(manifest.read_text().replace('[hardware]', '[components.cycle]\nmanifest="component.toml"\n[hardware]\ncomponents=["cycle"]'))
    with pytest.raises(BuildError, match="Cyclic"):
        api.resolve(selected(consumer)[1])
