"""Shared application functions for human CLI and structured callers."""

import json
import shutil
import tempfile
import uuid
from pathlib import Path

from . import components, config, execute, plan, tools
from .inputs import Inventory, path_at, provenance
from .model import BuildError, BuildRequest, ResolvedProject, data
from .records import encoded, engine_identity, file_hash, identity, read, write
from .sources import resolve_groups
from .vivado import exports, ip, project, render
from .workspace import Workspace


def verify_package(directory: Path) -> None:
    manifest = read(directory / "manifest.json")
    if manifest.get("schema") != 1 or identity(manifest.get("files")) != directory.name:
        raise BuildError("invalid-artifact", "Generated package identity is invalid")
    for relative, digest in manifest["files"].items():
        path = directory / relative
        if not path.resolve().is_relative_to(directory) or path.is_symlink() or not path.is_file() or file_hash(path) != digest:
            raise BuildError("invalid-artifact", f"Generated package was modified or is incomplete: {relative}")


def request(workspace: Workspace, *, project_name=None, profile=None, targets=None,
            options=None, overrides=None, reset=False) -> BuildRequest:
    if (workspace.root / "current.json").exists():
        generation = workspace.generation()
        verify_package(generation)
        old = read(generation / "request.json")
        if old.get("schema") != 1:
            raise BuildError("invalid-artifact", "Unsupported request schema")
        result = BuildRequest(**old)
        if result.consumer_root != str(workspace.consumer) or result.build_root != str(workspace.build_root) or result.label != workspace.label:
            raise BuildError("invalid-request", "Recorded roots/label differ; create a new workspace after relocation")
    else:
        if not project_name or not targets:
            raise BuildError("invalid-request", "A new label requires --project and --target")
        selected_path = config.select_project(workspace.consumer, project_name)
        result = BuildRequest(str(workspace.consumer), str(workspace.build_root), workspace.label, str(selected_path))
    if project_name:
        if str(config.select_project(workspace.consumer, project_name)) != result.project:
            raise BuildError("invalid-request", "A label cannot be rebound to another project")
    if reset:
        result.options.clear()
        result.component_overrides.clear()
    if profile is not None:
        config.name(profile, "profile")
        result.profile = profile
    if targets is not None:
        if not targets or set(targets) - {"project", "xsa"}:
            raise BuildError("unsupported-capability", "Phase 1 supports only project and XSA without bitstream")
        result.targets = sorted(set(targets))
    result.options.update(options or {})
    result.component_overrides.update(overrides or {})
    config.keys(result.options, {"include_bitstream", "jobs"}, "request.options")
    if result.options.get("include_bitstream", 0) != 0:
        raise BuildError("unsupported-capability", "XSA with bitstream is Phase 2 work")
    if "include_bitstream" in result.options and "xsa" not in result.targets:
        raise BuildError("invalid-request", "Bitstream inclusion only applies to an explicit XSA goal; reset overrides when changing goals")
    if "jobs" in result.options and (type(result.options["jobs"]) is not int or result.options["jobs"] < 1):
        raise BuildError("invalid-request", "jobs must be a positive integer")
    if workspace.root.exists():
        workspace.check_owner(result.project)
    return result


def resolve(request: BuildRequest) -> ResolvedProject:
    manifest, consumer = Path(request.project), Path(request.consumer_root)
    inventory = Inventory()
    inventory.add(manifest)
    definition = config.project(manifest, request.profile)
    if path_at(manifest.parent, definition.get("consumer_root", ".")) != consumer:
        raise BuildError("invalid-request", "Project consumer_root differs from the selected consumer")
    if "jobs" in request.options:
        definition["resources"]["jobs"] = request.options["jobs"]
    context = {"flow": "synthesis", "tool": "vivado", "profile": request.profile}
    reasons = []
    selected = components.resolve(definition, manifest.parent, consumer, request.component_overrides, context, inventory, reasons)
    # RTL required only by a packaged IP belongs inside that package, not the
    # final project's direct sources. Only selected RTL roots export source groups.
    aliases = definition.get("components", {})
    selected_paths = set()
    for alias in definition["hardware"].get("components", []):
        original = path_at(manifest.parent, aliases[alias]["manifest"])
        declared_name = config.load(original)["name"] if original.is_file() else alias
        override = request.component_overrides.get(alias, request.component_overrides.get(declared_name))
        selected_paths.add(str(path_at(consumer, override) if override else original))
    component_groups = list({g.origin: g for c in selected if c.kind == "rtl" and c.manifest in selected_paths for g in c.groups}.values())
    exports = list(dict.fromkeys(p for g in component_groups for p in g.export_include_dirs))
    groups = component_groups + resolve_groups(definition, manifest.parent, definition["name"], definition["hardware"], context, inventory, reasons, exports)
    metadata = {}
    for group in groups:
        for source in group.files:
            if source.path in metadata and metadata[source.path] != source.properties:
                raise BuildError("invalid-request", f"Conflicting declarations for {source.path}")
            metadata[source.path] = source.properties
    hw = definition["hardware"]
    repositories = hw.setdefault("repositories", {})
    for kind in ("boards", "ip"):
        paths = []
        for entry in repositories.get(kind, []):
            config.keys(entry, {"path", "base"}, "hardware.repositories." + kind)
            if entry.get("base", "manifest") not in {"manifest", "consumer"}:
                raise BuildError("invalid-request", "Repository base must be manifest or consumer")
            path = path_at(consumer if entry.get("base") == "consumer" else manifest.parent, entry.get("path"))
            inventory.tree(path)
            paths.append(str(path))
        repositories[kind] = paths
    for bd in hw["block_designs"]:
        for path in [bd["script"], *bd["inputs"]]:
            inventory.add(path_at(manifest.parent, path))
    for hook in definition.get("hooks", {}).get("post_project", {}).get("scripts", []):
        for path in [hook["path"], *hook.get("inputs", [])]:
            inventory.add(path_at(manifest.parent, path))
        for output in hook.get("outputs", []):
            if Path(output).is_absolute() or ".." in Path(output).parts:
                raise BuildError("invalid-request", "Hook outputs must stay under owned work/hooks")
    manifests = {str(manifest), *[c.manifest for c in selected]}
    hardware_files = {p: v for p, v in inventory.files.items() if p not in manifests}
    engine = engine_identity()
    component_ids = {}
    for component in selected:
        root = Path(component.manifest).parent
        paths = {f.path for group in component.groups for f in group.files}
        if component.kind == "ip-library":
            paths.update(p for p in inventory.files if Path(p).is_relative_to(component.definition["repository"]["path"]))
        paths.update(p for group in component.groups for directory in group.include_dirs for p in inventory.files if Path(p).is_relative_to(directory))
        packaging = component.definition.get("packaging", {})
        for p in ([packaging["script"]] if packaging.get("script") else []) + packaging.get("inputs", []):
            paths.add(str(path_at(root, p)))
        component_ids[component.name] = identity({"component": data(component), "files": {p: inventory.files[p] for p in sorted(paths)}, "dependencies": {dep: component_ids[dep] for dep in component.dependencies}, "engine": engine, "part": hw["part"]})
    hardware_identity = identity({"hardware": hw, "groups": data(groups), "components": data(selected),
                                  "hooks": definition.get("hooks", {}), "files": hardware_files, "engine": engine})
    inventory.verify()
    provenance_records = provenance([manifest, *[Path(c.manifest) for c in selected], *[Path(p) for p in repositories["boards"]]], list(inventory.files))
    if definition.get("provenance", {}).get("allow_dirty", True) is False and any(p["dirty_inputs"] for p in provenance_records):
        raise BuildError("invalid-request", "Relevant inputs are dirty or untracked and provenance.allow_dirty is false")
    return ResolvedProject(request, str(manifest), definition, selected, groups, inventory.files,
                           provenance_records, reasons,
                           hardware_identity, component_ids)


def fingerprints(resolved: ResolvedProject, tool_identity: dict) -> dict:
    version = {k: tool_identity[k] for k in ("release", "build") if k in tool_identity}
    result = {"project": identity({"inputs": resolved.project_identity, "tool": version})}
    result["xsa/no-bitstream"] = identity({"hardware": result["project"], "include_bitstream": False})
    result.update({"ip/" + c.name: identity({"inputs": resolved.component_identities[c.name], "tool": version}) for c in resolved.components if c.kind == "ip"})
    return result


def prepare(resolved: ResolvedProject, workspace: Workspace) -> dict:
    contexts = {}
    packages = {}
    for component in resolved.components:
        if component.kind == "ip":
            context = ip.prepare(component, workspace.root, resolved.definition["hardware"]["part"], resolved.component_identities[component.name])
            closure = set()
            def dependencies(name):
                for dependency in next(c for c in resolved.components if c.name == name).dependencies:
                    if dependency not in closure:
                        closure.add(dependency)
                        dependencies(dependency)
            dependencies(component.name)
            context.ip_repos = [c.definition["repository"]["path"] if c.kind == "ip-library" else packages[c.name] for c in resolved.components if c.name in closure and c.kind in {"ip", "ip-library"}]
            contexts["ip/" + component.name] = context
            packages[component.name] = context.package_dir
    contexts["project"] = project.prepare(resolved, workspace.root, packages)
    contexts["inspect"] = contexts["project"]
    if "xsa" in resolved.request.targets:
        contexts["xsa/no-bitstream"] = exports.prepare(contexts["project"])
    return contexts


def generate(workspace: Workspace, resolved: ResolvedProject, contexts: dict) -> Path:
    closure = plan.create(resolved, {}, fingerprints(resolved, {"release": "2025.2", "live": "unchecked"}))
    content = {"request.json": encoded(resolved.request), "resolved.json": encoded(resolved),
               "plan.json": encoded({"schema": 1, "operations": [{"key": o.key, "predecessors": o.predecessors} for o in closure.operations], "live_checks": closure.live_checks})}
    for operation, context in contexts.items():
        name = "ip_package_" + operation.split("/", 1)[1] if operation.startswith("ip/") else ("xsa" if operation.startswith("xsa/") else operation)
        template = "ip_package" if operation.startswith("ip/") else name
        content[name + ".tcl"] = render.render("ip" if operation.startswith("ip/") else name, context, template).encode()
        content["contexts/" + operation + ".json"] = encoded(context)
    for name, text in render.runtime().items():
        content["runtime/" + name] = text.encode()
    import hashlib
    hashes = {name: hashlib.sha256(payload).hexdigest() for name, payload in content.items()}
    generation_id = identity(hashes)
    directory = workspace.owned(workspace.root / "generated" / generation_id)
    directory.parent.mkdir(parents=True, exist_ok=True)
    if not directory.exists():
        temporary = Path(tempfile.mkdtemp(prefix=".generation-", dir=directory.parent))
        try:
            for name, payload in content.items():
                path = temporary / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(payload)
            write(temporary / "manifest.json", {"schema": 1, "files": hashes, "engine": engine_identity(), "required_tool_release": "2025.2"})
            temporary.rename(directory)
        finally:
            if temporary.exists():
                shutil.rmtree(temporary)
    verify_package(directory)
    current = resolve(resolved.request)
    if current.inventory != resolved.inventory or current.project_identity != resolved.project_identity:
        raise BuildError("stale-input", "Inputs/configuration changed during generation")
    execute.invalidate_for_resolution(workspace, resolved)
    write(workspace.root / "current.json", {"schema": 1, "generation": generation_id})
    return directory


def run(workspace: Workspace, *, command="build", **selectors) -> dict:
    with workspace.writer():
        selected = request(workspace, **selectors)
        resolved = resolve(selected)
        contexts = prepare(resolved, workspace)
        workspace.initialize(selected)
        generation = generate(workspace, resolved, contexts)
        if command == "generate":
            return {"schema": 1, "outcome": "generated", "label": workspace.label, "generation": generation.name, "path": str(generation), "native_checks": "pending"}
        tool = tools.probe(workspace.consumer)
        keys = fingerprints(resolved, tool.identity)
        previous = execute.receipts(workspace)
        build_plan = plan.create(resolved, previous, keys)
        invocation = workspace.owned(workspace.root / "invocations" / uuid.uuid4().hex)
        write(invocation / "request.json", selected)
        write(invocation / "plan.json", build_plan)
        original_engine = engine_identity()

        def verify_inputs():
            current = resolve(selected)
            if current.inventory != resolved.inventory or current.project_identity != resolved.project_identity or engine_identity() != original_engine:
                raise BuildError("stale-input", "Inputs/configuration/generator changed during the build")
            verify_package(generation)

        try:
            result = execute.build(workspace, resolved, tool, generation, build_plan, keys, previous, contexts, invocation, verify_inputs)
        except (BuildError, KeyboardInterrupt) as exc:
            result = {"schema": 1, "outcome": "interrupted" if isinstance(exc, KeyboardInterrupt) else "failed", "category": getattr(exc, "category", "interrupted"), "message": str(exc), "context": getattr(exc, "context", {})}
            # A later failed operation can discover changes to an accepted
            # predecessor. Keep history, but withdraw known-stale products.
            try:
                execute.invalidate_for_resolution(workspace, resolve(selected))
            except BuildError as invalidation:
                write(workspace.owned(workspace.root / "artifacts/manifest.json"),
                      {"schema": 1, "operations": {}, "invalidation_error": str(invalidation)})
            write(invocation / "result.json", result)
            raise
        write(invocation / "result.json", result)
        return result


def clean(workspace: Workspace) -> dict:
    """The callable mutation boundary, shared by CLI and future machine drivers."""
    with workspace.writer():
        workspace.clean()
    return {"schema": 1, "outcome": "cleaned", "label": workspace.label}
