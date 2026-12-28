"""Prepare one project without side effects, then apply it under its writer lock."""

import os
from dataclasses import dataclass, field
from typing import Mapping, TextIO

from .arguments import Arguments
from .shared.build_directory import (
    Workspace,
    inspect_workspace,
    removable_outputs,
    remove_owned,
    workspace_writer,
)
from .shared.config import Project, load_config, read_manifest, validate_inputs
from .shared.errors import DutchmanError
from .shared.files import read_text, write_if_changed
from .shared.projects import ProjectInfo
from .shared.results import Result, load_build_state
from .vivado.generate import Recipe, generate, previous_stage, resolve_stages
from .vivado.paths import VivadoPaths
from .vivado.run import run, stage_status


@dataclass(frozen=True)
class Build:
    args: Arguments
    project: Project
    root: str
    recipe: Recipe | None = None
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


def prepare_build(args: Arguments, info: ProjectInfo) -> Build:
    """Resolve the requested work without writing files or acquiring a lock."""
    # Read the manifest and protect every declared input, including inactive hooks.
    data = read_manifest(info.config_path)
    project = load_config(info.config_path, data)
    if project.name != info.name:
        raise DutchmanError(f"{info.config_path}: project name changed since discovery")
    workspace = inspect_workspace(args.build_root, project)
    if args.target == "clean":
        return Build(args, project, workspace.root, removals=tuple(removable_outputs(workspace)))

    # Resolve saved or explicit bounds before checking stage dependencies.
    stages, dcp = resolve_stages(VivadoPaths(args.build_root, project), args)
    project = validate_inputs(info.config_path, data, stages)
    paths = VivadoPaths(args.build_root, project)
    recipe = generate(paths, stages, dcp)
    state = {}
    if args.target != "generate":
        state = load_build_state(paths.root)
        validate_starting_point(args, paths, recipe, state)

    # Keep the original contents so a second edit to an outdated file is visible.
    files = {recipe.path: recipe.text}
    if args.target in ("generate", "build"):
        files[paths.path("scripts", "recipe.json")] = recipe.selection()
    previous = {path: read_text(path) for path in files}
    changes = {path: text for path, text in files.items() if previous[path] != text}
    return Build(args, project, workspace.root, recipe, state, previous, changes)


def preview_build(build: Build, out: TextIO) -> None:
    command = build.args
    recipe = build.recipe
    changed = build.changes
    print(f"{build.project.name:<12} {build.root}", file=out)
    if recipe is None:
        print("  REMOVE   output" if build.removals else "  NOTHING  output", file=out)
        for path in build.removals:
            print(f"           remove:  {path}", file=out)
        return

    if command.target == "generate":
        print(f"  {'WRITE' if changed else 'NOTHING':<8} scripts    {recipe.path}", file=out)
        for path in changed:
            print(f"           output: {path}", file=out)
        return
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


def generate_build(build: Build) -> None:
    for path, text in build.changes.items():
        write_if_changed(path, text)


def clean_build(build: Build, workspace: Workspace, out: TextIO) -> None:
    for path in build.removals:
        remove_owned(workspace, path)
        print(f"{build.project.name}: removed {path}", file=out)


def execute_build(build: Build, out: TextIO, environ: Mapping[str, str] | None = None) -> int:
    """Recheck the plan under the lock and stop on any change or tool failure."""
    args = build.args
    project = build.project
    recipe = build.recipe

    # A no-op leaves even an empty workspace untouched.
    if args.target == "clean" and not build.removals:
        print(f"{project.name}: nothing to clean", file=out)
        return 0
    if args.target == "generate" and not build.changes:
        print(f"{project.name}: {recipe.path} (unchanged)", file=out)
        return 0

    with workspace_writer(
        args.build_root, project, create=recipe is not None, undo_on_refusal=True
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

        if recipe is None:
            clean_build(build, workspace, out)
            return 0

        generate_build(build)
        if args.target == "generate":
            print(f"{project.name}: wrote {recipe.path}", file=out)
            return 0

        paths = VivadoPaths(args.build_root, project)
        result = run(paths, workspace, recipe, build.state.copy(), out, environ)
        return 0 if result.ok else 1
