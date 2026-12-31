"""Render one standalone Vivado XSim simulation recipe."""

from pathlib import Path

from ..shared.config import Project
from ..shared.sim import (
    SelectedSet,
    SimPaths,
    SimRecipe,
    build_config,
    render_recipe,
)


def generate(project: Project, paths: SimPaths, sets: tuple[SelectedSet, ...]) -> SimRecipe:
    """Render scripts/sim_xsim.py for the selected Vivado XSim sets."""
    config = build_config(project, sets)
    return render_recipe(
        "xsim",
        Path(__file__).with_name("template.py"),
        paths,
        sets,
        config,
    )
