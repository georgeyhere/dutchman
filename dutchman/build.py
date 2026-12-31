"""Prepare one project without side effects, then apply it under its writer lock."""

import json
import os
from dataclasses import dataclass, field, replace
from typing import Mapping, TextIO

from .arguments import Arguments, resolve_recipe
from .shared.build_directory import (
    Workspace,
    inspect_workspace,
    owned_path,
    removable_outputs,
    remove_owned,
    workspace_writer,
)
from .shared.config import SIMULATORS, Project, load_config, read_manifest, validate_inputs
from .shared.errors import DutchmanError
from .shared.files import read_text, write_if_changed
from .shared.projects import ProjectInfo
from .shared.results import Result, load_build_state, save_build_state
from .shared.sim import (
    SimPaths,
    SimRecipe,
    group_by_simulator,
    parse_sim_options,
    run_recipe as run_simulation,
    select_sets,
)
from .verilator.generate import generate as generate_verilator
from .xsim.generate import generate as generate_xsim
from .vitis.generate import (
    Recipe as VitisRecipe,
    generate as generate_software,
    resolve_xsa,
    select_apps,
)
from .vitis.paths import VitisPaths
from .vitis.run import run as run_software
from .vivado.generate import Recipe, generate, previous_stage, resolve_stages
from .vivado.paths import STAGE_DIRS, VivadoPaths
from .vivado.run import run, stage_status


SIM_GENERATORS = {
    "verilator": generate_verilator,
    "xsim": generate_xsim,
}


@dataclass(frozen=True)
class Build:
    args: Arguments
    project: Project
    root: str
    hardware: Recipe | None = None
    software: VitisRecipe | None = None
    simulations: tuple[SimRecipe, ...] = ()
    forget: tuple[str, ...] = ()
    state: dict[str, Result] = field(default_factory=dict)
    previous: dict[str, str | None] = field(default_factory=dict)
    changes: dict[str, str] = field(default_factory=dict)
    removals: tuple[str, ...] = ()


def validate_starting_point(
    command: Arguments, paths: VivadoPaths, recipe: Recipe, state: dict[str, Result]
) -> None:
    first = recipe.stages[0].stage
    predecessor = previous_stage(paths.project, first)
    if not predecessor or recipe.dcp:
        return

    status = stage_status(paths, predecessor, state)
    if status.current:
        return

    remedy = command.format_make_command(predecessor, paths.project.name)
    source = recipe.stages[0].inputs[0]
    if not os.path.isfile(source):
        reason = f" Its record says {status.reason}." if status.status != "missing" else ""
        raise DutchmanError(
            f"{paths.project.name}: {first} needs {source}, which does not exist."
            f"{reason} Run {remedy} first."
        )
    raise DutchmanError(
        f"{paths.project.name}: {first} needs a current {predecessor} result, "
        f"but {status.reason}. Run {remedy} first."
    )


def prepare_clean(args: Arguments, project: Project, workspace: Workspace) -> Build:
    """Limit a scoped clean to its own files and active results."""
    root = workspace.root
    if not args.flow or args.flow == "all":
        return Build(args, project, root, removals=tuple(removable_outputs(workspace)))

    state = load_build_state(root)
    paths = VitisPaths(args.build_root, project)
    if args.app:
        select_apps(project, args.app)
        files = [paths.app_dir(args.app)]
        keys = [f"app:{args.app}"]
    elif args.flow == "sw":
        files = [paths.workspace, paths.script, paths.log]
        keys = [key for key in state if key == "platform" or key.startswith("app:")]
    elif args.flow == "sim":
        sim_paths = SimPaths(args.build_root, project)
        files = [sim_paths.sim_dir]
        for tool in SIMULATORS:
            files.extend([sim_paths.script(tool), sim_paths.log(tool)])
        keys = [key for key in state if key.startswith("sim:")]
    else:
        hardware = VivadoPaths(args.build_root, project)
        files = [hardware.stage_dir(stage) for stage in STAGE_DIRS]
        files.extend(
            [
                hardware.path("xsa"),
                hardware.script,
                hardware.log,
                hardware.path("logs", "vivado.stdout"),
            ]
        )
        keys = list(STAGE_DIRS)

    # Forget the saved selection only if this clean affects it.
    selection = os.path.join(root, "scripts", "recipe.json")
    previous = {selection: read_text(selection)}
    if previous[selection] is not None:
        saved = resolve_recipe(replace(args, target="build", flow="", app=None), selection)
        if saved.flow in (args.flow, "all") and (not args.app or args.app == saved.app):
            files.append(selection)
    removals = tuple(owned_path(workspace, path) for path in files if os.path.lexists(path))
    forget = tuple(key for key in keys if key in state)
    return Build(
        args, project, root, state=state, previous=previous, removals=removals, forget=forget
    )


def prepare_build(args: Arguments, info: ProjectInfo) -> Build:
    """Resolve the requested work without writing files or acquiring a lock."""
    data = read_manifest(info.config_path)
    project = load_config(info.config_path, data)
    if project.name != info.name:
        raise DutchmanError(f"{info.config_path}: project name changed since discovery")
    workspace = inspect_workspace(args.build_root, project)
    root = workspace.root
    if args.target == "clean":
        return prepare_clean(args, project, workspace)

    if args.target == "test" or (args.target == "generate" and args.flow == "sim"):
        sim_opts = parse_sim_options(args)
        project = validate_inputs(info.config_path, data, (), sim=True, sim_name=sim_opts.sim)
        state = load_build_state(root) if args.target != "generate" else {}
        sim_paths = SimPaths(args.build_root, project)
        selected = select_sets(project, sim_paths, args)
        simulations = tuple(
            SIM_GENERATORS[tool](project, sim_paths, tool_sets)
            for tool, tool_sets in group_by_simulator(selected)
        )
        files = {recipe.path: recipe.text for recipe in simulations}
        previous = {path: read_text(path) for path in files}
        changes = {path: text for path, text in files.items() if previous[path] != text}
        return Build(
            args,
            project,
            root,
            simulations=simulations,
            state=state,
            previous=previous,
            changes=changes,
        )

    selection = owned_path(workspace, os.path.join(root, "scripts", "recipe.json"))
    command = resolve_recipe(args, selection)
    hardware = software = None
    stages = ()
    dcp = None
    if command.flow != "sw":
        stages, dcp = resolve_stages(VivadoPaths(args.build_root, project), command)

    needs_software = command.flow == "sw" or (command.flow == "all" and bool(project.apps))
    project = validate_inputs(
        info.config_path, data, stages, software=needs_software, app=command.app
    )
    state = load_build_state(root) if args.target != "generate" else {}
    files = {}

    #--------------------------#
    # Hardware Recipe          #
    #--------------------------#

    if stages:
        paths = VivadoPaths(args.build_root, project)
        hardware = generate(paths, stages, dcp)
        if args.target != "generate":
            validate_starting_point(command, paths, hardware, state)
        files[hardware.path] = hardware.text
        saved = dict(FLOW=command.flow, START=stages[0], STOP=stages[-1], DCP=dcp or "")

    #--------------------------#
    # Software Recipe          #
    #--------------------------#

    if needs_software:
        apps = select_apps(project, command.app)
        pending = not command.xsa and ("project" in stages or args.target == "generate")
        xsa = resolve_xsa(project, root, command.xsa, state.get("project"), pending=pending)
        vitis = VitisPaths(args.build_root, project)
        software = generate_software(project, vitis, xsa, apps, pending_xsa=pending)
        files[software.path] = software.text
        if not hardware:
            # An external handoff applies to one execution, including generate then build.
            external = command.xsa if args.target == "generate" else None
            saved = dict(FLOW="sw", APP=command.app or "", XSA=external or "")

    if args.target in ("generate", "build"):
        files[selection] = json.dumps(saved, indent=2) + "\n"

    # Keep both the current and planned contents for comparison under the lock.
    previous = {path: read_text(path) for path in files}
    changes = {path: text for path, text in files.items() if previous[path] != text}
    return Build(
        args, project, root, hardware, software, state=state, previous=previous, changes=changes
    )


def preview_build(build: Build, out: TextIO) -> None:
    print(f"{build.project.name:<12} {build.root}", file=out)
    if build.args.target == "clean":
        print(
            "  REMOVE   output" if build.removals or build.forget else "  NOTHING  output", file=out
        )
        for path in build.removals:
            print(f"           remove:  {path}", file=out)
        for key in build.forget:
            print(f"           forget:  {key}", file=out)
        return

    if build.args.target == "generate":
        for recipe in (build.hardware, build.software, *build.simulations):
            if recipe:
                action = "WRITE" if recipe.path in build.changes else "NOTHING"
                print(f"  {action:<8} scripts    {recipe.path}", file=out)
        for path in build.changes:
            print(f"           output: {path}", file=out)
        return

    if build.hardware:
        recipe = build.hardware
        print(f"           script: {recipe.path}", file=out)
        if recipe.dcp:
            print(f"           DCP: {recipe.dcp} (external, read-only)", file=out)
        for step in recipe.stages:
            print(f"  RUN      {step.stage}", file=out)
            for path in step.inputs:
                print(f"           input:   {path}", file=out)
            for path in step.outputs:
                print(f"           output: {path}", file=out)
        predecessor = previous_stage(build.project, recipe.stages[0].stage)
        if predecessor and not recipe.dcp:
            run_id = build.state[predecessor].run_id
            print(f"           uses:    {predecessor} run {run_id} (current)", file=out)

    if build.software:
        config = build.software.config
        print(f"           script: {build.software.path}", file=out)
        print(f"           XSA:    {config['platform']['xsa']}", file=out)
        print(f"           Vitis:  {config['workspace']}", file=out)
        if build.software.settings is None:
            print("  CHECK    platform after hardware export", file=out)
        elif build.software.reuse_platform():
            print("  REUSE    platform and BSP", file=out)
        elif os.path.exists(config["workspace"]):
            print("  REPLACE  Vitis workspace including all applications", file=out)
        else:
            print("  CREATE   platform and BSP", file=out)
        for name, app in config["apps"].items():
            print(f"  RUN      app:{name}", file=out)
            print(f"           output: {app['elf']}", file=out)

    for sim_recipe in build.simulations:
        print(f"           script: {sim_recipe.path}", file=out)
        for entry in sim_recipe.sets:
            for case in entry.cases:
                waves = ", waves" if case.waves else ""
                print(
                    f"  RUN      sim:{entry.sim_set.name}/{case.test} "
                    f"({entry.simulator}, seed {case.seed}{waves})",
                    file=out,
                )


def generate_build(build: Build) -> None:
    for path, text in build.changes.items():
        write_if_changed(path, text)


def clean_build(build: Build, workspace: Workspace, out: TextIO) -> None:
    if build.forget:
        state = {key: value for key, value in build.state.items() if key not in build.forget}
        save_build_state(workspace.root, state)
    for path in build.removals:
        remove_owned(workspace, path)
        print(f"{build.project.name}: removed {path}", file=out)


def execute_build(build: Build, out: TextIO, environ: Mapping[str, str] | None = None) -> int:
    """Recheck the plan under the lock and stop on any change or tool failure."""
    args = build.args
    project = build.project
    scripts = ", ".join(r.path for r in (build.hardware, build.software, *build.simulations) if r)

    # A no-op leaves even an empty workspace untouched.
    if args.target == "clean" and not build.removals and not build.forget:
        print(f"{project.name}: nothing to clean", file=out)
        return 0
    if args.target == "generate" and not build.changes:
        print(f"{project.name}: {scripts} (unchanged)", file=out)
        return 0

    with workspace_writer(
        args.build_root, project, create=args.target != "clean", undo_on_refusal=True
    ) as workspace:
        # Re-read the manifest, file patterns, scripts and build state under the lock.
        try:
            current = prepare_build(args, ProjectInfo(project.name, project.config_path))
        except DutchmanError as exc:
            raise DutchmanError(f"Refused under the lock; nothing was run.\n{exc}") from None
        if workspace is None or workspace.root != build.root or current != build:
            raise DutchmanError(
                f"{project.name}: inputs or scripts changed before the lock; nothing was written."
            )

        #--------------------------#
        # Apply the Selected Work  #
        #--------------------------#

        if args.target == "clean":
            clean_build(build, workspace, out)
            return 0

        generate_build(build)
        if args.target == "generate":
            print(f"{project.name}: wrote {scripts}", file=out)
            return 0

        state = build.state.copy()
        if build.hardware:
            paths = VivadoPaths(args.build_root, project)
            if not run(paths, workspace, build.hardware, state, out, environ).ok:
                return 1

        if build.software:
            vitis = VitisPaths(args.build_root, project)
            if not run_software(vitis, workspace, build.software, state, out, environ):
                return 1

        if build.simulations:
            ok = True
            for sim_recipe in build.simulations:
                if not run_simulation(workspace, sim_recipe, state, out, environ):
                    ok = False
            if not ok:
                return 1
        return 0
