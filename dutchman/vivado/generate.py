"""Select a hardware range and render one linear Vivado batch script."""

import json
import os
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..shared.config import Project
from ..shared.errors import DutchmanError
from ..shared.tcl import quote
from . import ops
from .paths import VivadoPaths, required_products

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

    def selection(self) -> str:
        return (
            json.dumps(
                dict(START=self.stages[0].stage, STOP=self.stages[-1].stage, DCP=self.dcp or ""),
                indent=2,
            )
            + "\n"
        )


def _read(path):
    try:
        with open(path, encoding="utf-8") as stream:
            data = json.load(stream)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError) as exc:
        raise DutchmanError(f"Cannot read recipe {path}: {exc}") from exc
    if (
        not isinstance(data, dict)
        or data.keys() != {"START", "STOP", "DCP"}
        or not all(isinstance(value, str) and "\0" not in value for value in data.values())
        or not data["START"]
        or not data["STOP"]
        or (data["DCP"] and not os.path.isabs(data["DCP"]))
    ):
        raise DutchmanError(f"Invalid recipe {path}. Run make generate again.")
    return data


def resolve_stages(
    paths: VivadoPaths, command: "Arguments"
) -> tuple[tuple[str, ...], str | None]:
    if command.target in STAGE_OF:
        return (STAGE_OF[command.target],), command.dcp
    path = paths.path("scripts", "recipe.json")
    start, stop, dcp = command.start, command.stop, command.dcp
    if command.target == "build" and not (start or stop or dcp):
        saved = _read(path)
        start, stop, dcp = (saved.get(key, "") for key in ("START", "STOP", "DCP"))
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
    alias = _hard_link_into(real, paths.root)
    if alias:
        raise DutchmanError(f"DCP={path} is a hard link to {alias} inside the workspace.")


def _hard_link_into(real, workspace):
    """A file inside workspace with real's (st_dev, st_ino), if any. Symlinks
    are not followed; an absent workspace holds nothing."""
    try:
        st = os.stat(real)
    except OSError:
        return None
    if st.st_nlink < 2 or not os.path.isdir(workspace):
        return None
    key = (st.st_dev, st.st_ino)
    for top, dirs, files in os.walk(workspace, followlinks=False):
        for name in files:
            path = os.path.join(top, name)
            try:
                lst = os.lstat(path)
            except OSError:
                continue
            if (lst.st_dev, lst.st_ino) == key:
                return path
    return None


def resolve_input(paths: VivadoPaths, stage: str) -> str:
    if stage == "project":
        return paths.project.config_path
    if stage == "synth":
        return paths.xpr
    return paths.checkpoint(previous_stage(paths.project, stage))


"""
Generate a Vivado build recipe for the specified stages.
Args:
    paths (VivadoPaths): The Vivado project paths.
    stages (tuple[str, ...]): The Vivado stages to generate.
    dcp (str | None, optional): The input DCP file for re-entrant builds. Defaults to None.
Returns:
    Recipe: The generated Vivado build recipe.
"""
def generate(paths: VivadoPaths, stages: tuple[str, ...], dcp: str | None = None) -> Recipe:
    project = paths.project
    if not stages:
        raise DutchmanError("Select at least one Vivado stage.")
    if dcp:
        check_input(dcp, paths, stages[0])

    # Start with the Vivado TCL script Dutchman header.
    tcl = [
        "# Dutchman Vivado build",
        "set dutchman_run manual",
        "if {[info exists ::env(DUTCHMAN_RUN_ID)]} {set dutchman_run $::env(DUTCHMAN_RUN_ID)}",
    ]

    # Common Vivado config.
    tcl += ops.set_threads(project.jobs)
    if stages[0] in ("project", "synth") and project.board_repos:
        tcl += ops.set_board_repos(project.board_repos)


    # Generate TCL for each requested stage.
    products = []
    for index, stage in enumerate(stages):
        step = project.step(stage)
        first = index == 0

        # Check if we're generating for a re-entrant build (starting from a DCP)
        if first and dcp:
            source = dcp
        else:
            source = resolve_input(paths, stage)


        # Determine the required output products for this stage
        outputs = tuple(path for _, path in required_products(paths, stage))
        products.append(Stage(stage, (source,), outputs))

        # TCL marker for start of stage block
        tcl += ["", f"# {stage}", f'puts "DUTCHMAN: $dutchman_run {stage} starting"']

        #--------------------------#
        # Vivado Project Setup     #
        #--------------------------#
        if stage == "project":

            # Project creation
            tcl += ops.create_project(project, paths.project_dir)
            if project.board_part:
                tcl += ops.set_board_part(project.board_part)

            # IP repositories
            if project.ip_repos:
                tcl += ops.set_ip_repos(project.ip_repos)
            staging = ops.standalone_ip_staging_dir(paths.project_dir)
            tcl += ops.clear_ip(ops.project_ip_dirs(paths.project_dir, project.name), staging)

            # Project-specific pre-setup hooks here!
            tcl += ops.source_tcl(step.hooks.pre)

            # Add source files, IP, and constraints to the project
            if project.rtl:
                tcl += ops.add_files(project.rtl, "sources_1")
            if project.ip:
                tcl += ops.import_ip(project.ip, project.ip_repos, staging)
            if project.constraints:
                tcl += ops.add_files(project.constraints, "constrs_1")

            # Block design recreation + IP generation
            for bd in project.block_designs:
                tcl += ops.create_block_design(bd, project.ip_repos)
            if project.ip:
                tcl += ops.generate_ip()


            tcl += ops.set_top(project.top)
            tcl += ops.update_compile_order()

            # Project-specific post-setup hooks here!
            tcl += ops.source_tcl(step.hooks.post)

            # If specified, support writing pre-synth XSA
            if project.block_designs:
                tcl += ops.write_xsa(paths.early_xsa)

            # ... and drop out if no synthesis / implementation requested
            if "synth" not in stages:
                tcl += ops.close_project()

        #--------------------------------#
        # Vivado Implementation Flow     #
        #--------------------------------#
        else:

            # Write the TCL commands for the current stage setup
            if stage == "synth":
                if first:
                    tcl += ops.open_project(source)

                # Pre-synthesis setup
                tcl += ops.update_compile_order()
                tcl += ops.configure_synth(step.args)

            elif first or stage == "opt":
                tcl += ops.open_dcp(source)

                if first:
                    state = {"phys_opt": "placed", "route": "placed", "bitstream": "routed"}.get(
                        stage, "unplaced"
                    )
                    tcl += ops.checkpoint_guard(project.part, state)

            # Run pre-stage hooks
            tcl += ops.source_tcl(step.hooks.pre)

            # Create the stage directory if it doesn't exist
            tcl.append(f"file mkdir {quote(paths.stage_dir(stage))}")

            if stage == "synth":
                tcl += ops.run_synth(project.jobs)
            elif stage == "bitstream":
                tcl += ops.write_bitstream(paths.bitstream)
                if project.block_designs:
                    tcl += ops.write_xsa(paths.final_xsa, include_bit=True)
            elif stage == "opt":
                tcl += ops.run_opt(step.directive)
            elif stage == "place":
                tcl += ops.run_place(step.directive)
            elif stage == "phys_opt":
                tcl += ops.run_phys_opt(step.directive)
            elif stage == "route":
                tcl += ops.run_route(step.directive)

            # Run post-stage hooks
            tcl += ops.source_tcl(step.hooks.post)

            # Save the checkpoint and reports for this stage
            if stage != "bitstream":
                tcl += ops.write_dcp(paths.checkpoint(stage))
                tcl += ops.write_reports(paths, stage)
            if stage == "synth":
                tcl += ops.close_project()

        # TCL marker for end of stage block
        tcl.append(f'puts "DUTCHMAN: $dutchman_run {stage} complete"')

    return Recipe(paths.script, "\n".join(tcl) + "\n", tuple(products), dcp)
