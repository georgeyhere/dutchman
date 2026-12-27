"""Check Vivado inputs, preview stage scripts and run the selected stages."""

import os
from dataclasses import dataclass
from typing import Mapping, TextIO

from ..arguments import BuildCommand
from ..shared.build_directory import Workspace
from ..shared.config import Project
from ..shared.errors import DutchmanError
from ..shared.results import record_problem
from .dcp import check_input
from .generate import generate, write_scripts
from .installation import resolve_executable
from .paths import VivadoPaths
from .result_checks import MISSING, stage_status
from .run import begin_run, run_vivado_session
from .script import StageScript
from .stages import STAGE_OF, previous_stage, stages_for


@dataclass(frozen=True)
class VivadoInputs:
    """The executable, Tcl and local result a Vivado invocation will consume."""

    executable: str
    scripts: tuple[StageScript, ...]
    upstream: dict[str, str]


def _check_dcp(command, project, when):
    checkpoint = command.checkpoint
    try:
        current = check_input(checkpoint.path, project, command.build_root, checkpoint.stage)
    except DutchmanError as exc:
        raise DutchmanError(
            f"{project.name}: DCP= refused {when}; nothing was run.\n{exc}"
        ) from None
    if current.provenance != checkpoint.provenance:
        raise DutchmanError(
            f"{project.name}: DCP={checkpoint.path} changed {when} (content, size or file identity differs); nothing was run."
        )


def check_inputs(
    command: BuildCommand,
    project: Project,
    environ: Mapping[str, str] | None,
    *,
    locked: bool = False,
    preview_out: TextIO | None = None,
) -> VivadoInputs:
    """Validate each stage without writing, locking or starting Vivado."""
    paths = VivadoPaths(command.build_root, project)
    stages = stages_for(project) if command.target == "hw" else [STAGE_OF[command.target]]
    if command.checkpoint:
        _check_dcp(command, project, "under the lock" if locked else "before the lock")

    scripts = tuple(generate(paths, stage, command.checkpoint) for stage in stages)
    try:
        executable = resolve_executable("vivado", project.vivado_version, environ)
        upstream = _check_stage_inputs(command, paths, scripts)
    except DutchmanError:
        if preview_out is not None:
            for script in scripts:
                print(f"  BLOCKED  {script.stage}", file=preview_out)
                _show_files(script, preview_out)
        raise
    inputs = VivadoInputs(executable, scripts, upstream)
    if preview_out is not None:
        _preview(command, project, inputs, preview_out)
    return inputs


def _check_stage_inputs(command, paths, scripts):
    project = paths.project
    produced = set()
    for script in scripts:
        stage = script.stage
        problem = record_problem(paths, stage)
        if problem:
            raise DutchmanError(f"{project.name}: {problem}")
        if command.checkpoint:
            return {}
        for path in script.inputs:
            if path in produced or os.path.isfile(path):
                continue
            message = f"{project.name}: {stage} needs {path}, which does not exist."
            predecessor = previous_stage(project, stage)
            if predecessor:
                status = stage_status(paths, predecessor)
                if status.status != MISSING:
                    message += f" Its record says {status.reason}."
                message += f" Run {command.format_make_command(predecessor, project.name)} first."
            raise DutchmanError(message)
        produced.update(script.outputs)

    # Only a standalone stage consumes a previous invocation's local result.
    if command.target == "hw":
        return {}
    stage = scripts[0].stage
    predecessor = previous_stage(project, stage)
    if not predecessor:
        return {}
    status = stage_status(paths, predecessor)
    if not status.current:
        raise DutchmanError(
            f"{project.name}: {stage} needs a current {predecessor} result, "
            f"but {status.reason}. Run {command.format_make_command(predecessor, project.name)} first."
        )
    return {predecessor: status.run_id}


def _show_files(script, out):
    for path in script.inputs:
        print(f"           input:   {path}", file=out)
    for path in script.outputs:
        print(f"           output: {path}", file=out)


def _preview(command, project, inputs, out):
    if command.target == "hw":
        reason = "hw runs every enabled stage"
        if project.hw_session == "single":
            driver = VivadoPaths(command.build_root, project).driver("<run-id>", "hw")
            print(f"           session: {driver}", file=out)
            reason += " (one session)"
        else:
            reason += " (one process per stage)"
    elif command.checkpoint:
        reason = (
            "explicit stage from a supplied checkpoint; it does not certify local upstream stages"
        )
    else:
        reason = "explicit stage in a fresh process"
    print(f"           tool:    {inputs.executable} (version not probed)", file=out)
    for script in inputs.scripts:
        print(f"  RUN      {script.stage:<10} {reason}", file=out)
        _show_files(script, out)
        for stage, run_id in inputs.upstream.items():
            print(f"           uses:    {stage} run {run_id} (current)", file=out)
    if command.checkpoint:
        origin = command.checkpoint.provenance
        print(f"           origin:  {origin.origin} file", file=out)
        if origin.candidate_origin:
            print(
                f"           candidate: Dutchman {origin.candidate_project}/{origin.candidate_stage}"
                f" in {origin.candidate_build_root} ({origin.candidate_status}; needs producer evidence)",
                file=out,
            )
        print(f"           sha256:  {origin.sha256} ({origin.size} bytes)", file=out)
        for note in command.checkpoint.unchecked:
            print(f"           unchecked: {note}", file=out)


def run_stages(
    command: BuildCommand,
    project: Project,
    inputs: VivadoInputs,
    ws: Workspace,
    out: TextIO,
    environ: Mapping[str, str] | None,
) -> bool:
    """Recheck under the writer lock, then run Vivado until a session fails."""
    paths = VivadoPaths(command.build_root, project)
    try:
        current = check_inputs(command, project, environ, locked=True)
    except DutchmanError as exc:
        raise DutchmanError(f"Refused under the lock; nothing was run.\n{exc}") from None
    if paths.root != ws.root or current != inputs:
        raise DutchmanError(
            f"{project.name}: Vivado inputs changed before the lock; nothing was run."
        )
    if command.checkpoint:
        # Generation can take time. Verify the external file again immediately before writing.
        _check_dcp(command, project, "before the stage started")

    scripts = list(inputs.scripts)
    write_scripts(scripts)
    mode = project.hw_session if command.target == "hw" else "explicit"
    sessions = [scripts] if mode == "single" else [[script] for script in scripts]
    run_id = begin_run(paths, ws)
    upstream = inputs.upstream
    for session in sessions:
        result = run_vivado_session(
            paths,
            ws,
            run_id,
            session,
            chain=mode == "single",
            vivado=inputs.executable,
            mode=mode,
            upstream=upstream,
            provenance=command.checkpoint.provenance if command.checkpoint else None,
            out=out,
            environ=environ,
        )
        if not result.ok:
            return False
        last_stage = session[-1].stage
        upstream = {last_stage: result.run_id(last_stage)}
    return True
