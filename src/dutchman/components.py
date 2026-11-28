"""Resolve the selected reusable component closure without changing dependencies."""

from pathlib import Path
import xml.etree.ElementTree as ET

from . import config
from .inputs import Inventory, path_at
from .model import BuildError, Component
from .sources import resolve_groups


def resolve(definition: dict, root: Path, consumer: Path, overrides: dict,
            context: dict, inventory: Inventory, reasons: list) -> list[Component]:
    result: list[Component] = []
    visited: dict[Path, Component] = {}
    active = set()
    names = {}
    used = set()
    providers = {}

    def visit(path: Path, alias: str | None = None) -> Component:
        if alias in overrides:
            path = path_at(consumer, overrides[alias])
            used.add(alias)
        inventory.add(path)
        value = config.load(path)
        if value["name"] in overrides and value["name"] != alias:
            used.add(value["name"])
            replacement = path_at(consumer, overrides[value["name"]])
            if replacement != path:
                path = replacement
                inventory.add(path)
                value = config.load(path)
        if path in active:
            raise BuildError("invalid-request", f"Cyclic component dependency: {path}")
        if path in visited:
            return visited[path]
        config.keys(value, {"schema", "name", "description", "kind", "requires", "filesets", "repository", "ip", "rtl", "packaging"}, str(path))
        config.filesets(value.get("filesets", {}), str(path) + ".filesets")
        kind = value.get("kind")
        if kind not in {"rtl", "ip-library", "ip"}:
            raise BuildError("invalid-request", f"Invalid component kind at {path}")
        if value["name"] in names and names[value["name"]] != path:
            raise BuildError("invalid-request", f"Distinct components share name {value['name']}")
        names[value["name"]] = path
        active.add(path)
        if not isinstance(value.get("requires", []), list) or any(not isinstance(p, str) for p in value.get("requires", [])):
            raise BuildError("invalid-request", f"{path}: requires must be a list of component-manifest paths")
        dependencies = [visit(path_at(path.parent, p)) for p in value.get("requires", [])]
        selection = value.get("ip" if kind == "ip" else "rtl", {})
        if kind == "rtl":
            config.keys(selection, {"source_sets", "constraint_sets"}, str(path) + ".rtl")
        exports = list(dict.fromkeys(p for dep in dependencies if dep.kind == "rtl" for group in dep.groups for p in group.export_include_dirs))
        groups = resolve_groups(value, path.parent, value["name"], selection, context, inventory, reasons, exports) if kind != "ip-library" else []
        if kind in {"rtl", "ip"}:
            inherited = [group for dep in dependencies if dep.kind == "rtl" for group in dep.groups]
            groups = list({group.origin: group for group in [*inherited, *groups]}.values())
        if kind == "ip-library":
            config.keys(value.get("repository", {}), {"path"}, str(path) + ".repository")
            directory = path_at(path.parent, value.get("repository", {}).get("path"))
            inventory.tree(directory)
            value["repository"] = {"path": str(directory)}
        supplied = []
        if kind == "ip-library":
            for xml in sorted(directory.rglob("component.xml")):
                try:
                    core = ET.parse(xml).getroot()
                    vlnv = ":".join(core.findtext("{*}" + field, "") for field in ("vendor", "library", "name", "version"))
                except (OSError, ET.ParseError) as exc:
                    raise BuildError("invalid-request", f"Invalid IP library metadata: {xml}") from exc
                if any(not field for field in vlnv.split(":")):
                    raise BuildError("invalid-request", f"IP library core has incomplete VLNV: {xml}")
                supplied.append((vlnv, str(xml.resolve())))
        if kind == "ip":
            config.keys(selection, {"vlnv", "top", "source_sets", "constraint_sets"}, str(path) + ".ip")
            if len(selection.get("vlnv", "").split(":")) != 4 or not selection.get("top"):
                raise BuildError("invalid-request", f"IP needs VLNV and top: {path}")
            packaging = value.get("packaging", {})
            config.keys(packaging, {"script", "inputs"}, str(path) + ".packaging")
            for p in ([packaging["script"]] if packaging.get("script") else []) + packaging.get("inputs", []):
                inventory.add(path_at(path.parent, p))
            supplied.append((selection["vlnv"], str(path)))
        for vlnv, provider in supplied:
            if vlnv in providers and providers[vlnv] != provider:
                raise BuildError("invalid-request", f"Duplicate supplied VLNV {vlnv}: {providers[vlnv]} and {provider}")
            providers[vlnv] = provider
        component = Component(value["name"], kind, str(path), value, [d.name for d in dependencies], groups, [v for v, _ in supplied])
        active.remove(path)
        visited[path] = component
        result.append(component)
        return component

    for alias in definition["hardware"].get("components", []):
        config.name(alias, "hardware.components")
        if alias not in definition.get("components", {}):
            raise BuildError("invalid-request", f"Unknown component alias {alias}")
        entry = definition["components"][alias]
        config.keys(entry, {"manifest"}, f"components.{alias}")
        visit(path_at(root, entry.get("manifest")), alias)
    if set(overrides) - used:
        raise BuildError("invalid-request", f"Overrides do not select a component: {sorted(set(overrides) - used)}")
    vlnvs = [c.definition["ip"]["vlnv"] for c in result if c.kind == "ip"]
    if len(vlnvs) != len(set(vlnvs)):
        raise BuildError("invalid-request", "Selected components supply duplicate VLNVs")
    return result
