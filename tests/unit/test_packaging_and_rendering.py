import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from dutchman import api
from dutchman.model import BuildError
from dutchman.vivado.render import render
from dutchman.workspace import Workspace


ROOT = Path(__file__).resolve().parents[2]


def test_missing_context_and_generated_usage_guards(consumer, tmp_path):
    with pytest.raises(BuildError, match="render"):
        render("project", {})
    workspace = Workspace(consumer, consumer / "build", "dev")
    api.run(workspace, command="generate", project_name="demo", targets=["xsa"])
    for script in workspace.generation().glob("*.tcl"):
        result = subprocess.run(["tclsh", str(script)], capture_output=True, text=True)
        assert result.returncode == 1
        assert "Usage:" in result.stderr
    assert len(list(workspace.generation().glob("*.tcl"))) == 3


def test_built_wheel_has_resources_and_runs_outside_checkout(consumer, tmp_path):
    wheels = tmp_path / "wheels"
    subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-index", "--no-deps", "--no-build-isolation", str(ROOT), "--wheel-dir", str(wheels)], capture_output=True, text=True, check=True)
    wheel = next(wheels.glob("*.whl"))
    with zipfile.ZipFile(wheel) as archive:
        required = {"dutchman/vivado/templates/operation.tcl.j2", "dutchman/vivado/templates/project.tcl.j2", "dutchman/vivado/runtime/checks.tcl", "dutchman/vivado/runtime/observations.tcl"}
        assert required <= set(archive.namelist())
    target = tmp_path / "installed"
    subprocess.run([sys.executable, "-m", "pip", "install", "--no-index", "--no-deps", "--target", str(target), str(wheel)], capture_output=True, text=True, check=True)
    environment = {**os.environ, "PYTHONPATH": str(target)}
    actual = subprocess.check_output([sys.executable, "-c", "import dutchman; print(dutchman.__file__)"], cwd=tmp_path, env=environment, text=True).strip()
    assert Path(actual).is_relative_to(target)
    subprocess.run([sys.executable, "-m", "dutchman", "--consumer-root", str(consumer), "generate", "--project", "demo", "--label", "wheel", "--target", "xsa"], cwd=tmp_path, env=environment, capture_output=True, text=True, check=True)
    assert (consumer / "build/wheel/current.json").is_file()
