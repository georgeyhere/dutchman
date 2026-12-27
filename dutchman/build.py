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
from .shared.files import differs
from .vivado import build as vivado
from .vivado.generate import generate_all, write_scripts
from .vivado.paths import VivadoPaths


def build(command: BuildCommand, out: TextIO, environ: Mapping[str, str] | None = None) -> int:
    """Preview or execute a Make target. Only execution takes a writer lock."""
    if command.dry_run:
        print(
            f"dutchman: {command.typed} (dry run: nothing is written, locked or launched)", file=out
        )
        print(f"  build root: {command.build_root}", file=out)
        if command.dcp:
            print(f"  DCP:        {command.dcp} (external, read-only)", file=out)

    # Keep the exact files or hardware inputs checked for each project. A later
    # project's refusal must leave even the first project's directory untouched.
    removals = {}
    changed_scripts = {}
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
            elif command.target == "tcl":
                generated = generate_all(VivadoPaths(command.build_root, project))
                changed = [s for s in generated if differs(s.path, s.text)]
                changed_scripts[project.name] = (generated, changed)
                if command.dry_run:
                    action = "WRITE" if changed else "NOTHING"
                    print(
                        f"  {action:<8} scripts    {len(changed)} of {len(generated)} scripts would change",
                        file=out,
                    )
                    for script in changed:
                        print(f"           output: {script.path}", file=out)
            else:
                hardware[project.name] = vivado.check_inputs(
                    command, project, environ, preview_out=out if command.dry_run else None
                )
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
        elif command.target == "tcl":
            generated, changed = changed_scripts[project.name]
            _write_tcl(command, project, generated, changed, out)
        else:
            with workspace_writer(command.build_root, project, undo_on_refusal=True) as workspace:
                if not vivado.run_stages(
                    command, project, hardware[project.name], workspace, out, environ
                ):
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


def _write_tcl(command, project, generated, changed, out):
    written = []
    if changed:
        with workspace_writer(command.build_root, project, undo_on_refusal=True) as workspace:
            if (
                workspace.root != VivadoPaths(command.build_root, project).root
                or [s for s in generated if differs(s.path, s.text)] != changed
            ):
                raise DutchmanError(
                    f"{project.name}: scripts changed before the lock; nothing was written."
                )
            written = write_scripts(changed)
    print(
        f"{project.name}: {len(generated)} scripts in {os.path.dirname(generated[0].path)}"
        f" ({len(written)} changed)",
        file=out,
    )
