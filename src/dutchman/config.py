"""Project definitions, structural checks, and explicit profile inheritance."""

import copy
import re
from pathlib import Path

try:
    import tomllib
except ImportError:
    import tomli as tomllib

from .model import BuildError


NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]*\Z")


def name(value: str, origin: str) -> str:
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise BuildError("invalid-request", f"Invalid name at {origin}: {value!r}")
    return value


def keys(value: dict, allowed: set[str], origin: str) -> None:
    if not isinstance(value, dict):
        raise BuildError("invalid-request", f"Expected a table at {origin}")
    unknown = value.keys() - allowed
    if unknown:
        raise BuildError("invalid-request", f"Unknown keys at {origin}: {sorted(unknown)}")


def load(path: Path) -> dict:
    try:
        value = tomllib.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise BuildError("invalid-request", f"Cannot parse {path}: {exc}") from exc
    if type(value.get("schema")) is not int or value["schema"] != 1:
        raise BuildError("invalid-request", f"{path}: schema must be 1")
    name(value.get("name"), str(path))
    return value


def merge(base: dict, override: dict) -> dict:
    result = copy.deepcopy(base)
    for key, value in override.items():
        result[key] = merge(result[key], value) if isinstance(value, dict) and isinstance(result.get(key), dict) else copy.deepcopy(value)
    return result


def discover(consumer: Path) -> dict[str, Path]:
    """Search explicit conventional roots; never descend into build/dependency trees."""
    candidates = [consumer / "dutchman.toml"]
    for directory in (consumer / "prj", consumer / "projects"):
        if directory.is_dir():
            candidates.extend(sorted(directory.glob("*/dutchman.toml")))
    found = {}
    for path in candidates:
        if not path.is_file():
            continue
        title = load(path)["name"]
        if title in found:
            raise BuildError("invalid-request", f"Duplicate project {title}: {found[title]} and {path}")
        found[title] = path.resolve()
    return found


def select_project(consumer: Path, selector: str) -> Path:
    found = discover(consumer)
    if selector in found:
        return found[selector]
    path = (consumer / selector).resolve()
    if path.is_file():
        load(path)
        return path
    raise BuildError("invalid-request", f"Unknown project {selector}; available names: {sorted(found)}; or select a manifest path")


def software(value: dict, filesets: dict) -> None:
    keys(value, {"platforms", "domains", "apps"}, "software")
    platforms, domains, apps = (value.get(k, {}) for k in ("platforms", "domains", "apps"))
    allowed_keys = {
        "platforms": {"xsa", "repositories"},
        "domains": {"platform", "cpu", "os", "libraries", "bsp_os", "settings", "repositories"},
        "apps": {"domain", "source_sets", "source_mode", "settings", "linker", "include_dirs", "libraries"},
    }
    for kind, entries in (("platforms", platforms), ("domains", domains), ("apps", apps)):
        if not isinstance(entries, dict):
            raise BuildError("invalid-request", f"software.{kind} must be a table")
        for title, entry in entries.items():
            name(title, f"software.{kind}")
            keys(entry, allowed_keys[kind], f"software.{kind}.{title}")
            if kind == "domains":
                if any(not isinstance(entry.get(k), str) or not entry[k] for k in ("platform", "cpu", "os")) or entry["platform"] not in platforms:
                    raise BuildError("invalid-request", f"Invalid platform/cpu/os in software.domains.{title}")
            if kind == "apps":
                if not isinstance(entry.get("domain"), str) or entry["domain"] not in domains:
                    raise BuildError("invalid-request", f"Unknown domain in software.apps.{title}")
                if entry.get("source_mode", "reference") not in {"reference", "copy"}:
                    raise BuildError("invalid-request", f"Invalid source mode in software.apps.{title}")
                if any(s not in filesets for s in entry.get("source_sets", [])):
                    raise BuildError("invalid-request", f"Unknown fileset in software.apps.{title}")
                linker = entry.get("linker", {})
                keys(linker, {"policy", "script", "stack", "heap"}, f"software.apps.{title}.linker")
                if linker.get("policy", "generated") not in {"source", "generated"}:
                    raise BuildError("invalid-request", "Linker policy must be source or generated")
                if (linker.get("policy", "generated") == "source") != bool(linker.get("script")):
                    raise BuildError("invalid-request", "Source linker policy requires a script; generated policy cannot supply one")


def filesets(value: dict, origin: str) -> None:
    if not isinstance(value, dict):
        raise BuildError("invalid-request", f"Expected a fileset table at {origin}")
    for title, group in value.items():
        name(title, origin)
        keys(group, {"files", "exclude", "include_dirs", "export_include_dirs", "defines", "when"}, origin + "." + title)
        if not isinstance(group.get("files", []), list):
            raise BuildError("invalid-request", f"{origin}.{title}.files must be a list")
        for entry in group.get("files", []):
            if isinstance(entry, str):
                continue
            keys(entry, {"path", "type", "library", "used_in", "properties"}, origin + "." + title)
            if not isinstance(entry.get("path"), str):
                raise BuildError("invalid-request", "File descriptors require a string path")
        for field in ("exclude", "include_dirs", "export_include_dirs"):
            if not isinstance(group.get(field, []), list) or any(not isinstance(p, str) for p in group.get(field, [])):
                raise BuildError("invalid-request", f"{origin}.{title}.{field} must be a string list")
        keys(group.get("when", {}), {"flows", "tools", "profiles"}, origin + ".when")
        for field, values in group.get("when", {}).items():
            if not isinstance(values, list) or not values or any(not isinstance(v, str) for v in values):
                raise BuildError("invalid-request", f"{origin}.when.{field} requires a nonempty string list")
            allowed = {"synthesis", "simulation"} if field == "flows" else ({"vivado", "xsim"} if field == "tools" else None)
            if allowed is not None and set(values) - allowed:
                raise BuildError("unsupported-capability", f"Unsupported source context at {origin}.when.{field}")
        definitions = group.get("defines", {})
        if not isinstance(definitions, dict) or any(not isinstance(v, str) for v in definitions.values()):
            raise BuildError("invalid-request", f"{origin}.{title}.defines requires string values")


def project(path: Path, profile: str) -> dict:
    value = load(path)
    keys(value, {"schema", "name", "description", "consumer_root", "default_apps", "toolchain", "filesets", "components", "hardware", "software", "profiles", "quality", "provenance", "hooks"}, str(path))
    profiles = value.get("profiles", {"dev": {}})
    if profile not in profiles:
        raise BuildError("invalid-request", f"Unknown profile {profile} in {path}")
    selected = profiles[profile]
    keys(selected, {"jobs", "threads", "hardware", "quality", "filesets"}, f"profiles.{profile}")
    effective = merge(value, {k: v for k, v in selected.items() if k not in {"jobs", "threads"}})
    effective["resources"] = {k: selected.get(k, 1) for k in ("jobs", "threads")}
    if any(type(v) is not int or v < 1 for v in effective["resources"].values()):
        raise BuildError("invalid-request", "jobs and threads must be positive integers")
    hw = effective.get("hardware", {})
    keys(hw, {"part", "board_part", "top", "components", "source_sets", "constraint_sets", "block_designs", "repositories", "project_properties", "parameters", "runs", "generics"}, "hardware")
    for required in ("part", "top"):
        if not isinstance(hw.get(required), str) or not hw[required]:
            raise BuildError("invalid-request", f"hardware.{required} is required")
    keys(effective.get("toolchain", {}), {"vivado", "vitis"}, "toolchain")
    if effective.get("toolchain", {}).get("vivado") != "2025.2":
        raise BuildError("unsupported-capability", "Only Vivado 2025.2 is qualified by this adapter")
    protected = {k.upper() for k in hw.get("project_properties", {})} & {"PART", "BOARD_PART", "IP_REPO_PATHS"}
    if protected:
        raise BuildError("invalid-request", f"Use typed hardware identity/repository fields instead of {sorted(protected)}")
    keys(hw.get("repositories", {}), {"boards", "ip"}, "hardware.repositories")
    for bd in hw.get("block_designs", []):
        keys(bd, {"name", "format", "script", "inputs"}, "hardware.block_designs")
        name(bd.get("name"), "block_design name")
        if bd.get("format") not in {"authored", "vivado-export"} or not bd.get("script"):
            raise BuildError("invalid-request", "BD requires name, format, script, and explicit inputs")
        if "inputs" not in bd:
            raise BuildError("invalid-request", "BD includes must be explicitly declared with inputs")
    if len(hw.get("block_designs", [])) != 1:
        raise BuildError("unsupported-capability", "This vertical slice requires exactly one declared block design")
    for phase, hook in effective.get("hooks", {}).items():
        if phase != "post_project":
            raise BuildError("unsupported-capability", f"Unsupported hook phase {phase}")
        keys(hook, {"scripts"}, f"hooks.{phase}")
        for item in hook.get("scripts", []):
            keys(item, {"path", "language", "inputs", "outputs"}, f"hooks.{phase}.scripts")
            if item.get("language") != "tcl":
                raise BuildError("unsupported-capability", "Only post_project Tcl hooks are implemented")
    software(effective.get("software", {}), effective.get("filesets", {}))
    filesets(effective.get("filesets", {}), "filesets")
    keys(effective.get("quality", {}), {"require_timing_met", "require_no_drc_errors", "critical_warning_waivers"}, "quality")
    for waiver in effective.get("quality", {}).get("critical_warning_waivers", []):
        keys(waiver, {"id", "reason"}, "quality.critical_warning_waivers")
        if not all(isinstance(waiver.get(k), str) and waiver[k].strip() for k in ("id", "reason")):
            raise BuildError("invalid-request", "Critical-warning waivers need a nonempty id and reason")
    keys(effective.get("provenance", {}), {"allow_dirty", "record_input_hashes", "record_submodules"}, "provenance")
    apps = effective.get("software", {}).get("apps", {})
    if any(app not in apps for app in effective.get("default_apps", [])):
        raise BuildError("invalid-request", "default_apps contains an unknown application")
    return effective
