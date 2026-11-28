"""Ordered source selection and explicit header/definition visibility."""

import glob
from pathlib import Path

from .config import keys, name
from .inputs import Inventory, path_at
from .model import BuildError, SourceFile, SourceGroup


def resolve_groups(definition: dict, root: Path, owner: str, selection: dict,
                   context: dict, inventory: Inventory, reasons: list[dict],
                   dependency_exports: list[str] | None = None) -> list[SourceGroup]:
    groups = []
    filesets = definition.get("filesets", {})
    for role, names in (("sources", selection.get("source_sets", [])), ("constraints", selection.get("constraint_sets", []))):
        for title in names:
            name(title, "fileset")
            if title not in filesets:
                raise BuildError("invalid-request", f"{owner}: unknown fileset {title}")
            group = filesets[title]
            origin = f"{owner}@{root}:filesets.{title}"
            keys(group, {"files", "exclude", "include_dirs", "export_include_dirs", "defines", "when"}, origin)
            conditions = group.get("when", {})
            keys(conditions, {"flows", "tools", "profiles"}, origin + ".when")
            matched = True
            for plural, singular in (("flows", "flow"), ("tools", "tool"), ("profiles", "profile")):
                if plural not in conditions:
                    continue
                values = conditions[plural]
                if not isinstance(values, list) or not values or not all(isinstance(v, str) for v in values):
                    raise BuildError("invalid-request", f"{origin}.when.{plural}: expected a nonempty string list")
                if plural in {"flows", "tools"} and set(values) - ({"synthesis", "simulation"} if plural == "flows" else {"vivado", "xsim"}):
                    raise BuildError("unsupported-capability", f"Unknown source condition at {origin}")
                matched &= context[singular] in values
            reasons.append({"origin": origin, "included": matched, "conditions": conditions, "context": context})
            if not matched:
                continue
            files = []
            seen = {}
            excludes = {str(Path(p).resolve()) for pattern in group.get("exclude", []) for p in glob.glob(str(root / pattern), recursive=True)}
            descriptors = group.get("files", [])
            if not isinstance(descriptors, list):
                raise BuildError("invalid-request", f"{origin}.files must be a list")
            for descriptor in descriptors:
                descriptor = {"path": descriptor} if isinstance(descriptor, str) else descriptor
                keys(descriptor, {"path", "library", "type", "used_in", "properties"}, origin)
                pattern = descriptor.get("path")
                path_at(root, pattern)
                matches = [Path(p) for p in sorted(glob.glob(str(root / pattern), recursive=True))] if glob.has_magic(pattern) else [root / pattern]
                matches = [p.resolve() for p in matches if p.is_file() and str(p.resolve()) not in excludes]
                if not matches:
                    raise BuildError("invalid-request", f"{origin}: required input/glob has no files: {pattern}")
                properties = dict(descriptor.get("properties", {}))
                for field, native in (("library", "LIBRARY"), ("type", "FILE_TYPE"), ("used_in", "USED_IN")):
                    if field in descriptor:
                        if native in properties and properties[native] != descriptor[field]:
                            raise BuildError("invalid-request", f"Conflicting {field}/{native} at {origin}")
                        properties[native] = descriptor[field]
                for path in matches:
                    inventory.add(path)
                    if str(path) in seen and seen[str(path)] != properties:
                        raise BuildError("invalid-request", f"Conflicting metadata for {path}")
                    if str(path) not in seen:
                        files.append(SourceFile(str(path), properties))
                        seen[str(path)] = properties
            exported = [str(path_at(root, p)) for p in group.get("export_include_dirs", [])]
            includes = list(dict.fromkeys([*[str(path_at(root, p)) for p in group.get("include_dirs", [])], *exported, *(dependency_exports or [])]))
            for path in includes:
                inventory.tree(Path(path))
            defines = group.get("defines", {})
            if not isinstance(defines, dict) or any(not isinstance(v, str) for v in defines.values()):
                raise BuildError("invalid-request", f"{origin}.defines needs explicit string values")
            for macro in defines:
                if not macro.replace("_", "a").isalnum() or macro[0].isdigit():
                    raise BuildError("invalid-request", f"Invalid macro name at {origin}: {macro}")
            groups.append(SourceGroup(origin, owner, role, files, includes, exported, defines, dict(context)))
    return groups


def validate_native_scope(groups: list[SourceGroup]) -> tuple[list[str], dict]:
    """This adapter qualifies one fileset-wide context; never broaden private scope."""
    rtl = [g for g in groups if g.role == "sources" and g.files]
    if not rtl:
        return [], {}
    for group in rtl[1:]:
        if group.include_dirs != rtl[0].include_dirs or group.defines != rtl[0].defines:
            raise BuildError("unsupported-capability", f"Vivado fileset scope cannot represent differing include/define contexts: {rtl[0].origin} and {group.origin}")
    return rtl[0].include_dirs, rtl[0].defines
