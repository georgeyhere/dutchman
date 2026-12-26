"""Turn a Request into ordered ops, read-only.

resolve_ops() inspects workspaces, existing outputs and tool locations without
writing anything, taking a lock or starting a process. A dry run prints the
ops; execution (dutchman_core.execution.cli) consumes the same list, refuses to start
if any is blocked, and rechecks each project's ops under its lock
before writing.

Phase 2 has no reuse engine: every requested stage runs. Reasons say why.
An explicit stage without DCP= reads its local predecessor only when the
predecessor's recorded result is current (dutchman_core.artifacts.evidence); otherwise it is
blocked before anything is written.
"""

import os
from dataclasses import dataclass
from typing import Mapping, Optional, TextIO, Tuple

from .. import adapters
from ..artifacts.checkpoint import check_input
from ..configuration.config import Project
from ..errors import DutchmanError
from ..artifacts.evidence import MISSING, record_problem, stage_status
from ..vivado.generate import generate, generate_all, required_products, stages_for
from ..artifacts.layout import Layout
from .request import DCP_STAGES, STAGE_OF, Request
from ..artifacts.workspace import ABSENT, EMPTY, clean_workspace, inspect_workspace

RUN = "run"  # start the stage's tool
WRITE = "write"  # write stage scripts
REMOVE = "remove"  # remove owned output
NOTHING = "nothing"  # nothing to do


@dataclass(frozen=True)
class Op:
    project: str
    scope: str  # canonical workspace, build/<project>
    result: str  # stage name, "scripts" or "output"
    action: str  # RUN, WRITE, REMOVE or NOTHING
    reason: str
    inputs: Tuple[str, ...] = ()  # predecessor results this action reads
    outputs: Tuple[str, ...] = ()  # files it produces, writes or removes
    blocked: Tuple[str, ...] = ()  # why it cannot proceed; empty if it can
    session: Optional[str] = None  # shared script when stages run in one session
    tool: Optional[str] = None  # resolved executable (not probed)
    unchecked: Tuple[str, ...] = ()  # live facts only the tool can confirm
    provenance: Optional[object] = None  # checkpoint.Provenance of a DCP= input
    upstream: Tuple[Tuple[str, str], ...] = ()  # (predecessor stage, its current run id)

    @property
    def ok(self):
        return not self.blocked


def resolve_ops(request: Request, environ: Mapping[str, str] | None = None) -> list[Op]:
    """Ordered ops for every selected project, in name order."""
    ops = []
    for project in request.projects:
        ops.extend(resolve_project_ops(request, project, environ))
    return ops


def resolve_project_ops(
    request: Request, project: Project, environ: Mapping[str, str] | None = None
) -> list[Op]:
    """Ordered ops for one project: clean, script or hardware work. Read-only.

    A refused workspace blocks every op and is never read through.
    """
    layout = Layout(request.build_root, project)
    try:
        workspace = inspect_workspace(request.build_root, project)
        refused = ()
    except DutchmanError as exc:
        workspace, refused = None, (str(exc),)
    if request.command == "clean":
        return _clean_ops(request, project, layout, workspace, refused)
    new_workspace = workspace is not None and workspace.state in (ABSENT, EMPTY)
    if request.command == "tcl":
        return _script_ops(project, layout, refused, new_workspace)
    return _hardware_ops(request, project, layout, refused, new_workspace, environ)


def _clean_ops(request, project, layout, workspace, refused):
    scope = layout.root
    if refused:
        return [Op(project.name, scope, "output", REMOVE, "clean refused", blocked=refused)]
    if workspace.state in (ABSENT, EMPTY):
        return [
            Op(
                project.name,
                scope,
                "output",
                NOTHING,
                f"workspace is {workspace.state}; nothing to clean",
            )
        ]
    doomed = tuple(clean_workspace(request.build_root, project, dry_run=True))
    if not doomed:
        return [Op(project.name, scope, "output", NOTHING, "workspace holds no output")]
    return [
        Op(
            project.name,
            scope,
            "output",
            REMOVE,
            "remove Dutchman-owned output; keep the marker and lock",
            outputs=doomed,
        )
    ]


def _script_ops(project, layout, refused, new_workspace):
    stage_scripts = generate_all(layout)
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
        Op(
            project.name,
            layout.root,
            "scripts",
            WRITE if changed else NOTHING,
            reason,
            outputs=changed,
            blocked=refused,
        )
    ]


def _hardware_ops(request, project, layout, refused, new_workspace, environ):
    """One RUN op per stage: every enabled stage for hw, else the one named stage.

    Blockers for each op, in order: workspace refusal, tool, the stage's own
    records, then either the supplied checkpoint or the local predecessor.
    """
    command = request.command
    tool, tool_blocked = _resolve_tool(project, environ)
    stages = stages_for(project) if command == "hw" else [STAGE_OF[command]]
    session = None
    if command == "hw" and project.hw_session == "single":
        # The run id is chosen when the run starts; a preview names the pattern.
        session = os.path.join(layout.path("scripts"), "<run-id>", "hw.tcl")
    supplied = request.checkpoint is not None and command in DCP_STAGES
    checkpoint, checkpoint_problem = None, None
    if supplied:
        checkpoint, checkpoint_problem = _check_supplied_checkpoint(request, project)
    # Each requested stage is generated once; the producer map needs only the
    # declared products, not the Tcl text.
    stage_scripts = [generate(layout, stage, checkpoint) for stage in stages]
    producers = {
        path: stage for stage in stages_for(project) for _, path in required_products(layout, stage)
    }
    produced = set()
    ops = []
    for index, stage_script in enumerate(stage_scripts):
        stage = stage_script.stage
        blocked = list(refused) + list(tool_blocked)
        if not refused:
            # The stage's own records must accept a new run; a corrupt or
            # unknown-schema history is refused before anything is written.
            problem = record_problem(layout, stage)
            if problem:
                blocked.append(f"{project.name}: {problem}")
        unchecked = ()
        provenance = None
        upstream = ()
        if supplied:
            inputs = (request.dcp,)
            if checkpoint_problem:
                blocked.append(checkpoint_problem)
            else:
                unchecked = checkpoint.unchecked
                provenance = checkpoint.provenance
        else:
            inputs = stage_script.inputs
            missing = _missing_inputs(
                request, project, layout, stage_script, produced, producers, refused
            )
            blocked.extend(missing)
            # hw runs the predecessor itself; a refused workspace is not read through.
            if command != "hw" and not refused and not missing:
                upstream, problem = _current_predecessor(request, project, layout, stage)
                if problem:
                    blocked.append(problem)
        ops.append(
            Op(
                project.name,
                layout.root,
                stage,
                RUN,
                _hardware_reason(command, session, provenance, index == 0 and new_workspace),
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
    return ops


def _resolve_tool(project, environ):
    """(executable, ()) or (None, (why it cannot be found,)). Not probed."""
    try:
        return adapters.resolve_executable("vivado", project.vivado_version, environ), ()
    except DutchmanError as exc:
        return None, (str(exc),)


def _check_supplied_checkpoint(request, project):
    """(CheckpointInput, None) or (None, why DCP= is refused).

    decode_request() already validated DCP=; it is validated again here so
    the recheck under the lock reads the file (and its hash) afresh rather
    than trusting the decode-time result.
    """
    stage = STAGE_OF[request.command]
    try:
        checkpoint = check_input(
            request.checkpoint.path,
            project,
            request.build_root,
            stage,
            adapters.adapter_for(project.vivado_version),
        )
    except DutchmanError as exc:
        return None, str(exc)
    return checkpoint, None


def _missing_inputs(request, project, layout, stage_script, produced, producers, refused):
    """Why each local input the stage reads is unavailable; empty if all are.

    An input an earlier op in this pass produces counts as available.
    """
    problems = []
    predecessor = layout.predecessor(stage_script.stage)
    for need in stage_script.inputs:
        if need in produced or os.path.isfile(need):
            continue
        producer = producers.get(need)
        note = ""
        if producer is not None and producer == predecessor and not refused:
            # Still explain what the predecessor's own record says.
            status = stage_status(layout, producer)
            if status.status != MISSING:
                note = f" Its record says {status.reason}."
        fix = ""
        if producer:
            target = "bit" if producer == "bitstream" else producer
            fix = f" Run {request.repair(target, project.name)} first."
        problems.append(
            f"{project.name}: {stage_script.stage} needs {need}, which does not exist.{note}{fix}"
        )
    return problems


def _current_predecessor(request, project, layout, stage):
    """(((predecessor, run id),), None) when the predecessor's result is current,
    else ((), why not). A stage without a predecessor needs nothing."""
    predecessor = layout.predecessor(stage)
    if predecessor is None:
        return (), None
    status = stage_status(layout, predecessor)
    if status.current:
        return ((predecessor, status.run_id),), None
    return (), (
        f"{project.name}: {stage} needs a current {predecessor} result, "
        f"but {status.reason}. Run {request.repair(predecessor, project.name)} "
        "first."
    )


def _hardware_reason(command, session, provenance, creates_workspace):
    if command == "hw":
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


def display_ops(request: Request, ops: list[Op], out: TextIO) -> None:
    """Print ops the way a dry run shows them."""
    mode = "dry run: nothing is written, locked or launched" if request.dry_run else "ops"
    print(f"dutchman: {request.typed} ({mode})", file=out)
    print(f"  build root: {request.build_root}", file=out)
    if request.dcp:
        print(f"  DCP:        {request.dcp} (external, read-only)", file=out)
    current = None
    for op in ops:
        first_for_project = op.project != current
        if first_for_project:
            current, shown = op.project, set()
            print(f"{op.project:<12} {op.scope}", file=out)
        verb = "BLOCKED" if op.blocked else op.action.upper()
        print(f"  {verb:<8} {op.result:<10} {op.reason}", file=out)
        if first_for_project and op.session:
            print(f"           session: {op.session}", file=out)
        if op.tool and op.action == RUN and not op.blocked:
            print(f"           tool:    {op.tool} (version not probed)", file=out)
        for i in op.inputs:
            print(f"           input:   {i}", file=out)
        for stage, run_id in op.upstream:
            print(f"           uses:    {stage} run {run_id} (current)", file=out)
        for o in op.outputs:
            label = "remove: " if op.action == REMOVE else "output: "
            print(f"           {label} {o}", file=out)
        if op.provenance is not None:
            pv = op.provenance
            print(f"           origin:  {pv.origin} file", file=out)
            if pv.candidate_origin:
                print(
                    f"           candidate: Dutchman {pv.candidate_project}/{pv.candidate_stage}"
                    f" in {pv.candidate_build_root} ({pv.candidate_status}; "
                    "needs producer evidence)",
                    file=out,
                )
            print(f"           sha256:  {pv.sha256} ({pv.size} bytes)", file=out)
        for u in op.unchecked:
            print(f"           unchecked: {u}", file=out)
        for b in op.blocked:
            if b in shown:
                print("           blocked: (as above)", file=out)
                continue
            shown.add(b)
            for line in b.splitlines():
                print(f"           blocked: {line}", file=out)
    out.flush()
