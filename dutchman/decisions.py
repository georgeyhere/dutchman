"""Turn a Request into ordered decisions, read-only.

decide() inspects workspaces, existing outputs and tool locations without
writing anything, taking a lock or starting a process. A dry run prints the
decisions; execution (dutchman.cli) consumes the same list, refuses to start
if any is blocked, and rechecks each project's decisions under its lock
before writing.

Phase 2 has no reuse engine: every requested stage runs. Reasons say why.
An explicit stage without DCP= reads its local predecessor only when the
predecessor's recorded result is current (dutchman.evidence); otherwise it is
blocked before anything is written.
"""

import os
from dataclasses import dataclass
from typing import Optional, Tuple

from . import adapters
from .checkpoint import check_input
from .errors import DutchmanError
from .evidence import MISSING, record_problem, stage_status
from .generate import generate, generate_all, stages_for
from .layout import Layout
from .local import load_local
from .request import DCP_STAGES, STAGE_OF
from .workspace import ABSENT, EMPTY, clean_workspace, inspect_workspace

RUN = "run"            # start the stage's tool
WRITE = "write"        # write stage scripts
REMOVE = "remove"      # remove owned output
NOTHING = "nothing"    # nothing to do


@dataclass(frozen=True)
class Decision:
    project: str
    scope: str                         # canonical workspace, build/<project>
    result: str                        # stage name, "scripts" or "output"
    action: str                        # RUN, WRITE, REMOVE or NOTHING
    reason: str
    inputs: Tuple[str, ...] = ()       # predecessor results this action reads
    outputs: Tuple[str, ...] = ()      # files it produces, writes or removes
    blocked: Tuple[str, ...] = ()      # why it cannot proceed; empty if it can
    session: Optional[str] = None      # shared script when stages run in one session
    tool: Optional[str] = None         # resolved executable (not probed)
    unchecked: Tuple[str, ...] = ()    # live facts only the tool can confirm
    provenance: Optional[object] = None  # checkpoint.Provenance of a DCP= input
    upstream: Tuple[Tuple[str, str], ...] = ()  # (predecessor stage, its current run id)

    @property
    def ok(self):
        return not self.blocked


def decide(request, environ=None):
    """Ordered decisions for every selected project, in name order."""
    decisions = []
    for project in request.projects:
        decisions.extend(decide_project(request, project, environ))
    return decisions


def decide_project(request, project, environ=None):
    layout = Layout(request.build_root, project)
    try:
        ws = inspect_workspace(request.build_root, project)
        refused = ()
    except DutchmanError as exc:
        ws, refused = None, (str(exc),)
    scope = layout.root
    cmd = request.command

    if cmd == "clean":
        if refused:
            return [Decision(project.name, scope, "output", REMOVE, "clean refused", blocked=refused)]
        if ws.state in (ABSENT, EMPTY):
            return [Decision(project.name, scope, "output", NOTHING,
                             f"workspace is {ws.state}; nothing to clean")]
        doomed = tuple(clean_workspace(request.build_root, project, dry_run=True))
        if not doomed:
            return [Decision(project.name, scope, "output", NOTHING, "workspace holds no output")]
        return [Decision(project.name, scope, "output", REMOVE,
                         "remove Dutchman-owned output; keep the marker and lock",
                         outputs=doomed)]

    new_ws = ws is not None and ws.state in (ABSENT, EMPTY)
    if cmd == "tcl":
        scripts = generate_all(layout)
        # A refused workspace is not read through.
        changed = () if refused else tuple(sc.path for sc in scripts if _differs(sc))
        reason = (f"{len(changed)} of {len(scripts)} scripts would change"
                  + ("; creates and marks the workspace" if new_ws else ""))
        return [Decision(project.name, scope, "scripts", WRITE if changed else NOTHING,
                         reason, outputs=changed, blocked=refused)]

    # Hardware stages.
    tool = None
    tool_blocked = ()
    try:
        tool = adapters.resolve_executable("vivado", project.vivado_version,
                                           load_local(request.root), environ)
    except DutchmanError as exc:
        tool_blocked = (str(exc),)
    stages = stages_for(project) if cmd == "hw" else [STAGE_OF[cmd]]
    session = None
    if cmd == "hw" and project.hw_session == "single":
        # The run id is chosen when the run starts; a preview names the pattern.
        session = os.path.join(layout.path("scripts"), "<run-id>", "hw.tcl")
    checkpoint = checkpoint_blocked = None
    if request.checkpoint is not None and cmd in DCP_STAGES:
        # Validated again here, so execution rechecks the file (and its hash)
        # under the lock rather than trusting the resolve-time result.
        try:
            checkpoint = check_input(request.checkpoint.path, project, request.build_root,
                                     STAGE_OF[cmd], adapters.adapter_for(project.vivado_version))
        except DutchmanError as exc:
            checkpoint_blocked = str(exc)
    scripts = [generate(layout, st, checkpoint) for st in stages]
    producer = {o: sc.stage for sc in (generate(layout, st) for st in stages_for(project))
                for o in sc.outputs}
    produced = set()
    decisions = []
    for i, sc in enumerate(scripts):
        blocked = list(refused) + list(tool_blocked)
        unchecked = ()
        prov = None
        upstream = ()
        inputs = sc.inputs
        if not refused:
            # The stage's own records must accept a new run; a corrupt or
            # unknown-schema history is refused before anything is written.
            problem = record_problem(layout, sc.stage)
            if problem:
                blocked.append(f"{project.name}: {problem}")
        if request.dcp and cmd in DCP_STAGES:
            inputs = (request.dcp,)
            if checkpoint_blocked:
                blocked.append(checkpoint_blocked)
            else:
                unchecked = checkpoint.unchecked
                prov = checkpoint.provenance
        else:
            missing = False
            pred = layout.predecessor(sc.stage)
            for need in inputs:
                if need in produced or os.path.isfile(need):
                    continue
                missing = True
                prev = producer.get(need)
                note = ""
                if prev is not None and prev == pred and not refused:
                    # Still explain what the predecessor's own record says.
                    status = stage_status(layout, prev)
                    if status.status != MISSING:
                        note = f" Its record says {status.reason}."
                fix = (f" Run {request.repair('bit' if prev == 'bitstream' else prev, project.name)} first."
                       if prev else "")
                blocked.append(f"{project.name}: {sc.stage} needs {need}, which does not exist."
                               f"{note}{fix}")
            # A refused workspace is not read through.
            if cmd != "hw" and pred is not None and not refused and not missing:
                status = stage_status(layout, pred)
                if status.current:
                    upstream = ((pred, status.run_id),)
                else:
                    blocked.append(f"{project.name}: {sc.stage} needs a current {pred} result, "
                                   f"but {status.reason}. Run {request.repair(pred, project.name)} "
                                   "first.")
        if cmd == "hw":
            reason = ("hw runs every enabled stage; result reuse arrives in Phase 3"
                      + (" (one session)" if session else " (one process per stage)"))
        elif prov is not None:
            reason = ("explicit stage from a supplied checkpoint, in a fresh process; it does "
                      "not certify local upstream stages")
        else:
            reason = "explicit stage: runs even when its result is current, in a fresh process"
        if i == 0 and new_ws:
            reason += "; creates and marks the workspace"
        decisions.append(Decision(project.name, scope, sc.stage, RUN, reason,
                                  inputs=tuple(inputs), outputs=sc.outputs,
                                  blocked=tuple(blocked), session=session, tool=tool,
                                  unchecked=unchecked, provenance=prov, upstream=upstream))
        produced.update(sc.outputs)
    return decisions


def _differs(script):
    try:
        with open(script.path, encoding="utf-8") as f:
            return f.read() != script.text
    except OSError:
        return True


def render(request, decisions, out):
    """Print decisions the way a dry run shows them."""
    mode = "dry run: nothing is written, locked or launched" if request.dry_run else "decisions"
    print(f"dutchman: {request.typed} ({mode})", file=out)
    print(f"  build root: {request.build_root}", file=out)
    if request.dcp:
        print(f"  DCP:        {request.dcp} (external, read-only)", file=out)
    current = None
    for d in decisions:
        if d.project != current:
            current, shown = d.project, set()
            print(f"{d.project:<12} {d.scope}", file=out)
        verb = "BLOCKED" if d.blocked else d.action.upper()
        print(f"  {verb:<8} {d.result:<10} {d.reason}", file=out)
        if d.session and d.result == decisions_first_stage(decisions, d):
            print(f"           session: {d.session}", file=out)
        if d.tool and d.action == RUN and not d.blocked:
            print(f"           tool:    {d.tool} (version not probed)", file=out)
        for i in d.inputs:
            print(f"           input:   {i}", file=out)
        for stage, run_id in d.upstream:
            print(f"           uses:    {stage} run {run_id} (current)", file=out)
        for o in d.outputs:
            label = "remove: " if d.action == REMOVE else "output: "
            print(f"           {label} {o}", file=out)
        if d.provenance is not None:
            pv = d.provenance
            print(f"           origin:  {pv.origin} file", file=out)
            if pv.candidate_origin:
                print(f"           candidate: Dutchman {pv.candidate_project}/{pv.candidate_stage}"
                      f" in {pv.candidate_build_root} ({pv.candidate_status}; "
                      "needs producer evidence)", file=out)
            print(f"           sha256:  {pv.sha256} ({pv.size} bytes)", file=out)
        for u in d.unchecked:
            print(f"           unchecked: {u}", file=out)
        for b in d.blocked:
            if b in shown:
                print("           blocked: (as above)", file=out)
                continue
            shown.add(b)
            for line in b.splitlines():
                print(f"           blocked: {line}", file=out)
    out.flush()


def decisions_first_stage(decisions, d):
    for x in decisions:
        if x.project == d.project:
            return x.result
    return None
