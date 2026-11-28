"""Read-only projections and explicit tool readiness checks."""

from pathlib import Path

from . import api, config, execute, plan, tools
from .model import BuildError, data
from .records import file_hash, read


def projects(consumer: Path) -> dict:
    return {"schema": 1, "projects": [{"name": name, "manifest": str(path), "description": config.load(path).get("description", "")} for name, path in config.discover(consumer).items()],
            "capabilities": {"targets": ["project", "xsa"], "include_bitstream": [0], "component_kinds": ["rtl", "ip-library", "ip"], "native_restart": False}}


def doctor(consumer: Path) -> dict:
    tool = tools.probe(consumer)
    from .model import BuildRequest
    checks = []
    for name, manifest in config.discover(consumer).items():
        selected = BuildRequest(str(consumer), str(consumer / "build"), "doctor", str(manifest))
        api.resolve(selected)
        checks.append({"project": name, "declared_inputs": "present"})
    return {"schema": 1, "outcome": "ready", "vivado": tool.identity, "projects": checks, "native_design_build": "not checked"}


def build_plan(workspace, **selectors) -> dict:
    selected = api.request(workspace, **selectors)
    resolved = api.resolve(selected)
    api.prepare(resolved, workspace)
    previous = execute.receipts(workspace) if workspace.root.exists() else {}
    recorded_tool = previous.get("project", {}).get("tool", {"release": "2025.2", "live": "unchecked"})
    result = plan.create(resolved, previous, api.fingerprints(resolved, recorded_tool))
    return {"schema": 1, "label": workspace.label, "plan": data(result), "tool_check": "pending"}


def inspect(workspace, kind: str, operation: str) -> dict:
    generation = workspace.generation()
    api.verify_package(generation)
    path = generation / ("resolved.json" if kind == "resolved" else f"contexts/{operation}.json")
    workspace.owned(path)
    if not path.resolve().is_relative_to(generation):
        raise BuildError("invalid-request", "Inspection operation escapes the generation")
    return {"schema": 1, "generation": generation.name, "kind": kind, "data": read(path), "native_check": "pending"}


def status(workspace) -> dict:
    generation = workspace.generation()
    api.verify_package(generation)
    resolved = read(generation / "resolved.json")
    changed = [p for p, digest in resolved["inventory"].items() if not Path(p).is_file() or file_hash(Path(p)) != digest]
    try:
        current = api.resolve(api.request(workspace))
        if current.inventory != resolved["inventory"]:
            changed = sorted(set(changed) | set(current.inventory).symmetric_difference(resolved["inventory"]))
        if current.project_identity != resolved["project_identity"]:
            changed.append("effective hardware or generator identity")
    except BuildError as exc:
        changed.append(str(exc))
    receipts = execute.receipts(workspace)
    operations = []
    from .artifacts import validate_outputs
    for key, receipt in receipts.items():
        operations.append({"operation": key, "state": "stale" if changed or not validate_outputs(receipt.get("outputs", {})) else "reuse-candidate", "native_state": "unchecked", "products": list(receipt.get("outputs", {}))})
    active = workspace.root / "state" / "active.json"
    return {"schema": 1, "label": workspace.label, "generation": generation.name, "changed_inputs": changed, "operations": operations, "last_process": read(active) if active.exists() else None}
