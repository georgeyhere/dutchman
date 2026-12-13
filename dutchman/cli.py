"""The one Python entry point behind dutchman.mk.

    dutchman.py <command> --root <consumer> [--search <path>]... [--project NAME|all]
                [--attempt NAME] [--default-project NAME] [--build-dir DIR]

Commands: list, generate, project, synth, opt, place, phys_opt, route, bit, hw,
clean. hw runs every stage in one Vivado session through hw.tcl, unless the
project sets [build] hw_session = "per_stage"; single-stage commands always
run in their own fresh Vivado. sw, all and status arrive in later phases and say so.
"""

import argparse
import os
import shutil
import sys

from . import adapters
from .discovery import load_projects, select
from .errors import DutchmanError
from .generate import generate, generate_all, generate_hw, stages_for, write_scripts
from .layout import DEFAULT_ATTEMPT, STAGES, Layout
from .local import load_local
from .runner import ProjectLock, run_stage

STAGE_TARGETS = {"project": "project", "synth": "synth", "opt": "opt", "place": "place",
                 "phys_opt": "phys_opt", "route": "route", "bit": "bitstream",
                 "bitstream": "bitstream"}
LATER = {"sw": "Phase 4 (firmware)", "all": "Phase 4 (firmware)",
         "status": "Phase 3 (re-entry and status)"}
DUTCHMAN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _parser():
    ap = argparse.ArgumentParser(prog="dutchman", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command")
    ap.add_argument("--root", default=".", help="consumer repository root")
    ap.add_argument("--search", action="append", default=[], help="project search path (repeatable)")
    ap.add_argument("--project", default="", help="project name, or 'all'")
    ap.add_argument("--default-project", default="")
    ap.add_argument("--attempt", default="")
    ap.add_argument("--build-dir", default="", help="default: <root>/build")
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
    cmd = args.command
    if cmd in LATER:
        raise DutchmanError(f"'{cmd}' is not available yet; it arrives in {LATER[cmd]}.")
    known = {"list", "generate", "hw", "clean"} | set(STAGE_TARGETS)
    if cmd not in known:
        raise DutchmanError(f"Unknown command '{cmd}'. Known: {', '.join(sorted(known | set(LATER)))}.")
    root = os.path.abspath(args.root)
    build_root = os.path.abspath(args.build_dir) if args.build_dir else os.path.join(root, "build")
    projects = load_projects(root, _split(args.search) or ["."], exclude=[DUTCHMAN_DIR, build_root])

    if cmd == "list":
        for p in projects:
            print(f"{p.name:<20} {os.path.relpath(p.config_path, root)}", file=out)
        return 0

    chosen = select(projects, args.project, args.default_project or None)
    attempt = args.attempt or DEFAULT_ATTEMPT
    for p in chosen:
        adapters.adapter_for(p.vivado_version)  # unqualified versions fail before anything runs

    if cmd == "clean":
        for p in chosen:
            _clean(Layout(build_root, p, attempt), out)
        return 0

    if cmd == "generate":
        for p in chosen:
            layout = Layout(build_root, p, attempt)
            scripts = generate_all(layout)
            written = write_scripts(scripts)
            print(f"{p.name}: {len(scripts)} scripts in {os.path.dirname(scripts[0].path)}"
                  f" ({len(written)} changed)", file=out)
        return 0

    local = load_local(root)
    for p in chosen:
        layout = Layout(build_root, p, attempt)
        vivado = adapters.resolve_executable("vivado", p.vivado_version, local, environ)
        adapter = adapters.adapter_for(p.vivado_version)
        stages = stages_for(p) if cmd == "hw" else [STAGE_TARGETS[cmd]]
        if cmd != "hw" and stages[0] not in stages_for(p):
            raise DutchmanError(f"{p.name}: stage '{stages[0]}' is disabled in the config.")
        with ProjectLock(layout.lock, p.name):
            write_scripts(generate_all(layout))
            if cmd == "hw" and p.hw_session == "single":
                # One Vivado session runs every stage through hw.tcl.
                scripts = [generate_hw(layout)]
            else:
                scripts = [generate(layout, stage) for stage in stages]
            for script in scripts:
                if cmd != "hw":
                    _require_inputs(p, script)
                result = run_stage(script, layout, vivado, adapter, out=out, environ=environ)
                if not result.ok:
                    return 1
    return 0


def _require_inputs(project, script):
    missing = [i for i in script.inputs if not os.path.exists(i)]
    if missing:
        prev = STAGES[max(0, STAGES.index(script.stage) - 1)]
        raise DutchmanError(f"{project.name}: {script.stage} needs {missing[0]}, which does not exist. "
                            f"Run the earlier stages first (for example 'make {prev}').")


def _clean(layout, out):
    target = layout.root
    if not os.path.isdir(target):
        print(f"{layout.project.name}: nothing to clean", file=out)
        return
    if os.path.basename(target) != layout.project.name:
        raise DutchmanError(f"Refusing to remove unexpected folder {target}")
    with ProjectLock(layout.lock, layout.project.name):
        for entry in os.listdir(target):
            if entry == ".lock":
                continue
            path = os.path.join(target, entry)
            if os.path.isdir(path) and not os.path.islink(path):
                shutil.rmtree(path)
            else:
                os.remove(path)
    print(f"{layout.project.name}: removed {target}", file=out)
