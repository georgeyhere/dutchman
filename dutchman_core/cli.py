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

A dry run prints the planned steps without taking a lock or starting a tool.
Execution rejects blocked steps and rechecks each project under its lock.
Exit codes are 0 for success, 1 for tool failure and 2 for a refused command.
"""

import argparse
import os
import sys

from . import checkout_root
from .arguments import HARDWARE_OPERATIONS, parse_command
from .build import execute_build, plan_build, show_plan
from .shared.build_directory import inspect_workspace
from .shared.errors import DutchmanError
from .shared.projects import discover_projects
from .vivado.installation import resolve_executable, warn_unqualified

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
    ap.add_argument("--dry-run", action="store_true", help="show steps; change nothing")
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
    command = parse_command(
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
    if command.target == "list":
        return _list(command, args.default_project, out)
    # Warn once even for PROJECT=all and builds rechecked under the writer lock.
    warned = set()
    for project in command.projects:
        for tool, version in _selected_tools(command.operation, project):
            if (tool, version) not in warned:
                warn_unqualified(tool, version)
                warned.add((tool, version))
    if command.target == "check":
        return _check(command, out, environ)

    steps = plan_build(command, environ)
    blocked = [step for step in steps if step.blocked]
    if command.dry_run:
        show_plan(command, steps, out)
        if blocked:
            print(
                f"dutchman: error: {len(blocked)} blocked step(s); the command would be refused.",
                file=sys.stderr,
            )
            return 2
        return 0
    if blocked:
        reasons = []
        for step in blocked:
            reasons.extend(r for r in step.blocked if r not in reasons)
        raise DutchmanError("Nothing was changed.\n" + "\n".join(reasons))
    return execute_build(command, steps, out, environ)


def _list(command, default, out):
    discovery = discover_projects(
        command.root, list(command.search), exclude=[DUTCHMAN_DIR, command.build_root]
    )
    single = len(discovery.manifests) == 1 and not default
    for m in discovery.manifests:
        mark = "  (default)" if m.name == default or single else ""
        print(f"{m.name:<20} {os.path.relpath(m.config_path, command.root)}{mark}", file=out)
    if discovery.diagnostics:
        print("problems:", file=out)
        for step in discovery.diagnostics:
            for line in str(step).splitlines():
                print(f"  {line}", file=out)
    if not discovery.manifests and not discovery.diagnostics:
        print("No dutchman.toml found under the project search path.", file=out)
    return 0


def _selected_tools(operation, project):
    """Select only the tools used by this command or check goal."""
    if operation in HARDWARE_OPERATIONS or operation == "all":
        yield "vivado", project.vivado_version
    if operation == "sw" or (operation == "all" and project.apps):
        yield "vitis", project.vitis_version


def _check(command, out, environ):
    """Validate the goal's inputs, tools and workspace. Starts no process."""
    goal = command.goal
    failed = False
    for p in command.projects:
        notes, problems = [], []
        for tool, version in _selected_tools(goal, p):
            try:
                notes.append(f"{tool} {version}: {resolve_executable(tool, version, environ)}")
            except DutchmanError as exc:
                problems.append(str(exc))
        try:
            ws = inspect_workspace(command.build_root, p)
            notes.append(f"workspace {ws.root} ({ws.state})")
        except DutchmanError as exc:
            problems.append(str(exc))
        if command.checkpoint:
            c = command.checkpoint
            pv = c.provenance
            notes.append(f"DCP {c.path}: {pv.origin} origin, sha256 {pv.sha256}")
            notes.append(
                f"  needs part {c.part} and at least a {c.min_state} checkpoint; "
                f"offline metadata: part {c.offline_part or 'unknown'}, "
                f"state {c.offline_state or 'unknown'}"
            )
            notes.extend(f"  unchecked: {u}" for u in c.unchecked)
        if command.xsa:
            notes.append(f"XSA {command.xsa}: exists, read-only")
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
