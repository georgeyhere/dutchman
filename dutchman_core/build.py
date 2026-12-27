"""Plan the selected projects without writing, then execute under each directory lock."""

from typing import Mapping, TextIO

from .arguments import BuildCommand
from .shared.build_directory import (
    ABSENT,
    EMPTY,
    canonical_root,
    clean_workspace,
    inspect_workspace,
    remove_owned,
    workspace_writer,
)
from .shared.build_steps import NOTHING, REMOVE, RUN, BuildStep
from .shared.config import Project
from .shared.errors import DutchmanError
from .vivado import build as vivado


def plan_build(command: BuildCommand, environ: Mapping[str, str] | None = None) -> list[BuildStep]:
    """Ordered steps for every selected project, in name order."""
    steps = []
    for project in command.projects:
        steps.extend(plan_project(command, project, environ))
    return steps


def plan_project(
    command: BuildCommand, project: Project, environ: Mapping[str, str] | None = None
) -> list[BuildStep]:
    """Ordered steps for one project: clean, script or hardware work. Read-only.

    A refused workspace blocks every step and is never read through.
    """
    try:
        workspace = inspect_workspace(command.build_root, project)
        refused = ()
    except DutchmanError as exc:
        workspace, refused = None, (str(exc),)
    if command.target == "clean":
        return _plan_clean(command, project, workspace, refused)
    new_workspace = workspace is not None and workspace.state in (ABSENT, EMPTY)
    return vivado.plan(command, project, refused, new_workspace, environ)


def _plan_clean(command, project, workspace, refused):
    scope = canonical_root(command.build_root, project.name)
    if refused:
        return [BuildStep(project.name, scope, "output", REMOVE, "clean refused", blocked=refused)]
    if workspace.state in (ABSENT, EMPTY):
        return [
            BuildStep(
                project.name,
                scope,
                "output",
                NOTHING,
                f"workspace is {workspace.state}; nothing to clean",
            )
        ]
    doomed = tuple(clean_workspace(command.build_root, project, dry_run=True))
    if not doomed:
        return [BuildStep(project.name, scope, "output", NOTHING, "workspace holds no output")]
    return [
        BuildStep(
            project.name,
            scope,
            "output",
            REMOVE,
            "remove Dutchman-owned output; keep the marker and lock",
            outputs=doomed,
        )
    ]


def show_plan(command: BuildCommand, steps: list[BuildStep], out: TextIO) -> None:
    """Print steps the way a dry run shows them."""
    mode = "dry run: nothing is written, locked or launched" if command.dry_run else "steps"
    print(f"dutchman: {command.typed} ({mode})", file=out)
    print(f"  build root: {command.build_root}", file=out)
    if command.dcp:
        print(f"  DCP:        {command.dcp} (external, read-only)", file=out)
    current = None
    for step in steps:
        first_for_project = step.project != current
        if first_for_project:
            current, shown = step.project, set()
            print(f"{step.project:<12} {step.scope}", file=out)
        verb = "BLOCKED" if step.blocked else step.action.upper()
        print(f"  {verb:<8} {step.result:<10} {step.reason}", file=out)
        if first_for_project and step.session:
            print(f"           session: {step.session}", file=out)
        if step.tool and step.action == RUN and not step.blocked:
            print(f"           tool:    {step.tool} (version not probed)", file=out)
        for i in step.inputs:
            print(f"           input:   {i}", file=out)
        for stage, run_id in step.upstream:
            print(f"           uses:    {stage} run {run_id} (current)", file=out)
        for o in step.outputs:
            label = "remove: " if step.action == REMOVE else "output: "
            print(f"           {label} {o}", file=out)
        if step.provenance is not None:
            pv = step.provenance
            print(f"           origin:  {pv.origin} file", file=out)
            if pv.candidate_origin:
                print(
                    f"           candidate: Dutchman {pv.candidate_project}/{pv.candidate_stage}"
                    f" in {pv.candidate_build_root} ({pv.candidate_status}; "
                    "needs producer evidence)",
                    file=out,
                )
            print(f"           sha256:  {pv.sha256} ({pv.size} bytes)", file=out)
        for u in step.unchecked:
            print(f"           unchecked: {u}", file=out)
        for b in step.blocked:
            if b in shown:
                print("           blocked: (as above)", file=out)
                continue
            shown.add(b)
            for line in b.splitlines():
                print(f"           blocked: {line}", file=out)
    out.flush()


def execute_build(
    command: BuildCommand, steps: list[BuildStep], out: TextIO, environ: Mapping[str, str] | None
) -> int:
    """Carry out unblocked steps, project by project, stopping on failure."""
    for project in command.projects:
        project_steps = [step for step in steps if step.project == project.name]
        if command.target == "clean":
            _clean(command, project, project_steps, out, environ)
        elif command.target == "tcl":
            if any(step.outputs for step in project_steps):
                with workspace_writer(command.build_root, project, undo_on_refusal=True):
                    _recheck(command, project, project_steps, environ, "written")
                    vivado.write_tcl(command, project, project_steps, out)
            else:
                vivado.write_tcl(command, project, project_steps, out)
        else:
            vivado.check_before_lock(command, project, project_steps[0])
            with workspace_writer(command.build_root, project, undo_on_refusal=True) as workspace:
                _recheck(command, project, project_steps, environ, "run")
                if not vivado.run_stages(command, project, project_steps, workspace, out, environ):
                    return 1
    return 0


def _recheck(command, project, project_steps, environ, what):
    """Under the writer lock, the steps must still be exactly the same."""
    rechecked = plan_project(command, project, environ)
    refusals = [reason for step in rechecked for reason in step.blocked]
    if refusals:
        raise DutchmanError(f"Refused under the lock; nothing was {what}.\n" + "\n".join(refusals))
    if not _same_work(project_steps, rechecked):
        raise DutchmanError(
            f"{project.name}: the workspace changed between planning and the "
            f"lock; nothing was {what}. Run the command again (append DRYRUN=1 "
            "to preview it)."
        )


def _clean(command, project, project_steps, out, environ):
    if all(step.action == NOTHING for step in project_steps):
        print(f"{project.name}: nothing to clean ({project_steps[0].reason})", file=out)
        return
    with workspace_writer(command.build_root, project, create=False) as ws:
        if ws is None:
            raise DutchmanError(
                f"{project.name}: the workspace is no longer owned; nothing was removed."
            )
        _recheck(command, project, project_steps, environ, "removed")
        # Remove exactly the resolved paths, nothing recomputed.
        for step in project_steps:
            for path in step.outputs:
                remove_owned(ws, path)
                print(f"{project.name}: removed {path}", file=out)


def _work_identity(step):
    """What a step would do, for comparing a decision with its recheck.

    Reason text, blockers and unchecked notes describe the work rather than
    change it; blockers are refused separately before this comparison. The
    canonical workspace scope is not compared directly: execute_build re-resolves
    the same project under the lock, and every runnable or mutating step
    carries absolute workspace output paths, so a changed scope changes the
    compared outputs.
    """
    return (
        step.result,
        step.action,
        step.inputs,
        step.outputs,
        step.session,
        step.tool,
        step.provenance,  # a supplied checkpoint's content, size and file identity
        step.upstream,
    )


def _same_work(decided, rechecked):
    """True when the recheck would do exactly the decided work, in the same order."""
    return [_work_identity(step) for step in decided] == [
        _work_identity(step) for step in rechecked
    ]
