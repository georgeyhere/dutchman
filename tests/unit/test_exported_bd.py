import subprocess
from dataclasses import replace

import pytest

from dutchman import api
from dutchman.vivado.render import render
from dutchman.vivado.quoting import word
from dutchman.workspace import Workspace


@pytest.mark.parametrize("result", ["1", "3", "unknown-success"])
def test_exported_return_values_fail_before_design_continues(consumer, tmp_path, result):
    workspace = Workspace(consumer, consumer / "build", "dev")
    request = api.request(workspace, project_name="demo", targets=["project"])
    resolved = api.resolve(request)
    context = api.prepare(resolved, workspace)["project"]
    context.bd = {**context.bd, "format": "vivado-export"}
    (consumer / "bd.tcl").write_text("return " + word(result) + "\n")
    script_root = tmp_path / "scripts"
    script_root.mkdir()
    from dutchman.vivado.render import runtime
    (script_root / "runtime").mkdir()
    for name, text in runtime().items():
        (script_root / "runtime" / name).write_text(text)
    script = script_root / "project.tcl"
    script.write_text(render("project", context))
    results = tmp_path / "results"
    results.mkdir()
    # Real Tcl evaluates the generated source/return adapter; native setup is stubbed.
    harness = '''proc set_param {args} {}
proc create_project {name directory args} {file mkdir $directory}
proc current_project {} {return project}
proc get_filesets {args} {return sources_1}
proc set_property {args} {}
proc update_ip_catalog {} {}
'''
    harness += "set argv [list " + word(str(results)) + "]\nsource " + word(str(script)) + "\n"
    output = subprocess.run(["tclsh"], input=harness, capture_output=True, text=True)
    assert output.returncode == 1
    assert "Exported BD reported failure or unknown outcome" in output.stderr
    assert not (results / "observed.json").exists()
