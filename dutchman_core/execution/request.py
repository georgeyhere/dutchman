"""Decode one command line into a Request, once, before anything else happens.

A Request fixes the command, the selected and validated projects, the build
root, explicit inputs (DCP=, XSA=), simulation selectors and dry-run mode.
Every later step reads these values from the Request and never from argv or
the environment again.

Order of checks, all before any file, lock or process is created:

  1. obsolete selectors (ATTEMPT=) with migration guidance
  2. the command and which selectors it accepts
  3. commands that arrive in later phases
  4. relative paths, resolved from the caller's working directory
  5. project discovery and selection, then validation of only the inputs the
     operation needs (dutchman_core.configuration.discovery)
  6. explicit inputs: DCP= against the selected project's outputs, then
     path safety, offline part and state, and provenance (dutchman_core.artifacts.checkpoint)
"""

import os
from dataclasses import dataclass, field
from typing import Optional, Tuple

from .. import adapters
from ..artifacts.checkpoint import check_input
from ..configuration.discovery import discover_projects, select_manifests, validate_selection
from ..errors import DutchmanError

# Hardware stages a command or GOAL can name; "bit" runs the bitstream stage.
STAGE_COMMANDS = ("project", "synth", "opt", "place", "phys_opt", "route", "bit")
STAGE_OF = {"project": "project", "synth": "synth", "opt": "opt", "place": "place",
            "phys_opt": "phys_opt", "route": "route", "bit": "bitstream"}
# Stages whose normal input an explicit checkpoint may replace.
DCP_STAGES = ("opt", "place", "phys_opt", "route", "bit")

ALIASES = {"generate": "tcl", "bitstream": "bit"}
WRITERS = ("tcl", "hw", "clean") + STAGE_COMMANDS
COMMANDS = ("list", "check") + WRITERS
LATER = {
    "sw": "Phase 4 (firmware)",
    "all": "Phase 4 (firmware)",
    "status": "Phase 3 (re-entry and status)",
    "sim": "the simulation phase",
    "test": "the simulation phase",
}
GOALS = ("all", "hw", "sw", "sim", "test") + STAGE_COMMANDS
SIM_SELECTORS = ("SIM", "TEST", "REGRESSION", "SEED", "SIMULATOR", "WAVES")
SELECTORS = ("DCP", "XSA", "GOAL") + SIM_SELECTORS
HARDWARE_OPERATIONS = ("tcl", "hw") + STAGE_COMMANDS

OBSOLETE = {
    "ATTEMPT": (
        "ATTEMPT= is obsolete and nothing was changed. Each build root now keeps one "
        "active result per stage, so an attempt name can no longer select or clean a "
        "subset of a build. Remove ATTEMPT= from the command line, the environment and "
        "any Makefile. To keep a second set of results, use a separate build root, for "
        "example DUTCHMAN_BUILD_DIR=build/<name>; to start from a legacy checkpoint, "
        "supply it explicitly with DCP=<file> on a single stage. Phase 1 build folders "
        "are not adopted: start with a fresh build root."
    ),
}


@dataclass(frozen=True)
class Request:
    command: str                     # canonical command (generate -> tcl)
    typed: str                       # the command as given
    root: str                        # consumer root, absolute
    caller_dir: str                  # where relative CLI paths resolve from
    build_root: str                  # absolute, lexical
    build_root_given: bool           # DUTCHMAN_BUILD_DIR was set
    projects: Tuple = ()             # validated Project objects, name order
    selection: str = ""              # PROJECT= as given
    goal: Optional[str] = None       # check only
    dcp: Optional[str] = None        # absolute path of an explicit checkpoint
    checkpoint: Optional[object] = None  # its validated CheckpointInput
    xsa: Optional[str] = None        # absolute path of an explicit handoff
    sim: Tuple[Tuple[str, str], ...] = ()
    dry_run: bool = False
    search: Tuple[str, ...] = field(default=(), compare=False)

    @property
    def operation(self):
        """The operation whose inputs are validated."""
        return self.goal if self.command == "check" else self.command

    @property
    def stage_target(self):
        """The single hardware stage this request runs or checks, if any."""
        op = self.operation
        return op if op in STAGE_COMMANDS else None

    def repair(self, target, project):
        """A shell-safe make command for target with this request's selection."""
        import shlex
        parts = ["make", target, f"PROJECT={project}"]
        if self.build_root_given:
            parts.append(f"DUTCHMAN_BUILD_DIR={self.build_root}")
        return " ".join(shlex.quote(p) for p in parts)


def parse_selectors(pairs):
    """['DCP=x', ...] -> {'DCP': 'x'}; obsolete and unknown names are refused."""
    pairs = list(pairs)
    # An obsolete selector wins over every other selector error, wherever it
    # appears and with or without a value or '='.
    for pair in pairs:
        name = pair.partition("=")[0].strip()
        if name in OBSOLETE:
            raise DutchmanError(OBSOLETE[name])
    values = {}
    for pair in pairs:
        name, sep, value = pair.partition("=")
        name = name.strip()
        if not sep or not name:
            raise DutchmanError(f"Selector '{pair}' must look like NAME=value.")
        if name in OBSOLETE:
            raise DutchmanError(OBSOLETE[name])
        if name not in SELECTORS:
            raise DutchmanError(f"Unknown selector {name}=. Known: {', '.join(SELECTORS)}.")
        if name in values:
            raise DutchmanError(f"{name}= is given twice.")
        if value == "":
            raise DutchmanError(f"{name}= is given without a value. Give a value or leave "
                                f"{name} out.")
        values[name] = value
    return values


def _later(command):
    return DutchmanError(f"'{command}' is not available yet; it arrives in {LATER[command]}.")


def _check_applicability(command, goal, values, selection):
    """Which selectors each command accepts. Pure: no filesystem access."""
    target = goal if command == "check" else command
    if "GOAL" in values and command != "check":
        raise DutchmanError(f"GOAL= belongs to 'make check', not 'make {command}'. "
                            f"Use 'make check GOAL={values['GOAL']}' to validate that goal.")
    if command == "check" and goal not in GOALS:
        raise DutchmanError(f"GOAL={goal} is not a goal. Choose one of: {', '.join(GOALS)}.")
    if "DCP" in values:
        if target not in DCP_STAGES:
            where = f"GOAL={target}" if command == "check" else f"'make {command}'"
            raise DutchmanError(
                f"DCP= replaces the input of one stage and is refused on {where}. "
                f"Use it with a single stage: {', '.join('make ' + s for s in DCP_STAGES)}. "
                "Aggregate builds, project creation and synthesis need local ancestry.")
        if selection == "all":
            raise DutchmanError("DCP= applies to one project; it is refused with PROJECT=all.")
    if "XSA" in values:
        if target != "sw":
            where = f"GOAL={target}" if command == "check" else f"'make {command}'"
            raise DutchmanError(
                f"XSA= is a single project's software handoff and is refused on {where}. "
                "Use it only with 'make sw' (or 'make check GOAL=sw'); 'make all' always "
                "uses the local early XSA.")
        if selection == "all":
            raise DutchmanError("XSA= applies to one project; it is refused with PROJECT=all.")
    sim = [n for n in SIM_SELECTORS if n in values]
    if sim and target not in ("sim", "test"):
        raise DutchmanError(f"{', '.join(n + '=' for n in sim)} select simulations and are "
                            f"refused on {'GOAL=' + target if command == 'check' else 'make ' + command}.")


def _resolve_from(base, path):
    return os.path.normpath(path if os.path.isabs(path) else os.path.join(base, path))


def _explicit_file(name, path, extension):
    if not os.path.lexists(path):
        raise DutchmanError(f"{name}={path} does not exist.")
    if not os.path.isfile(path):
        raise DutchmanError(f"{name}={path} is not a regular file.")
    if os.path.splitext(path)[1].lower() != extension:
        raise DutchmanError(f"{name}={path} must be a {extension} file.")
    return path


def decode_request(command, *, root, caller_dir=None, search=(), project="", default_project="",
            build_dir="", attempt=None, selectors=(), dry_run=False, dutchman_dir=None,
            discover=True) -> Request:
    """Build the Request for one invocation, or raise DutchmanError.

    Nothing here writes, locks or starts a process. list needs only the build
    root and search path; it carries no projects.
    """
    if attempt is not None:  # any ATTEMPT, even empty, is refused
        raise DutchmanError(OBSOLETE["ATTEMPT"])
    values = parse_selectors(selectors)
    typed = command
    command = ALIASES.get(command, command)
    if command not in COMMANDS and command not in LATER:
        known = sorted(set(COMMANDS) | set(LATER) | set(ALIASES))
        raise DutchmanError(f"Unknown command '{typed}'. Known: {', '.join(known)}.")
    goal = values.get("GOAL", "all") if command == "check" else None
    goal = ALIASES.get(goal, goal)
    selection = (project or "").strip()
    _check_applicability(command, goal, values, selection)
    if command in LATER:
        raise _later(command)
    if command == "check" and goal in ("sim", "test"):
        raise _later(goal)

    root = os.path.abspath(root)
    caller_dir = os.path.abspath(caller_dir) if caller_dir else os.getcwd()
    if not os.path.isdir(caller_dir):
        raise DutchmanError(f"Caller folder {caller_dir} does not exist; relative DCP=, XSA= "
                            "and DUTCHMAN_BUILD_DIR cannot be resolved. Use absolute paths, "
                            "or set DUTCHMAN_CALLER_DIR.")
    build_root = _resolve_from(caller_dir, build_dir) if build_dir else os.path.join(root, "build")
    dcp = xsa = None
    if "DCP" in values:
        dcp = _explicit_file("DCP", _resolve_from(caller_dir, values["DCP"]), ".dcp")
    if "XSA" in values:
        xsa = _explicit_file("XSA", _resolve_from(caller_dir, values["XSA"]), ".xsa")
    sim = tuple((n, values[n]) for n in SIM_SELECTORS if n in values)

    base = dict(command=command, typed=typed, root=root, caller_dir=caller_dir,
                build_root=build_root, build_root_given=bool(build_dir), selection=selection,
                goal=goal, dcp=dcp, xsa=xsa, sim=sim, dry_run=dry_run,
                search=tuple(search) or (".",))
    if command == "list" or not discover:
        return Request(**base)

    exclude = [d for d in (dutchman_dir, build_root) if d]
    discovery = discover_projects(root, list(base["search"]), exclude=exclude)
    manifests = select_manifests(discovery, selection, default_project or None)
    operation = goal if command == "check" else command
    projects = validate_selection(manifests, _config_operation(operation))
    for p in projects:
        # Unqualified versions fail before anything runs; clean needs no tools.
        if operation in HARDWARE_OPERATIONS or (operation == "all" and p.vivado_version):
            adapters.adapter_for(p.vivado_version)
        if operation == "sw" or (operation == "all" and p.apps):
            adapters.adapter_for(p.vitis_version)
    if (dcp or xsa) and len(projects) != 1:
        raise DutchmanError("DCP= and XSA= apply to exactly one project.")
    checkpoint = None
    if dcp:
        project_ = projects[0]
        _check_not_output(dcp, project_, build_root, STAGE_OF[operation])
        checkpoint = check_input(dcp, project_, build_root, STAGE_OF[operation],
                                 adapters.adapter_for(project_.vivado_version))
    return Request(projects=tuple(projects), checkpoint=checkpoint, **base)


def _check_not_output(dcp, project, build_root, stage):
    """An explicit checkpoint may not be a file the stage would replace."""
    from ..vivado.generate import generate
    from ..artifacts.layout import Layout
    real = os.path.realpath(dcp)
    for out in generate(Layout(build_root, project), stage).outputs:
        if os.path.realpath(out) == real:
            raise DutchmanError(f"DCP={dcp} is the {stage} stage's own output {out}, which the "
                                "stage replaces. Copy it elsewhere or use another build root.")


def _config_operation(operation):
    """The config.load_project operation name for a request operation."""
    return {"bit": "bit", "tcl": "tcl", "clean": "clean"}.get(operation, operation)
