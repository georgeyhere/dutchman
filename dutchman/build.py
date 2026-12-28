"""Check all selected projects before writing to any of them."""

import os
from typing import Mapping, TextIO

from .arguments import BuildCommand
from .shared.build_directory import (
    clean_workspace,
    inspect_workspace,
    remove_owned,
    workspace_writer,
)
from .shared.errors import DutchmanError
from .shared.files import differs, write_if_changed
from .shared.results import record_problem
from .vivado.generate import generate, previous_stage, resolve_stages
from .vivado.paths import VivadoPaths
from .vivado.run import run, stage_status


def _prepare(command, paths):
    stages, dcp = resolve_stages(paths, command)
    recipe = generate(paths, stages, dcp)
    if stages[0] == "project" and not os.path.isfile(paths.project.config_path):
        raise DutchmanError(f"Missing project configuration: {paths.project.config_path}")
    upstream = {}
    if command.target != "generate":
        for stage in stages:
            problem = record_problem(paths, stage)
            if problem:
                raise DutchmanError(f"{paths.project.name}: {problem}")
        predecessor = previous_stage(paths.project, stages[0])
        if predecessor and not dcp:
            status = stage_status(paths, predecessor)
            if not status.current:
                remedy = command.format_make_command(predecessor, paths.project.name)
                source = recipe.stages[0].inputs[0]
                if not os.path.isfile(source):
                    reason = (
                        f" Its record says {status.reason}." if status.status != "missing" else ""
                    )
                    raise DutchmanError(
                        f"{paths.project.name}: {stages[0]} needs {source}, which does not exist."
                        f"{reason} Run {remedy} first."
                    )
                raise DutchmanError(
                    f"{paths.project.name}: {stages[0]} needs a current {predecessor} result, "
                    f"but {status.reason}. Run {remedy} first."
                )
            upstream[predecessor] = status.run_id
    files = {recipe.path: recipe.text}
    if command.target in ("generate", "build"):
        files[paths.path("scripts", "recipe.json")] = recipe.selection()
    changed = {path: text for path, text in files.items() if differs(path, text)}
    return recipe, upstream, changed


def _preview(command, recipe, changed, out):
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


def build(command: BuildCommand, out: TextIO, environ: Mapping[str, str] | None = None) -> int:
    """Preview or execute a Make target. Only execution takes a writer lock."""
    if command.dry_run:
        print(f"dutchman: {command.typed}", file=out)
        print(f"  build root: {command.build_root}", file=out)

    # Keep the exact files or hardware inputs checked for each project. A later
    # project's refusal must leave even the first project's directory untouched.
    removals = {}
    hardware = {}
    errors = []
    for project in command.projects:
        try:
            workspace = inspect_workspace(command.build_root, project)
            if command.dry_run:
                print(f"{project.name:<12} {workspace.root}", file=out)
            if command.target == "clean":
                files = clean_workspace(command.build_root, project, dry_run=True)
                removals[project.name] = files
                if command.dry_run:
                    print("  REMOVE   output" if files else "  NOTHING  output", file=out)
                    for path in files:
                        print(f"           remove:  {path}", file=out)
            else:
                paths = VivadoPaths(command.build_root, project)
                recipe, upstream, changed = hardware[project.name] = _prepare(command, paths)
                if command.dry_run:
                    _preview(command, recipe, changed, out)
                    for stage, run_id in upstream.items():
                        print(f"           uses:    {stage} run {run_id} (current)", file=out)
        except DutchmanError as exc:
            if command.dry_run:
                print(f"  {project.name} blocked: {exc}", file=out)
            errors.append(str(exc))
    if errors:
        raise DutchmanError("Nothing was changed.\n" + "\n".join(dict.fromkeys(errors)))
    if command.dry_run:
        return 0

    for project in command.projects:
        if command.target == "clean":
            _clean(command, project, removals[project.name], out)
            continue
        recipe, upstream, changed = hardware[project.name]
        if command.target == "generate" and not changed:
            print(f"{project.name}: {recipe.path} (unchanged)", file=out)
            continue
        with workspace_writer(command.build_root, project, undo_on_refusal=True) as workspace:
            paths = VivadoPaths(command.build_root, project)
            try:
                current = _prepare(command, paths)
            except DutchmanError as exc:
                raise DutchmanError(f"Refused under the lock; nothing was run.\n{exc}") from None
            if paths.root != workspace.root or current != hardware[project.name]:
                raise DutchmanError(
                    f"{project.name}: inputs or scripts changed before the lock; nothing was written."
                )
            for path, text in changed.items():
                write_if_changed(path, text)
            if command.target == "generate":
                print(f"{project.name}: wrote {recipe.path}", file=out)
            elif not run(paths, workspace, recipe, upstream, out, environ).ok:
                return 1
    return 0


def _clean(command, project, files, out):
    if not files:
        print(f"{project.name}: nothing to clean", file=out)
        return
    with workspace_writer(command.build_root, project, create=False) as workspace:
        if workspace is None or clean_workspace(command.build_root, project, dry_run=True) != files:
            raise DutchmanError(
                f"{project.name}: output files changed before the lock; nothing was removed."
            )
        for path in files:
            remove_owned(workspace, path)
            print(f"{project.name}: removed {path}", file=out)
