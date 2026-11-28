"""Execute the small Phase 1 graph and publish only checked native products."""

import json
import shutil
import sys
import time
import uuid
from pathlib import Path

from . import artifacts, process
from .model import BuildError, ResolvedProject, data
from .records import file_hash, read, write


def receipts(workspace) -> dict:
    path = workspace.owned(workspace.root / "artifacts" / "manifest.json")
    if not path.exists():
        return {}
    manifest = read(path)
    if manifest.get("schema") != 1 or not isinstance(manifest.get("operations"), dict):
        raise BuildError("invalid-artifact", "Invalid current-artifact manifest")
    result = {}
    for operation, relative in manifest["operations"].items():
        path = workspace.owned(workspace.root / relative)
        record = read(path)
        if record.get("schema") != 1 or record.get("operation") != operation:
            raise BuildError("invalid-artifact", f"Invalid success receipt: {path}")
        for product in record.get("outputs", {}):
            workspace.owned(Path(product))
        result[operation] = record
    return result


def invalidate_for_resolution(workspace, resolved: ResolvedProject) -> None:
    """Invalidate known-stale advertisements even if a tool probe later fails."""
    path = workspace.owned(workspace.root / "artifacts" / "manifest.json")
    if not path.exists():
        return
    manifest = read(path)
    previous = receipts(workspace)
    stale = []
    for key, receipt in previous.items():
        expected = resolved.component_identities.get(key.split("/", 1)[1]) if key.startswith("ip/") else resolved.project_identity
        valid = receipt.get("input_identity") == expected and artifacts.validate_outputs(receipt.get("outputs", {}))
        try:
            artifacts.quality(receipt.get("quality", {}).get("critical_warnings", []), resolved.definition.get("quality", {}))
        except BuildError:
            valid = False
        if not valid:
            stale.append(key)
    if "project" in stale and "xsa/no-bitstream" in manifest["operations"]:
        stale.append("xsa/no-bitstream")
    for key in stale:
        manifest["operations"].pop(key, None)
    if stale:
        manifest["invalidated"] = sorted(set(stale))
        write(path, manifest)


def native(workspace, tool, generation: Path, script: str, key: str, operation: str,
           policy: dict, verify_inputs) -> tuple[dict, Path, dict]:
    attempt = uuid.uuid4().hex
    directory = workspace.owned(workspace.root / "attempts" / key / attempt)
    results = directory / "results"
    results.mkdir(parents=True)
    logs = workspace.owned(workspace.root / "logs" / key / attempt)
    argv = [tool.executable, "-mode", "batch", "-source", str(generation / script),
            "-log", str(logs / "vivado.log"), "-journal", str(logs / "vivado.jou"),
            "-tclargs", str(results)]
    verify_inputs()
    print(f"{key}: {operation}; logs: {logs}", file=sys.stderr)
    try:
        code = process.run(argv, tool.environment, workspace.root, logs,
                           workspace.root / "state" / "active.json", directory / "invocation.json")
        if code:
            raise BuildError("native-failure", f"Vivado exited with status {code}")
        verify_inputs()
        quality = artifacts.check_logs(logs / "console.log", policy)
        values = artifacts.observation(results / "observed.json", operation)
        required = {"ip": {"package", "component", "part", "tool_version"},
                    "project": {"project_file", "project", "part", "bd_file", "wrappers", "inventory", "tool_version"},
                    "inspect": {"project_file", "project", "part", "bd_file", "wrappers", "inventory", "tool_version"},
                    "xsa": {"project", "part", "include_bitstream", "xsa", "tool_version"}}
        if required[operation] - values.keys():
            raise BuildError("invalid-artifact", "Native observation is missing required operation fields")
        if values.get("tool_version") != tool.identity["release"]:
            raise BuildError("invalid-artifact", "Native tool identity does not match the probed tool")
        return values, directory, quality
    except BuildError as exc:
        exc.context.update(operation=key, attempt=attempt, logs=str(logs))
        write(directory / "failure.json", {"schema": 1, "category": exc.category, "message": str(exc), **exc.context})
        raise


def build(workspace, resolved: ResolvedProject, tool, generation: Path, plan, fingerprints: dict,
          previous: dict, contexts: dict, invocation: Path, verify_inputs) -> dict:
    policy = resolved.definition.get("quality", {})
    manifest_path = workspace.owned(workspace.root / "artifacts" / "manifest.json")
    current = read(manifest_path) if manifest_path.exists() else {"schema": 1, "operations": {}}
    suspended_xsa = current["operations"].get("xsa/no-bitstream")
    # One authoritative current-artifact manifest. Historical receipts never change.
    for op in plan.operations:
        current["operations"].pop(op.key, None)
    if any(op.key == "project" for op in plan.operations):
        current["operations"].pop("xsa/no-bitstream", None)
    current["invocation"] = invocation.name
    write(manifest_path, current)
    results = []

    def accept(key: str, outputs: list[Path], evidence: dict, quality: dict, action: str):
        verify_inputs()
        for path in outputs:
            workspace.owned(path)
            if not path.is_file():
                raise BuildError("invalid-artifact", f"Missing product {path}")
        receipt_id = uuid.uuid4().hex
        receipt_path = workspace.owned(workspace.root / "state" / "receipts" / key / (receipt_id + ".json"))
        record = {"schema": 1, "operation": key, "action": action,
                  "fingerprint": fingerprints[key], "hardware_lineage": resolved.project_identity,
                  "input_identity": resolved.component_identities[key.split("/", 1)[1]] if key.startswith("ip/") else resolved.project_identity,
                  "generation": generation.name, "invocation": invocation.name,
                  "tool": tool.identity, "finished_utc": time.time(),
                  "started_utc": operation_started,
                  "outputs": {str(p): file_hash(p) for p in outputs}, "evidence": evidence,
                  "quality": quality, "predecessors": dict(current["operations"])}
        write(receipt_path, record)
        current["operations"][key] = str(receipt_path.relative_to(workspace.root))
        if "invalidated" in current:
            current["invalidated"] = [item for item in current["invalidated"] if item != key]
        write(manifest_path, current)
        results.append({"operation": key, "action": action, "receipt": str(receipt_path), "products": [str(p) for p in outputs]})

    for op in plan.operations:
        operation_started = time.time()
        old = previous.get(op.key, {})
        if op.key.startswith("ip/"):
            name = op.key.split("/", 1)[1]
            component = next(c for c in resolved.components if c.name == name)
            context = contexts[op.key]
            destination = workspace.owned(Path(context.package_dir))
            if op.action == "reuse-candidate":
                files = artifacts.validate_package(destination, component.definition["ip"]["vlnv"])
                quality = artifacts.quality(old["quality"]["critical_warnings"], policy)
                accept(op.key, [destination / p for p in files], old["evidence"], quality, "reused")
                continue
            if destination.exists():
                raise BuildError("invalid-artifact", f"Occupied invalid package version: {destination}; clean the owned label or choose a new label")
            workspace.remove(Path(context.project_dir))
            values, attempt, quality = native(workspace, tool, generation, "ip_package_" + name + ".tcl", op.key, "ip", policy, verify_inputs)
            if values["part"] != resolved.definition["hardware"]["part"] or values["component"] != name:
                raise BuildError("invalid-artifact", "Native IP package identity differs from the request")
            source = workspace.owned(Path(values["package"]))
            if source != attempt / "results" / "package":
                raise BuildError("invalid-artifact", "Unexpected native package staging directory")
            files = artifacts.validate_package(source, component.definition["ip"]["vlnv"])
            verify_inputs()
            destination.parent.mkdir(parents=True, exist_ok=True)
            source.rename(destination)
            artifacts.validate_package(destination, component.definition["ip"]["vlnv"])
            accept(op.key, [destination / p for p in files], {"attempt": str(attempt)}, quality, "packaged")
        elif op.key == "project":
            context = contexts["project"]
            inspect = op.action == "inspect"
            if inspect:
                artifacts.quality(old["quality"]["critical_warnings"], policy)
            else:
                workspace.remove(Path(context.project_dir))
                for hook in context.hooks:
                    for output in hook["outputs"]:
                        path = workspace.owned(Path(output))
                        path.parent.mkdir(parents=True, exist_ok=True)
                        if path.exists():
                            if not path.is_file():
                                raise BuildError("invalid-request", f"Hook output must be a file: {path}")
                            path.unlink()
            values, attempt, quality = native(workspace, tool, generation, "inspect.tcl" if inspect else "project.tcl", "project", "inspect" if inspect else "project", policy, verify_inputs)
            if values.get("project") != context.name or values.get("part") != context.part or values.get("project_file") != context.project_file:
                raise BuildError("invalid-artifact", "Native project identity differs from the request")
            try:
                wrappers = json.loads(values["wrappers"])
                if not isinstance(wrappers, list) or not wrappers or any(not isinstance(p, str) for p in wrappers):
                    raise ValueError("expected a nonempty wrapper-path list")
                if Path(values["inventory"]) != attempt / "results/inventory.json":
                    raise ValueError("inventory must be fresh in the attempt results directory")
                outputs = [Path(values["project_file"]), Path(values["bd_file"]),
                           *[Path(p) for p in wrappers], Path(values["inventory"]),
                           *[Path(p) for hook in context.hooks for p in hook["outputs"]]]
            except (KeyError, ValueError, TypeError) as exc:
                raise BuildError("invalid-artifact", "Malformed native project products") from exc
            for path in outputs:
                workspace.owned(path)
            inventory = artifacts.observation(Path(values["inventory"]), "inventory")
            if inventory.get("part") != context.part or inventory.get("top") != context.top:
                raise BuildError("invalid-artifact", "Wrong part/top in native inventory")
            if inspect:
                quality = artifacts.quality(old["quality"]["critical_warnings"] + quality["critical_warnings"], policy)
            accept(op.key, outputs, {"attempt": str(attempt), "inventory": values["inventory"]}, quality, "reused" if inspect else "created")
            old_xsa = previous.get("xsa/no-bitstream", {})
            if "xsa" not in resolved.request.targets and suspended_xsa and old_xsa.get("fingerprint") == fingerprints["xsa/no-bitstream"] and artifacts.validate_outputs(old_xsa.get("outputs", {})):
                try:
                    artifacts.quality(old_xsa.get("quality", {}).get("critical_warnings", []), policy)
                except BuildError:
                    pass  # Retain the archive historically, without advertising success.
                else:
                    current["operations"]["xsa/no-bitstream"] = suspended_xsa
                    write(manifest_path, current)
        elif op.key == "xsa/no-bitstream":
            context = contexts["project"]
            destination = workspace.owned(workspace.root / "artifacts" / "hardware" / "xsa" / "no-bitstream" / "design.xsa")
            if op.action == "reuse-candidate":
                inspection = artifacts.validate_xsa(destination, context.part, context.top)
                accept(op.key, [destination], {"archive": inspection}, artifacts.quality(old["quality"]["critical_warnings"], policy), "reused")
                continue
            values, attempt, quality = native(workspace, tool, generation, "xsa.tcl", op.key, "xsa", policy, verify_inputs)
            source = workspace.owned(Path(values.get("xsa", "")))
            if values.get("include_bitstream") != "false" or source != attempt / "results" / "design.xsa":
                raise BuildError("invalid-artifact", "Wrong XSA inclusion mode or staging product")
            inspection = artifacts.validate_xsa(source, context.part, context.top)
            verify_inputs()
            artifacts.publish_file(source, destination)
            accept(op.key, [destination], {"attempt": str(attempt), "archive": inspection}, quality, "exported")
    return {"schema": 1, "outcome": "succeeded", "label": workspace.label, "generation": generation.name, "operations": results}
