"""Validate Verilator inputs and render one standalone Verilator recipe."""

from pathlib import Path

from ..shared.config import Project
from ..shared.errors import DutchmanError
from ..shared.sim import (
    VHDL_EXTENSIONS,
    SelectedSet,
    SimPaths,
    SimRecipe,
    build_config,
    render_recipe,
)


def generate(project: Project, paths: SimPaths, sets: tuple[SelectedSet, ...]) -> SimRecipe:
    """Validate Verilator compatibility and render scripts/sim_verilator.py."""
    for entry in sets:
        vhdl = [
            p
            for p in (*entry.sim_set.rtl, *entry.sim_set.testbench)
            if Path(p).suffix.lower() in VHDL_EXTENSIONS
        ]
        if vhdl:
            names = ", ".join(Path(p).name for p in vhdl)
            raise DutchmanError(
                f"{project.name}: [sim.{entry.sim_set.name}] contains VHDL sources ({names}), "
                "which Verilator cannot compile."
            )
    config = build_config(project, sets)
    return render_recipe(
        "verilator",
        Path(__file__).with_name("template.py"),
        paths,
        sets,
        config,
    )
