#!/usr/bin/env python3
"""Dutchman entry point for dutchman.mk."""

import os
import sys
from typing import Mapping, Sequence, TextIO

# A preview must leave no bytecode in the checkout.
if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dutchman import checkout_root
from dutchman.arguments import Arguments, parse_arguments
from dutchman.build import execute_build, prepare_build, preview_build
from dutchman.shared.errors import DutchmanError
from dutchman.shared.projects import discover_projects, list_projects, select_projects

CHECKOUT_DIR = checkout_root()


def run_command(args: Arguments, out: TextIO, environ: Mapping[str, str] | None = None) -> int:
    #--------------------------#
    # Project Discovery        #
    #--------------------------#

    discovery = discover_projects(args.root, args.search, exclude=[CHECKOUT_DIR, args.build_root])
    if args.target == "list":
        list_projects(discovery, args.root, args.default_project, out)
        return 0

    projects = select_projects(discovery, args.selection, args.default_project)

    #--------------------------#
    # Build Preparation        #
    #--------------------------#

    if args.dry_run:
        print(f"dutchman: {args.typed}", file=out)
        print(f"  build root: {args.build_root}", file=out)

    # Check every project before changing any workspace.
    builds = []
    errors = []
    for project in projects:
        try:
            build = prepare_build(args, project)
            builds.append(build)
            if args.dry_run:
                preview_build(build, out)
        except DutchmanError as exc:
            if args.dry_run:
                print(f"  {project.name} blocked: {exc}", file=out)
            errors.append(str(exc))

    if errors:
        raise DutchmanError("Nothing was changed.\n" + "\n".join(dict.fromkeys(errors)))
    if args.dry_run:
        return 0

    #--------------------------#
    # Build Execution          #
    #--------------------------#

    for build in builds:
        status = execute_build(build, out, environ)
        if status:
            return status
    return 0


def main(
    argv: Sequence[str] | None = None,
    out: TextIO | None = None,
    environ: Mapping[str, str] | None = None,
) -> int:
    try:
        args = parse_arguments(argv, environ)
        return run_command(args, out or sys.stdout, environ)
    except (DutchmanError, OSError) as exc:
        print(f"dutchman: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
