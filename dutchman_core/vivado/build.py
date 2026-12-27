"""Select Vivado stages and check their inputs before running the approved scripts."""

import os
from typing import Mapping, TextIO

from ..arguments import BuildCommand
from ..shared.build_directory import Workspace
from ..shared.build_steps import NOTHING, RUN, WRITE, BuildStep
from ..shared.config import Project
from ..shared.errors import DutchmanError
from ..shared.results import record_problem
from .dcp import check_input
from .generate import generate, generate_all, write_scripts
from .installation import resolve_executable
from .paths import VivadoPaths, required_products
from .result_checks import MISSING, stage_status
from .run import begin_run, run_vivado_session
from .stages import DCP_STAGES, STAGE_OF, previous_stage, stages_for


def plan(
    command: BuildCommand,
    project: Project,
    refused: tuple[str, ...],
    new_workspace: bool,
    environ: Mapping[str, str] | None,
) -> list[BuildStep]:
    """Check scripts, input files and the tool installation without launching Vivado."""
    paths = VivadoPaths(command.build_root, project)
    if command.target == "tcl":
        return _plan_tcl(project, paths, refused, new_workspace)
    return _plan_stages(command, project, paths, refused, new_workspace, environ)


def _plan_tcl(project, paths, refused, new_workspace):
    stage_scripts = generate_all(paths)
    # A refused workspace is not read through.
    changed = (
        ()
        if refused
        else tuple(stage_script.path for stage_script in stage_scripts if _differs(stage_script))
    )
    reason = f"{len(changed)} of {len(stage_scripts)} scripts would change" + (
        "; creates and marks the workspace" if new_workspace else ""
    )
    return [
        BuildStep(
            project.name,
            paths.root,
            "scripts",
            WRITE if changed else NOTHING,
            reason,
            outputs=changed,
            blocked=refused,
        )
    ]


def _plan_stages(command, project, paths, refused, new_workspace, environ):
    """One RUN step per stage: every enabled stage for hw, else the one named stage.

    Blockers for each step, in order: workspace refusal, tool, the stage's own
    records, then either the supplied checkpoint or the local predecessor.
    """
    target = command.target
    tool, tool_blocked = _resolve_tool(project, environ)
    stages = stages_for(project) if target == "hw" else [STAGE_OF[target]]
    session = None
    if target == "hw" and project.hw_session == "single":
        # The run id is chosen when the run starts; a preview names the pattern.
        session = os.path.join(paths.path("scripts"), "<run-id>", "hw.tcl")
    supplied = command.checkpoint is not None and target in DCP_STAGES
    checkpoint, checkpoint_problem = None, None
    if supplied:
        checkpoint, checkpoint_problem = _check_supplied_checkpoint(command, project)
    # Each requested stage is generated once; the producer map needs only the
    # declared products, not the Tcl text.
    stage_scripts = [generate(paths, stage, checkpoint) for stage in stages]
    producers = {
        path: stage for stage in stages_for(project) for _, path in required_products(paths, stage)
    }
    produced = set()
    steps = []
    for index, stage_script in enumerate(stage_scripts):
        stage = stage_script.stage
        blocked = list(refused) + list(tool_blocked)
        if not refused:
            # The stage's own records must accept a new run; a corrupt or
            # unknown-schema history is refused before anything is written.
            problem = record_problem(paths, stage)
            if problem:
                blocked.append(f"{project.name}: {problem}")
        unchecked = ()
        provenance = None
        upstream = ()
        if supplied:
            inputs = (command.dcp,)
            if checkpoint_problem:
                blocked.append(checkpoint_problem)
            else:
                unchecked = checkpoint.unchecked
                provenance = checkpoint.provenance
        else:
            inputs = stage_script.inputs
            missing = _missing_inputs(
                command, project, paths, stage_script, produced, producers, refused
            )
            blocked.extend(missing)
            # hw runs the predecessor itself; a refused workspace is not read through.
            if target != "hw" and not refused and not missing:
                upstream, problem = _current_predecessor(command, project, paths, stage)
                if problem:
                    blocked.append(problem)
        steps.append(
            BuildStep(
                project.name,
                paths.root,
                stage,
                RUN,
                _hardware_reason(target, session, provenance, index == 0 and new_workspace),
                inputs=tuple(inputs),
                outputs=stage_script.outputs,
                blocked=tuple(blocked),
                session=session,
                tool=tool,
                unchecked=unchecked,
                provenance=provenance,
                upstream=upstream,
            )
        )
        produced.update(stage_script.outputs)
    return steps


def _resolve_tool(project, environ):
    """(executable, ()) or (None, (why it cannot be found,)). Not probed."""
    try:
        return resolve_executable("vivado", project.vivado_version, environ), ()
    except DutchmanError as exc:
        return None, (str(exc),)


def _check_supplied_checkpoint(command, project):
    """(CheckpointInput, None) or (None, why DCP= is refused).

    parse_command() already validated DCP=; it is validated again here so
    the recheck under the lock reads the file (and its hash) afresh rather
    than trusting the decode-time result.
    """
    stage = STAGE_OF[command.target]
    try:
        checkpoint = check_input(
            command.checkpoint.path,
            project,
            command.build_root,
            stage,
        )
    except DutchmanError as exc:
        return None, str(exc)
    return checkpoint, None


def _missing_inputs(command, project, paths, stage_script, produced, producers, refused):
    """Why each local input the stage reads is unavailable; empty if all are.

    An input an earlier step in this pass produces counts as available.
    """
    problems = []
    predecessor = previous_stage(paths.project, stage_script.stage)
    for need in stage_script.inputs:
        if need in produced or os.path.isfile(need):
            continue
        producer = producers.get(need)
        note = ""
        if producer is not None and producer == predecessor and not refused:
            # Still explain what the predecessor's own record says.
            status = stage_status(paths, producer)
            if status.status != MISSING:
                note = f" Its record says {status.reason}."
        fix = ""
        if producer:
            target = "bit" if producer == "bitstream" else producer
            fix = f" Run {command.format_make_command(target, project.name)} first."
        problems.append(
            f"{project.name}: {stage_script.stage} needs {need}, which does not exist.{note}{fix}"
        )
    return problems


def _current_predecessor(command, project, paths, stage):
    """(((predecessor, run id),), None) when the predecessor's result is current,
    else ((), why not). A stage without a predecessor needs nothing."""
    predecessor = previous_stage(paths.project, stage)
    if predecessor is None:
        return (), None
    status = stage_status(paths, predecessor)
    if status.current:
        return ((predecessor, status.run_id),), None
    return (), (
        f"{project.name}: {stage} needs a current {predecessor} result, "
        f"but {status.reason}. Run {command.format_make_command(predecessor, project.name)} "
        "first."
    )


def _hardware_reason(target, session, provenance, creates_workspace):
    if target == "hw":
        reason = "hw runs every enabled stage; result reuse arrives in Phase 3" + (
            " (one session)" if session else " (one process per stage)"
        )
    elif provenance is not None:
        reason = (
            "explicit stage from a supplied checkpoint, in a fresh process; it does "
            "not certify local upstream stages"
        )
    else:
        reason = "explicit stage: runs even when its result is current, in a fresh process"
    if creates_workspace:
        reason += "; creates and marks the workspace"
    return reason


def _differs(script):
    try:
        with open(script.path, encoding="utf-8") as f:
            return f.read() != script.text
    except OSError:
        return True


def write_tcl(
    command: BuildCommand, project: Project, project_steps: list[BuildStep], out: TextIO
) -> None:
    """Write only changed scripts. The caller holds the lock when files change."""
    paths = VivadoPaths(command.build_root, project)
    scripts = generate_all(paths)
    changed_paths = {p for step in project_steps for p in step.outputs}
    written = (
        write_scripts([script for script in scripts if script.path in changed_paths])
        if changed_paths
        else []
    )
    print(
        f"{project.name}: {len(scripts)} scripts in {os.path.dirname(scripts[0].path)}"
        f" ({len(written)} changed)",
        file=out,
    )


def _sessions(project_steps, stage_scripts):
    """Group stage scripts into Vivado sessions, in step order.

    A single-session hw step names its shared session script: every step's stage
    then runs in one session. Otherwise each step's stage gets its own session.
    """
    by_stage = {stage_script.stage: stage_script for stage_script in stage_scripts}
    if project_steps[0].session is not None:
        return [[by_stage[step.result] for step in project_steps]]
    return [[by_stage[step.result]] for step in project_steps]


def _approved_checkpoint(command, project, step, when):
    """Re-read DCP= and require exactly the provenance the step approved."""
    try:
        checkpoint = check_input(command.checkpoint.path, project, command.build_root, step.result)
    except DutchmanError as exc:
        raise DutchmanError(
            f"{project.name}: DCP= refused {when}; nothing was run.\n{exc}"
        ) from None
    if checkpoint.provenance != step.provenance:
        raise DutchmanError(
            f"{project.name}: DCP={command.checkpoint.path} changed {when} (content, size or "
            "file identity differs from the approved step); nothing was run. Run the "
            "command again (append DRYRUN=1 to preview it)."
        )
    return checkpoint


def check_before_lock(command: BuildCommand, project: Project, step: BuildStep) -> None:
    """Reject a changed external DCP before creating the build directory."""
    if step.provenance is not None:
        _approved_checkpoint(command, project, step, "before the lock")


def run_stages(
    command: BuildCommand,
    project: Project,
    project_steps: list[BuildStep],
    ws: Workspace,
    out: TextIO,
    environ: Mapping[str, str] | None,
) -> bool:
    """Write scripts and run Vivado under the caller's lock. Stop on the first failure."""
    paths = VivadoPaths(command.build_root, project)
    first_step = project_steps[0]
    supplied = first_step.provenance is not None  # DCP= feeds the one explicit stage
    if supplied:
        checkpoint = _approved_checkpoint(command, project, first_step, "after the locked check")
        stage_scripts = [generate(paths, first_step.result, checkpoint)]
    else:
        stage_scripts = [generate(paths, step.result) for step in project_steps]
    single_session = first_step.session is not None
    if command.target != "hw":
        mode = "explicit"
    else:
        mode = "single" if single_session else "per_stage"
    if supplied:
        # Last check, immediately before writing the script and starting the run.
        _approved_checkpoint(command, project, first_step, "before the stage started")
    write_scripts(stage_scripts)
    sessions = _sessions(project_steps, stage_scripts)
    run_id = begin_run(paths, ws)
    upstream = dict(first_step.upstream)
    for session_scripts in sessions:
        result = run_vivado_session(
            paths,
            ws,
            run_id,
            session_scripts,
            chain=single_session,
            vivado=first_step.tool,
            mode=mode,
            upstream=upstream,
            provenance=first_step.provenance,
            out=out,
            environ=environ,
        )
        if not result.ok:
            return False
        last_stage = session_scripts[-1].stage
        upstream = {last_stage: result.run_id(last_stage)}
    return True
