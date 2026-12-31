"""Parse and validate the consumer command without reading project configuration."""

import argparse
import json
import os
import shlex
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

from .shared.config import SIMULATORS
from .shared.errors import DutchmanError
from .shared.files import read_text, resolve_path, validate_file
from .vivado.generate import DCP_STAGES, STAGE_COMMANDS, STAGE_OF

ALIASES = {"bitstream": "bit"}
WRITERS = ("generate", "build", "hw", "test", "clean") + STAGE_COMMANDS
COMMANDS = ("list",) + WRITERS
LATER = {
    "status": "Phase 3 (re-entry and status)",
}
SIM_SELECTORS = ("SIM", "TEST", "REGRESSION", "SEED", "SIMULATOR", "WAVES")
SELECTORS = ("FLOW", "APP", "DCP", "XSA", "START", "STOP") + SIM_SELECTORS

OBSOLETE = {
    "ATTEMPT": (
        "ATTEMPT= is obsolete and nothing was changed. Each build root now keeps one "
        "active result per stage, so an attempt name can no longer select or clean a "
        "subset of a build. Remove ATTEMPT= from the command line, the environment and "
        "any Makefile. To keep a second set of results, use a separate build root, for "
        "example BUILD_DIR=build/<name>; to start from a legacy checkpoint, "
        "supply it explicitly with DCP=<file> on a single stage. Phase 1 build folders "
        "are not adopted: start with a fresh build root."
    ),
}


@dataclass(frozen=True)
class Arguments:
    target: str
    typed: str

    # Project selection
    root: str
    search: tuple[str, ...]
    selection: str
    default_project: str

    # Build settings
    caller_dir: str
    build_root: str
    build_root_given: bool
    flow: str
    app: str | None
    start: str
    stop: str
    dcp: str | None
    dry_run: bool
    xsa: str | None
    sim: tuple[tuple[str, str], ...]

    def format_make_command(self, target: str, project: str) -> str:
        """A shell-safe make command for target with this command's selection."""
        parts = ["make", target, f"PROJECT={project}"]
        if self.build_root_given:
            parts.append(f"BUILD_DIR={self.build_root}")
        return " ".join(shlex.quote(p) for p in parts)


def parse_selectors(pairs: Iterable[str]) -> dict[str, str]:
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
        if name not in SELECTORS:
            raise DutchmanError(f"Unknown selector {name}=. Known: {', '.join(SELECTORS)}.")
        if name in values:
            raise DutchmanError(f"{name}= is given twice.")
        if value == "":
            raise DutchmanError(
                f"{name}= is given without a value. Give a value or leave {name} out."
            )
        values[name] = value
    return values


def _later(command):
    return DutchmanError(f"'{command}' is not available yet; it arrives in {LATER[command]}.")


def validate_arguments(command: str, values: dict[str, str], selection: str) -> None:
    """Which selectors each command accepts. Pure: no filesystem access."""
    flow = values.get("FLOW", "hw")
    if flow not in ("hw", "sw", "all", "sim"):
        raise DutchmanError("FLOW must be hw, sw, sim or all.")
    if "FLOW" in values and command not in ("generate", "build", "clean"):
        raise DutchmanError("FLOW requires generate, build or clean.")
    if command == "build" and flow == "sim":
        raise DutchmanError("Use make test to run simulations.")
    if "APP" in values and flow != "sw":
        raise DutchmanError("APP requires FLOW=sw.")
    if flow in ("sw", "sim") and any(key in values for key in ("START", "STOP", "DCP")):
        raise DutchmanError("START, STOP and DCP select hardware operations.")
    if ("START" in values or "STOP" in values) and command not in ("generate", "build"):
        raise DutchmanError("START and STOP require generate or build.")
    for key in ("START", "STOP"):
        if key in values and values[key] not in (*STAGE_OF, "bitstream"):
            raise DutchmanError(f"Unknown {key} stage '{values[key]}'.")
    if "DCP" in values:
        if command in ("generate", "build"):
            if values.get("START") not in (*DCP_STAGES, "bitstream"):
                raise DutchmanError("DCP= requires START=opt, place, phys_opt, route or bit.")
        elif command not in DCP_STAGES:
            raise DutchmanError(
                f"DCP= replaces the input of one stage and is refused on 'make {command}'. "
                f"Use it with a single stage: {', '.join('make ' + s for s in DCP_STAGES)}. "
                "Aggregate builds, project creation and synthesis need local ancestry."
            )
        if selection == "all":
            raise DutchmanError("DCP= applies to one project; it is refused with PROJECT=all.")
    if "XSA" in values:
        if command not in ("generate", "build") or flow != "sw":
            raise DutchmanError("XSA= requires generate or build with FLOW=sw.")
        if selection == "all":
            raise DutchmanError("XSA= applies to one project; it is refused with PROJECT=all.")
    sim = [n for n in SIM_SELECTORS if n in values]
    sim_allowed = command == "test" or (command == "generate" and flow == "sim")
    if sim and not sim_allowed:
        raise DutchmanError(
            f"{', '.join(n + '=' for n in sim)} select simulations and are "
            f"refused on make {command}."
        )
    if sim_allowed:
        if "TEST" in values and "REGRESSION" in values:
            raise DutchmanError("Choose either TEST= or REGRESSION=, not both.")
        if "REGRESSION" in values and "SIM" not in values:
            raise DutchmanError("REGRESSION= requires SIM=<name>.")
        if "SEED" in values:
            try:
                seed = int(values["SEED"])
            except ValueError:
                seed = -1
            if seed < 0:
                raise DutchmanError("SEED= must be a non-negative integer.")
        if "SIMULATOR" in values and values["SIMULATOR"] not in SIMULATORS:
            raise DutchmanError(
                f"Unknown SIMULATOR={values['SIMULATOR']}. Choose one of: {', '.join(SIMULATORS)}."
            )
        if "WAVES" in values and values["WAVES"].lower() not in ("0", "1", "true", "false"):
            raise DutchmanError("WAVES= must be 0 or 1.")


def parse_command(
    command: str,
    *,
    root: str,
    caller_dir: str | None = None,
    search: Iterable[str] = (),
    project: str = "",
    default_project: str = "",
    build_dir: str = "",
    attempt: str | None = None,
    selectors: Iterable[str] = (),
    dry_run: bool = False,
) -> Arguments:
    """Normalize one request for the CLI or an in-process caller."""
    if attempt is not None:  # any ATTEMPT, even empty, is refused
        raise DutchmanError(OBSOLETE["ATTEMPT"])
    values = parse_selectors(selectors)
    typed = command
    command = ALIASES.get(command, command)
    if command in ("sw", "all"):
        raise DutchmanError(f"Use make build FLOW={command}.")
    if command not in COMMANDS and command not in LATER:
        known = sorted(set(COMMANDS) | set(LATER) | set(ALIASES))
        raise DutchmanError(f"Unknown command '{typed}'. Known: {', '.join(known)}.")
    selection = (project or "").strip()
    validate_arguments(command, values, selection)
    if command in LATER:
        raise _later(command)

    root = os.path.abspath(root)
    caller_dir = os.path.abspath(caller_dir) if caller_dir else os.getcwd()
    if not os.path.isdir(caller_dir):
        raise DutchmanError(
            f"Caller folder {caller_dir} does not exist; relative DCP=, XSA= "
            "and BUILD_DIR cannot be resolved. Use absolute paths, "
            "or set CALLER_DIR."
        )
    build_root = resolve_path(caller_dir, build_dir) if build_dir else os.path.join(root, "build")
    dcp = xsa = None
    if "DCP" in values:
        dcp = validate_file("DCP", resolve_path(caller_dir, values["DCP"]), ".dcp")
    if "XSA" in values:
        xsa = validate_file("XSA", resolve_path(caller_dir, values["XSA"]), ".xsa")
    sim = tuple((n, values[n]) for n in SIM_SELECTORS if n in values)

    return Arguments(
        default_project=default_project,
        target=command,
        flow=values.get("FLOW", ""),
        app=values.get("APP"),
        start=values.get("START", ""),
        stop=values.get("STOP", ""),
        typed=typed,
        root=root,
        caller_dir=caller_dir,
        build_root=build_root,
        build_root_given=bool(build_dir),
        selection=selection,
        dcp=dcp,
        xsa=xsa,
        sim=sim,
        dry_run=dry_run,
        search=tuple(search) or (".",),
    )


def parse_arguments(
    argv: Sequence[str] | None = None, environ: Mapping[str, str] | None = None
) -> Arguments:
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
    ap.add_argument(
        "--dry-run", action="store_true", help="preview the command without changing files"
    )
    args = ap.parse_args(argv)
    env = os.environ if environ is None else environ
    if args.attempt is None:
        args.attempt = env.get("ATTEMPT")

    return parse_command(
        args.command,
        root=args.root,
        caller_dir=args.caller_dir,
        search=args.search,
        project=args.project,
        default_project=args.default_project,
        build_dir=args.build_dir,
        attempt=args.attempt,
        selectors=args.selector,
        dry_run=args.dry_run,
    )


def resolve_recipe(args: Arguments, path: str) -> Arguments:
    """A plain build replays the saved selectors. Explicit flags start a new selection."""
    if args.flow:
        return args
    if args.target == "clean":
        return replace(args, flow="all")
    if args.target != "build" or args.start or args.stop or args.dcp:
        return replace(args, flow="hw")

    text = read_text(path)
    if text is None:
        return replace(args, flow="hw")
    try:
        values = json.loads(text)
        if not isinstance(values, dict) or not all(
            isinstance(v, str) and "\0" not in v for v in values.values()
        ):
            raise ValueError
        # Hardware recipes written before FLOW only stored the bounds and DCP.
        if values.keys() == {"START", "STOP", "DCP"}:
            values["FLOW"] = "hw"
        flow = values["FLOW"]
        if flow not in ("hw", "sw", "all"):
            raise ValueError
        if flow == "sw":
            if values.keys() != {"FLOW", "APP", "XSA"}:
                raise ValueError
        elif (
            values.keys() != {"FLOW", "START", "STOP", "DCP"}
            or not values["START"]
            or not values["STOP"]
        ):
            raise ValueError

        for key in ("DCP", "XSA"):
            if values.get(key) and not os.path.isabs(values[key]):
                raise ValueError
    except (KeyError, ValueError, RecursionError):
        raise DutchmanError(f"Invalid recipe {path}. Run make generate again.") from None

    validate_arguments("build", {k: v for k, v in values.items() if v}, args.selection)
    return replace(
        args,
        flow=flow,
        app=values.get("APP") or None,
        xsa=values.get("XSA") or None,
        start=values.get("START", ""),
        stop=values.get("STOP", ""),
        dcp=values.get("DCP") or None,
    )
