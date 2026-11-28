"""One CLI, one application boundary, and explicit machine-readable failures."""

import argparse
import json
import signal
import sys
from pathlib import Path

from . import api, diagnostics
from .model import BuildError
from .workspace import Workspace


EXITS = {"invalid-request": 2, "tool-unavailable": 3, "unsupported-capability": 4,
         "native-failure": 5, "quality-failure": 6, "invalid-artifact": 7,
         "workspace-busy": 8, "stale-input": 9, "interrupted": 130}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise BuildError("invalid-request", message)


def parser() -> Parser:
    root = Parser(description="Headless project and XSA builds with inspectable generated Tcl")
    root.add_argument("--consumer-root", default=".")
    commands = root.add_subparsers(dest="command", required=True)
    for name in ("build", "generate", "plan", "status", "inspect", "clean", "list", "doctor"):
        command = commands.add_parser(name)
        command.add_argument("--json", action="store_true")
        if name in {"list", "doctor"}:
            continue
        command.add_argument("--label", required=True)
        command.add_argument("--build-root", default="build")
        if name in {"build", "generate", "plan"}:
            command.add_argument("--project", dest="project_name", help="discovered name or consumer-relative manifest path")
            command.add_argument("--profile")
            command.add_argument("--target", dest="targets", action="append")
            command.add_argument("--jobs", type=int)
            command.add_argument("--include-bitstream", type=int, choices=[0, 1])
            command.add_argument("--component-override", action="append", default=[])
            command.add_argument("--reset-overrides", action="store_true")
            command.add_argument("--to")
            command.add_argument("--restart")
        if name == "inspect":
            command.add_argument("--kind", choices=["resolved", "context"], default="resolved")
            command.add_argument("--operation", default="project")
    return root


def dispatch(args) -> dict:
    consumer = Path(args.consumer_root).resolve()
    if any(ord(c) < 32 for c in str(consumer)):
        raise BuildError("invalid-request", "Control characters are unsupported in consumer roots")
    if not consumer.is_dir():
        raise BuildError("invalid-request", f"Consumer root is not a directory: {consumer}")
    if args.command == "list":
        return diagnostics.projects(consumer)
    if args.command == "doctor":
        return diagnostics.doctor(consumer)
    workspace = Workspace(consumer, consumer / args.build_root, args.label)
    selectors = {}
    if args.command in {"build", "generate", "plan"}:
        if args.to is not None or args.restart is not None:
            raise BuildError("unsupported-capability", "Stage stop/restart controls require later hardware qualification")
        overrides = {}
        for item in args.component_override:
            key, separator, value = item.partition("=")
            if not separator or not key or not value:
                raise BuildError("invalid-request", "Component overrides use name=path")
            if key in overrides:
                raise BuildError("invalid-request", f"Duplicate component override {key}")
            overrides[key] = value
        options = {key: value for key, value in (("jobs", args.jobs), ("include_bitstream", args.include_bitstream)) if value is not None}
        selectors = {"project_name": args.project_name, "profile": args.profile, "targets": args.targets,
                     "options": options, "overrides": overrides, "reset": args.reset_overrides}
    if args.command in {"build", "generate"}:
        return api.run(workspace, command=args.command, **selectors)
    if args.command == "plan":
        return diagnostics.build_plan(workspace, **selectors)
    if args.command == "status":
        return diagnostics.status(workspace)
    if args.command == "inspect":
        return diagnostics.inspect(workspace, args.kind, args.operation)
    if args.command == "clean":
        return api.clean(workspace)
    raise BuildError("invalid-request", "Unknown command")


def main(argv=None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if not arguments:
        parser().print_help()
        return 0
    machine = "--json" in arguments
    try:
        args = parser().parse_args(arguments)
        result = dispatch(args)
        if machine or args.command in {"plan", "status", "inspect"}:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        elif args.command == "list":
            for item in result["projects"]:
                print(f"{item['name']}: {item['description']}\n  {item['manifest']}")
        elif args.command == "build":
            print(f"Succeeded: {result['label']}")
            for item in result["operations"]:
                print(f"  {item['operation']}: {item['action']}")
                for product in item["products"]:
                    print(f"    {product}")
        elif args.command == "generate":
            print(f"Generated: {result['path']}\nNative checks pending")
        else:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    except (BuildError, KeyboardInterrupt) as exc:
        category = getattr(exc, "category", "interrupted")
        result = {"schema": 1, "outcome": "failed", "category": category, "message": str(exc) or "Interrupted", "context": getattr(exc, "context", {})}
        if machine:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            print(f"{category}: {result['message']}", file=sys.stderr)
            if result["context"]:
                print(json.dumps(result["context"], indent=2), file=sys.stderr)
        return EXITS[category]


def interrupted(signum, frame):
    raise KeyboardInterrupt
