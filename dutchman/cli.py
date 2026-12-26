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

Every command first resolves one Request (dutchman.request), then writers
derive ordered decisions (dutchman.decisions). --dry-run prints them and
stops; execution consumes the same decisions, refuses to start if any is
blocked, and rechecks each project's decisions under its workspace lock.
Exit status: 0 success, 1 a tool failed, 2 refused (invalid request, blocked
decision, failed check, held lock or unsafe workspace).
"""

import argparse
import os
import sys

from . import adapters
from .decisions import NOTHING, decide, decide_project, render
from .checkpoint import check_input
from .discovery import discover_projects
from .errors import DutchmanError
from .generate import generate, generate_all, write_scripts
from .layout import Layout
from .local import load_local
from .request import HARDWARE_OPERATIONS, resolve
from .runner import begin_run, run_session
from .workspace import inspect_workspace, remove_owned, workspace_writer

DUTCHMAN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _parser():
    ap = argparse.ArgumentParser(prog="dutchman", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command")
    ap.add_argument("--root", default=".", help="consumer repository root")
    ap.add_argument("--search", action="append", default=[], help="project search path (repeatable)")
    ap.add_argument("--project", default="", help="project name, or 'all'")
    ap.add_argument("--default-project", default="")
    ap.add_argument("--build-dir", default="", help="default: <root>/build")
    ap.add_argument("--caller-dir", default="", help="folder relative paths resolve from")
    ap.add_argument("--selector", action="append", default=[], metavar="NAME=VALUE")
    ap.add_argument("--attempt", default=None, help=argparse.SUPPRESS)  # obsolete; refused
    ap.add_argument("--dry-run", action="store_true", help="show decisions; change nothing")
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
    request = resolve(args.command, root=args.root, caller_dir=args.caller_dir or None,
                      search=_split(args.search), project=args.project,
                      default_project=args.default_project, build_dir=args.build_dir,
                      attempt=attempt, selectors=args.selector, dry_run=args.dry_run,
                      dutchman_dir=DUTCHMAN_DIR)
    if request.command == "list":
        return _list(request, args.default_project, out)
    if request.command == "check":
        return _check(request, out, environ)

    decisions = decide(request, environ)
    blocked = [d for d in decisions if d.blocked]
    if request.dry_run:
        render(request, decisions, out)
        if blocked:
            print(f"dutchman: error: {len(blocked)} blocked decision(s); "
                  "the command would be refused.", file=sys.stderr)
            return 2
        return 0
    if blocked:
        reasons = []
        for d in blocked:
            reasons.extend(r for r in d.blocked if r not in reasons)
        raise DutchmanError("Nothing was changed.\n" + "\n".join(reasons))
    return _execute(request, decisions, out, environ)


def _list(request, default, out):
    discovery = discover_projects(request.root, list(request.search),
                                  exclude=[DUTCHMAN_DIR, request.build_root])
    single = len(discovery.manifests) == 1 and not default
    for m in discovery.manifests:
        mark = "  (default)" if m.name == default or single else ""
        print(f"{m.name:<20} {os.path.relpath(m.config_path, request.root)}{mark}", file=out)
    if discovery.diagnostics:
        print("problems:", file=out)
        for d in discovery.diagnostics:
            for line in str(d).splitlines():
                print(f"  {line}", file=out)
    if not discovery.manifests and not discovery.diagnostics:
        print("No dutchman.toml found under the project search path.", file=out)
    return 0


def _check(request, out, environ):
    """Validate the goal's inputs, tools and workspace. Starts no process."""
    goal = request.goal
    local = load_local(request.root)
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
                notes.append(f"{tool} {version}: "
                             f"{adapters.resolve_executable(tool, version, local, environ)}")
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
            notes.append(f"  needs part {c.part} and at least a {c.min_state} checkpoint; "
                         f"offline metadata: part {c.offline_part or 'unknown'}, "
                         f"state {c.offline_state or 'unknown'}")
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


def _execute(request, decisions, out, environ):
    """Carry out unblocked decisions, project by project, stopping on failure."""
    for project in request.projects:
        mine = [d for d in decisions if d.project == project.name]
        if request.command == "clean":
            _clean(request, project, mine, out, environ)
        elif request.command == "tcl":
            _write(request, project, mine, out, environ)
        elif not _build(request, project, mine, out, environ):
            return 1
    return 0


def _recheck(request, project, mine, environ, what):
    """Under the writer lock, the decisions must still be exactly the same."""
    now = decide_project(request, project, environ)
    refusals = [r for d in now for r in d.blocked]
    if refusals:
        raise DutchmanError(f"Refused under the lock; nothing was {what}.\n" + "\n".join(refusals))
    if not _same(mine, now):
        raise DutchmanError(f"{project.name}: the workspace changed between the decision and the "
                            f"lock; nothing was {what}. Run the command again (append DRYRUN=1 "
                            "to preview it).")


def _clean(request, project, mine, out, environ):
    if all(d.action == NOTHING for d in mine):
        print(f"{project.name}: nothing to clean ({mine[0].reason})", file=out)
        return
    with workspace_writer(request.build_root, project, create=False) as ws:
        if ws is None:
            raise DutchmanError(f"{project.name}: the workspace is no longer owned; nothing "
                                "was removed.")
        _recheck(request, project, mine, environ, "removed")
        # Remove exactly the decided paths, nothing recomputed.
        for d in mine:
            for path in d.outputs:
                remove_owned(ws, path)
                print(f"{project.name}: removed {path}", file=out)


def _write(request, project, mine, out, environ):
    layout = Layout(request.build_root, project)
    scripts = generate_all(layout)
    decided = {p for d in mine for p in d.outputs}
    if not decided:
        print(f"{project.name}: {len(scripts)} scripts in {os.path.dirname(scripts[0].path)}"
              " (0 changed)", file=out)
        return
    with workspace_writer(request.build_root, project):
        _recheck(request, project, mine, environ, "written")
        written = write_scripts([sc for sc in scripts if sc.path in decided])
    print(f"{project.name}: {len(scripts)} scripts in {os.path.dirname(scripts[0].path)}"
          f" ({len(written)} changed)", file=out)


def _same(a, b):
    key = lambda d: (d.result, d.action, d.inputs, d.outputs, d.session, d.tool, d.provenance,
                     d.upstream)
    return [key(d) for d in a] == [key(d) for d in b]


def _approved_checkpoint(request, project, decision, adapter, when):
    """Re-read DCP= and require exactly the provenance the decision approved."""
    try:
        checkpoint = check_input(request.checkpoint.path, project, request.build_root,
                                 decision.result, adapter)
    except DutchmanError as exc:
        raise DutchmanError(f"{project.name}: DCP= refused {when}; nothing was run.\n{exc}") from None
    if checkpoint.provenance != decision.provenance:
        raise DutchmanError(
            f"{project.name}: DCP={request.checkpoint.path} changed {when} (content, size or "
            "file identity differs from the approved decision); nothing was run. Run the "
            "command again (append DRYRUN=1 to preview it).")
    return checkpoint


def _build(request, project, mine, out, environ):
    layout = Layout(request.build_root, project)
    adapter = adapters.adapter_for(project.vivado_version)
    explicit = mine[0].provenance is not None
    if explicit:
        # Offline validation before any folder, lock or marker is created.
        _approved_checkpoint(request, project, mine[0], adapter, "before the lock")
    with workspace_writer(request.build_root, project, undo_on_refusal=explicit) as ws:
        _recheck(request, project, mine, environ, "run")
        stage_scripts = generate_all(layout)
        write_scripts(stage_scripts)
        by_stage = {sc.stage: sc for sc in stage_scripts}
        provenance = None
        if explicit:
            checkpoint = _approved_checkpoint(request, project, mine[0], adapter,
                                              "after the locked check")
            sessions = [[generate(layout, mine[0].result, checkpoint)]]
            write_scripts(sessions[0])
            provenance = mine[0].provenance
        elif mine[0].session:
            sessions = [[by_stage[d.result] for d in mine]]
        else:
            sessions = [[by_stage[d.result]] for d in mine]
        chain = bool(mine[0].session)
        mode = ("single" if chain else "per_stage") if request.command == "hw" else "explicit"
        if explicit:
            # Last check, immediately before the run's folders and records start.
            _approved_checkpoint(request, project, mine[0], adapter, "before the stage started")
        run_id = begin_run(layout, ws)
        upstream = dict(mine[0].upstream)
        for scripts in sessions:
            result = run_session(layout, ws, run_id, scripts, chain=chain, vivado=mine[0].tool,
                                 adapter=adapter, mode=mode, upstream=upstream,
                                 provenance=provenance, out=out, environ=environ)
            if not result.ok:
                return False
            last = scripts[-1].stage
            upstream = {last: result.run_id(last)}
    return True
