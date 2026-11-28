import pytest

from dutchman import api
from dutchman.model import BuildError
from dutchman.workspace import Workspace


def reference(consumer, aliases, roots):
    path = consumer / "dutchman.toml"
    tables = "".join(f'[components.{name}]\nmanifest="{file}"\n' for name, file in aliases.items())
    path.write_text(path.read_text().replace('[hardware]', tables + '[hardware]\ncomponents=[' + ','.join('"' + name + '"' for name in roots) + ']'))


def resolved(consumer, overrides=None):
    workspace = Workspace(consumer, consumer / "build", "dev")
    return api.resolve(api.request(workspace, project_name="demo", targets=["project"], overrides=overrides))


def components(consumer):
    (consumer / "leaf.sv").write_text("module leaf; endmodule")
    (consumer / "core.sv").write_text("module core; leaf u(); endmodule")
    (consumer / "leaf.toml").write_text('''schema=1
name="leaf"
kind="rtl"
[filesets.rtl]
files=["leaf.sv"]
[rtl]
source_sets=["rtl"]
''')
    (consumer / "core.toml").write_text('''schema=1
name="core"
kind="ip"
requires=["leaf.toml"]
[filesets.rtl]
files=["core.sv"]
[ip]
vlnv="local:user:core:1.0"
top="core"
source_sets=["rtl"]
''')


def test_packaging_dependencies_are_not_flattened_into_project(consumer):
    components(consumer)
    reference(consumer, {"core": "core.toml"}, ["core"])
    result = resolved(consumer)
    assert result.groups == []
    core = next(c for c in result.components if c.name == "core")
    assert [g.owner for g in core.groups] == ["leaf", "core"]
    original = result.component_identities["core"]
    (consumer / "bd.tcl").write_text("# unrelated project topology edit\n")
    assert resolved(consumer).component_identities["core"] == original
    (consumer / "leaf.sv").write_text("module leaf; wire changed; endmodule")
    assert resolved(consumer).component_identities["core"] != original


def test_local_override_and_working_content_are_recorded(consumer):
    components(consumer)
    reference(consumer, {"leaf": "leaf.toml"}, ["leaf"])
    alternative = consumer / "alternative"
    alternative.mkdir()
    (alternative / "leaf.toml").write_text((consumer / "leaf.toml").read_text())
    (alternative / "leaf.sv").write_text("module leaf; wire local_edit; endmodule")
    result = resolved(consumer, {"leaf": "alternative/leaf.toml"})
    assert result.groups[0].files[0].path == str(alternative / "leaf.sv")
    assert result.request.component_overrides == {"leaf": "alternative/leaf.toml"}
    assert str(alternative / "leaf.sv") in result.inventory
    with pytest.raises(BuildError, match="Overrides"):
        resolved(consumer, {"absent": "alternative/leaf.toml"})


def test_library_conflict_is_detected_before_native_catalog(consumer):
    components(consumer)
    library = consumer / "library"
    library.mkdir()
    (library / "component.xml").write_text('<component xmlns="http://www.spiritconsortium.org/XMLSchema/SPIRIT/1685-2009"><vendor>local</vendor><library>user</library><name>core</name><version>1.0</version></component>')
    (consumer / "library.toml").write_text('schema=1\nname="library"\nkind="ip-library"\n[repository]\npath="library"\n')
    reference(consumer, {"core": "core.toml", "library": "library.toml"}, ["core", "library"])
    with pytest.raises(BuildError, match="Duplicate supplied VLNV"):
        resolved(consumer)
