"""Vivado Make targets, stage order and checkpoint dependencies."""

from ..shared.config import Project

STAGE_OF = {
    "project": "project",
    "synth": "synth",
    "opt": "opt",
    "place": "place",
    "phys_opt": "phys_opt",
    "route": "route",
    "bit": "bitstream",
}
STAGE_COMMANDS = tuple(STAGE_OF)
DCP_STAGES = ("opt", "place", "phys_opt", "route", "bit")


def stages_for(project: Project) -> list[str]:
    """Return the stages that make hw runs, in order."""
    stages = list(STAGE_OF.values())
    if not project.step("phys_opt").enabled:
        stages.remove("phys_opt")
    return stages


def previous_stage(project: Project, stage: str) -> str | None:
    """An explicit phys_opt still reads place when disabled in make hw."""
    if stage == "phys_opt":
        return "place"
    stages = stages_for(project)
    index = stages.index(stage)
    return stages[index - 1] if index else None
