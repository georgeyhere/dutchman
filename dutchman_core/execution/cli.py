"""The one Python entry point behind dutchman.mk.

    dutchman.py <command> --root <consumer> [--search <path>]... [--project NAME|all]
                [--default-project NAME] [--build-dir DIR] [--caller-dir DIR]
                [--selector NAME=VALUE]... [--dry-run]

Commands: list, check, tcl (alias generate), project, synth, opt, place,
phys_opt, route, bit, hw, clean. sw, all, status, sim and test arrive in later
phases and say so.

Selectors: DCP=<file> (one stage of one project), XSA=<file> (sw of one
project), GOAL=<goal> (check only; default all), and the simulation selectors
SIM, TEST, REGRESSION, SEED, SIMULATOR and WAVES. Relative DCP, XSA and
--build-dir resolve from --caller-dir (default: the current folder).
ATTEMPT is obsolete and refused with migration guidance.

Every command first decodes one Request (dutchman_core.execution.request), then writers
derive ordered ops (dutchman_core.execution.ops). --dry-run prints them and
stops; execution consumes the same ops, refuses to start if any is
blocked, and rechecks each project's ops under its workspace lock.
Exit status: 0 success, 1 a tool failed, 2 refused (invalid request, blocked
op, failed check, held lock or unsafe workspace).
"""

import argparse
import os
import sys
from typing import Mapping, TextIO

from .. import adapters, checkout_root
from .ops import NOTHING, Op, display_ops, resolve_ops, resolve_project_ops
from ..artifacts.checkpoint import check_input
from ..configuration.discovery import discover_projects
from ..errors import DutchmanError
from ..vivado.generate import generate, generate_all, write_scripts
from ..artifacts.layout import Layout
from .request import HARDWARE_OPERATIONS, Request, decode_request
from .runner import begin_run, run_vivado_session
from ..artifacts.workspace import inspect_workspace, remove_owned, workspace_writer

DUTCHMAN_DIR = checkout_root()


def _parser():
    ap = argparse.ArgumentParser(
        prog="dutchman", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("command")
    ap.add_argument("--root", default=".", help="consumer repository root")
    ap.add_argument(
        "--search", action="append", default=[], help="project search path (repeatable)"
    )
    ap.add_argument("--project", default="", help="project name, or 'all'")
    ap.add_argument("--default-project", default="")
    ap.add_argument("--build-dir", default="", help="default: <root>/build")
    ap.add_argument("--caller-dir", default="", help="folder relative paths resolve from")
    ap.add_argument("--selector", action="append", default=[], metavar="NAME=VALUE")
    ap.add_argument("--attempt", default=None, help=argparse.SUPPRESS)  # obsolete; refused
    ap.add_argument("--dry-run", action="store_true", help="show ops; change nothing")
    return ap


def _split(values):
    out = []
    for v in values:
        out.extend(v.split())
    return out


def main(argv=None, out=None, environ=None):
    out = out or sys.stdout
    args = _parser().parse_args(argv)
    try:
        return _run(args, out, environ)
    except DutchmanError as exc:
        print(f"dutchman: error: {exc}", file=sys.stderr)
        return 2


def _run(args, out, environ):
    env = os.environ if environ is None else environ
    attempt = args.attempt
    if attempt is None and "ATTEMPT" in env:
        attempt = env["ATTEMPT"]  # Phase 1 read ATTEMPT from the environment too
    request = decode_request(
        args.command,
        root=args.root,
        caller_dir=args.caller_dir or None,
        search=_split(args.search),
        project=args.project,
        default_project=args.default_project,
        build_dir=args.build_dir,
        attempt=attempt,
        selectors=args.selector,
        dry_run=args.dry_run,
        dutchman_dir=DUTCHMAN_DIR,
    )
    if request.command == "list":
        return _list(request, args.default_project, out)
    if request.command == "check":
        return _check(request, out, environ)

    ops = resolve_ops(request, environ)
    blocked = [op for op in ops if op.blocked]
    if request.dry_run:
        display_ops(request, ops, out)
        if blocked:
            print(
                f"dutchman: error: {len(blocked)} blocked op(s); the command would be refused.",
                file=sys.stderr,
            )
            return 2
        return 0
    if blocked:
        reasons = []
        for op in blocked:
            reasons.extend(r for r in op.blocked if r not in reasons)
        raise DutchmanError("Nothing was changed.\n" + "\n".join(reasons))
    return dispatch(request, ops, out, environ)


def _list(request, default, out):
    discovery = discover_projects(
        request.root, list(request.search), exclude=[DUTCHMAN_DIR, request.build_root]
    )
    single = len(discovery.manifests) == 1 and not default
    for m in discovery.manifests:
        mark = "  (default)" if m.name == default or single else ""
        print(f"{m.name:<20} {os.path.relpath(m.config_path, request.root)}{mark}", file=out)
    if discovery.diagnostics:
        print("problems:", file=out)
        for op in discovery.diagnostics:
            for line in str(op).splitlines():
                print(f"  {line}", file=out)
    if not discovery.manifests and not discovery.diagnostics:
        print("No dutchman.toml found under the project search path.", file=out)
    return 0


def _check(request, out, environ):
    """Validate the goal's inputs, tools and workspace. Starts no process."""
    goal = request.goal
    failed = False
    for p in request.projects:
        notes, problems = [], []
        tools = []
        if goal in HARDWARE_OPERATIONS or goal == "all":
            tools.append(("vivado", p.vivado_version))
        if goal == "sw" or (goal == "all" and p.apps):
            tools.append(("vitis", p.vitis_version))
        for tool, version in tools:
            try:
                notes.append(
                    f"{tool} {version}: {adapters.resolve_executable(tool, version, environ)}"
                )
            except DutchmanError as exc:
                problems.append(str(exc))
        try:
            ws = inspect_workspace(request.build_root, p)
            notes.append(f"workspace {ws.root} ({ws.state})")
        except DutchmanError as exc:
            problems.append(str(exc))
        if request.checkpoint:
            c = request.checkpoint
            pv = c.provenance
            notes.append(f"DCP {c.path}: {pv.origin} origin, sha256 {pv.sha256}")
            notes.append(
                f"  needs part {c.part} and at least a {c.min_state} checkpoint; "
                f"offline metadata: part {c.offline_part or 'unknown'}, "
                f"state {c.offline_state or 'unknown'}"
            )
            notes.extend(f"  unchecked: {u}" for u in c.unchecked)
        if request.xsa:
            notes.append(f"XSA {request.xsa}: exists, read-only")
        status = "FAILED" if problems else "ok"
        print(f"{p.name}: {status} (goal {goal}; configuration valid)", file=out)
        for n in notes:
            print(f"  {n}", file=out)
        for prob in problems:
            for line in prob.splitlines():
                print(f"  problem: {line}", file=out)
        failed = failed or bool(problems)
    if failed:
        print("dutchman: error: check failed.", file=sys.stderr)
        return 2
    return 0


def dispatch(
    request: Request, ops: list[Op], out: TextIO, environ: Mapping[str, str] | None
) -> int:
    """Carry out unblocked ops, project by project, stopping on failure."""
    for project in request.projects:
        project_ops = [op for op in ops if op.project == project.name]
        if request.command == "clean":
            _clean(request, project, project_ops, out, environ)
        elif request.command == "tcl":
            _write(request, project, project_ops, out, environ)
        elif not _build(request, project, project_ops, out, environ):
            return 1
    return 0


def _recheck(request, project, project_ops, environ, what):
    """Under the writer lock, the ops must still be exactly the same."""
    rechecked = resolve_project_ops(request, project, environ)
    refusals = [reason for op in rechecked for reason in op.blocked]
    if refusals:
        raise DutchmanError(f"Refused under the lock; nothing was {what}.\n" + "\n".join(refusals))
    if not _same_work(project_ops, rechecked):
        raise DutchmanError(
            f"{project.name}: the workspace changed between the op and the "
            f"lock; nothing was {what}. Run the command again (append DRYRUN=1 "
            "to preview it)."
        )


def _clean(request, project, project_ops, out, environ):
    if all(op.action == NOTHING for op in project_ops):
        print(f"{project.name}: nothing to clean ({project_ops[0].reason})", file=out)
        return
    with workspace_writer(request.build_root, project, create=False) as ws:
        if ws is None:
            raise DutchmanError(
                f"{project.name}: the workspace is no longer owned; nothing was removed."
            )
        _recheck(request, project, project_ops, environ, "removed")
        # Remove exactly the resolved paths, nothing recomputed.
        for op in project_ops:
            for path in op.outputs:
                remove_owned(ws, path)
                print(f"{project.name}: removed {path}", file=out)


def _write(request, project, project_ops, out, environ):
    layout = Layout(request.build_root, project)
    scripts = generate_all(layout)
    changed_paths = {p for op in project_ops for p in op.outputs}
    if not changed_paths:
        print(
            f"{project.name}: {len(scripts)} scripts in {os.path.dirname(scripts[0].path)}"
            " (0 changed)",
            file=out,
        )
        return
    with workspace_writer(request.build_root, project):
        _recheck(request, project, project_ops, environ, "written")
        written = write_scripts(
            [stage_script for stage_script in scripts if stage_script.path in changed_paths]
        )
    print(
        f"{project.name}: {len(scripts)} scripts in {os.path.dirname(scripts[0].path)}"
        f" ({len(written)} changed)",
        file=out,
    )


def _work_identity(op):
    """What an op would do, for comparing a decision with its recheck.

    Reason text, blockers and unchecked notes describe the work rather than
    change it; blockers are refused separately before this comparison. The
    canonical workspace scope is not compared directly: dispatch re-resolves
    the same project under the lock, and every runnable or mutating op
    carries absolute workspace output paths, so a changed scope changes the
    compared outputs.
    """
    return (
        op.result,
        op.action,
        op.inputs,
        op.outputs,
        op.session,
        op.tool,
        op.provenance,  # a supplied checkpoint's content, size and file identity
        op.upstream,
    )


def _same_work(decided, rechecked):
    """True when the recheck would do exactly the decided work, in the same order."""
    return [_work_identity(op) for op in decided] == [_work_identity(op) for op in rechecked]


def _sessions(project_ops, stage_scripts):
    """Group stage scripts into Vivado sessions, in op order.

    A single-session hw op names its shared session script: every op's stage
    then runs in one session. Otherwise each op's stage gets its own session.
    """
    by_stage = {stage_script.stage: stage_script for stage_script in stage_scripts}
    if project_ops[0].session is not None:
        return [[by_stage[op.result] for op in project_ops]]
    return [[by_stage[op.result]] for op in project_ops]


def _approved_checkpoint(request, project, op, adapter, when):
    """Re-read DCP= and require exactly the provenance the op approved."""
    try:
        checkpoint = check_input(
            request.checkpoint.path, project, request.build_root, op.result, adapter
        )
    except DutchmanError as exc:
        raise DutchmanError(
            f"{project.name}: DCP= refused {when}; nothing was run.\n{exc}"
        ) from None
    if checkpoint.provenance != op.provenance:
        raise DutchmanError(
            f"{project.name}: DCP={request.checkpoint.path} changed {when} (content, size or "
            "file identity differs from the approved op); nothing was run. Run the "
            "command again (append DRYRUN=1 to preview it)."
        )
    return checkpoint


def _build(request, project, project_ops, out, environ):
    layout = Layout(request.build_root, project)
    adapter = adapters.adapter_for(project.vivado_version)
    first_op = project_ops[0]
    supplied = first_op.provenance is not None  # DCP= feeds the one explicit stage
    if supplied:
        # Offline validation before any folder, lock or marker is created.
        _approved_checkpoint(request, project, first_op, adapter, "before the lock")
    with workspace_writer(request.build_root, project, undo_on_refusal=supplied) as ws:
        _recheck(request, project, project_ops, environ, "run")
        stage_scripts = generate_all(layout)
        write_scripts(stage_scripts)
        if supplied:
            checkpoint = _approved_checkpoint(
                request, project, first_op, adapter, "after the locked check"
            )
            checkpoint_script = generate(layout, first_op.result, checkpoint)
            write_scripts([checkpoint_script])
            sessions = [[checkpoint_script]]
        else:
            sessions = _sessions(project_ops, stage_scripts)
        single_session = first_op.session is not None
        if request.command != "hw":
            mode = "explicit"
        else:
            mode = "single" if single_session else "per_stage"
        if supplied:
            # Last check, immediately before the run's folders and records start.
            _approved_checkpoint(request, project, first_op, adapter, "before the stage started")
        run_id = begin_run(layout, ws)
        upstream = dict(first_op.upstream)
        for session_scripts in sessions:
            result = run_vivado_session(
                layout,
                ws,
                run_id,
                session_scripts,
                chain=single_session,
                vivado=first_op.tool,
                adapter=adapter,
                mode=mode,
                upstream=upstream,
                provenance=first_op.provenance,
                out=out,
                environ=environ,
            )
            if not result.ok:
                return False
            last_stage = session_scripts[-1].stage
            upstream = {last_stage: result.run_id(last_stage)}
    return True
