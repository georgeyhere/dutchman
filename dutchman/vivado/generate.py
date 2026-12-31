"""Select a hardware range and render one standalone Vivado Tcl template."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from ..shared.config import Project
from ..shared.errors import DutchmanError
from ..shared.files import hard_link_into
from ..shared.tcl import quote, tcl_list
from .paths import VivadoPaths, project_ip_dirs, required_products, standalone_ip_staging_dir

if TYPE_CHECKING:
    from ..arguments import Arguments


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


@dataclass(frozen=True)
class Stage:
    stage: str
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]


@dataclass(frozen=True)
class Recipe:
    path: str
    text: str
    stages: tuple[Stage, ...]
    dcp: str | None


def resolve_stages(
    paths: VivadoPaths, command: "Arguments"
) -> tuple[tuple[str, ...], str | None]:
    if command.target in STAGE_OF:
        return (STAGE_OF[command.target],), command.dcp
    start, stop, dcp = command.start, command.stop, command.dcp
    enabled = stages_for(paths.project)
    first = STAGE_OF.get(start, start) if start else enabled[0]
    last = STAGE_OF.get(stop, stop) if stop else enabled[-1]
    if first not in enabled or last not in enabled:
        raise DutchmanError(
            f"Invalid START={first} or STOP={last}. Enabled stages: {', '.join(enabled)}"
        )
    stages = tuple(enabled[enabled.index(first) : enabled.index(last) + 1])
    if not stages:
        raise DutchmanError(f"START={first} comes after STOP={last}.")
    return stages, dcp or None


def check_input(path: str, paths: VivadoPaths, stage: str) -> None:
    """Protect the external input. Vivado checks the opened design."""
    if stage not in ("opt", "place", "phys_opt", "route", "bitstream"):
        raise DutchmanError(f"DCP= cannot replace the input of stage {stage}.")
    if stage == "phys_opt" and not paths.project.step(stage).enabled:
        raise DutchmanError("DCP= on phys_opt requires [phys_opt] enabled = true.")
    if os.path.realpath(path) == os.path.realpath(paths.checkpoint(stage)):
        raise DutchmanError(f"DCP={path} is the {stage} stage's own output. Use another build root.")
    if not os.path.isabs(path) or not path.lower().endswith(".dcp"):
        raise DutchmanError("Expected an absolute .dcp path.")
    real = os.path.realpath(path)
    if not os.path.isfile(real) or not os.access(real, os.R_OK):
        raise DutchmanError(f"DCP={path} is not a readable regular file.")
    if (
        os.path.commonpath([real, paths.root]) == paths.root
        or os.path.commonpath([path, paths.root]) == paths.root
    ):
        raise DutchmanError(
            f"DCP={path} is inside {paths.project.name}'s own workspace {paths.root}."
        )
    alias = hard_link_into(real, paths.root)
    if alias:
        raise DutchmanError(f"DCP={path} is a hard link to {alias} inside the workspace.")


def resolve_input(paths: VivadoPaths, stage: str) -> str:
    if stage == "project":
        return paths.project.config_path
    if stage == "synth":
        return paths.xpr
    return paths.checkpoint(previous_stage(paths.project, stage))


def generate(paths: VivadoPaths, stages: tuple[str, ...], dcp: str | None = None) -> Recipe:
    """Render a standalone script and declare the products expected from each stage."""
    project = paths.project
    if not stages:
        raise DutchmanError("Select at least one Vivado stage.")
    if dcp:
        check_input(dcp, paths, stages[0])

    #--------------------------#
    # Project Configuration    #
    #--------------------------#

    config = dict(stages=stages, part=project.part, jobs=project.jobs)
    if stages[0] in ("project", "synth"):
        config["board_repos"] = project.board_repos

    if "project" in stages:
        config.update(
            name=project.name,
            project_dir=paths.project_dir,
            board_part=project.board_part or "",
            top=project.top,
            ip_repos=project.ip_repos,
            ip_dirs=project_ip_dirs(paths.project_dir, project.name),
            staging=standalone_ip_staging_dir(paths.project_dir),
            rtl=project.rtl,
            ip=project.ip,
            constraints=project.constraints,
            designs=tuple(
                value for bd in project.block_designs for value in (bd.script, bd.format)
            ),
        )
        if project.rtl_include:
            config["include_dirs"] = project.rtl_include

    #--------------------------#
    # Selected Stages          #
    #--------------------------#

    products = []
    for stage in stages:
        step = project.step(stage)
        source = dcp if stage == stages[0] and dcp else resolve_input(paths, stage)
        outputs = dict(required_products(paths, stage))
        products.append(Stage(stage, (source,), tuple(outputs.values())))

        config[f"{stage},pre"] = step.hooks.pre
        config[f"{stage},post"] = step.hooks.post
        if stage == "project":
            if "early_xsa" in outputs:
                config["early_xsa"] = outputs["early_xsa"]
            continue

        if stage == stages[0] or stage == "opt":
            config[f"{stage},input"] = source
        if stage == "synth":
            config["synth_args"] = tuple(value for pair in step.args for value in pair)
        elif stage != "bitstream":
            config[f"{stage},directive"] = step.directive or ""

        config[f"{stage},dir"] = paths.stage_dir(stage)
        for kind, path in outputs.items():
            config[f"{stage},{kind}"] = path

    #--------------------------#
    # Generate Tcl             #
    #--------------------------#

    lines = []
    for key, value in config.items():
        word = tcl_list(value) if isinstance(value, tuple) else quote(value)
        lines.append(f"set ::dutchman::cfg({key}) {word}")

    template = Path(__file__).with_name("template.tcl").read_text(encoding="utf-8")
    text = template.replace("# @CONFIG@", "\n".join(lines))
    return Recipe(paths.script, text, tuple(products), dcp)
