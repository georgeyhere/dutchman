"""A small dependency closure and explainable reuse decisions, not a scheduler."""

from .artifacts import validate_outputs
from .model import BuildPlan, Operation, ResolvedProject


def create(resolved: ResolvedProject, receipts: dict, fingerprints: dict) -> BuildPlan:
    operations = []
    packages = []
    for component in resolved.components:
        if component.kind != "ip":
            continue
        key = "ip/" + component.name
        receipt = receipts.get(key, {})
        reusable = receipt.get("fingerprint") == fingerprints[key] and validate_outputs(receipt.get("outputs", {}))
        predecessors = ["ip/" + dep for dep in component.dependencies if "ip/" + dep in fingerprints]
        operations.append(Operation(key, "reuse-candidate" if reusable else "package", "matching inputs/products" if reusable else "missing, changed, or corrupt package", predecessors))
        packages.append(key)
    previous = receipts.get("project", {})
    reuse = previous.get("fingerprint") == fingerprints["project"] and validate_outputs(previous.get("outputs", {}))
    operations.append(Operation("project", "inspect" if reuse else "create", "matching inputs/products; native validation pending" if reuse else "missing, changed, or corrupt project", packages))
    if "xsa" in resolved.request.targets:
        previous = receipts.get("xsa/no-bitstream", {})
        reuse_xsa = reuse and previous.get("fingerprint") == fingerprints["xsa/no-bitstream"] and validate_outputs(previous.get("outputs", {}))
        operations.append(Operation("xsa/no-bitstream", "reuse-candidate" if reuse_xsa else "export", "matching handoff/products" if reuse_xsa else "XSA needs export", ["project"]))
    return BuildPlan(operations)
