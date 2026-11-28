"""Prepare concrete project/inspection contexts without native execution."""

from dataclasses import dataclass
from pathlib import Path

from ..inputs import path_at
from ..model import ResolvedProject, SourceGroup
from ..sources import validate_native_scope


@dataclass
class ProjectContext:
    name: str
    part: str
    top: str
    project_dir: str
    project_file: str
    board_part: str
    boards: list[str]
    ip_repos: list[str]
    groups: list[SourceGroup]
    bd: dict
    project_properties: dict
    parameters: dict
    runs: dict
    generics: list[str]
    include_dirs: list[str]
    defines: list[str]
    hooks: list[dict]
    source_root: str
    profile: str
    label: str


def repositories(resolved: ResolvedProject, native_packages: dict[str, str]) -> list[str]:
    paths = list(resolved.definition["hardware"].get("repositories", {}).get("ip", []))
    for component in resolved.components:
        if component.kind == "ip-library":
            paths.append(component.definition["repository"]["path"])
        elif component.kind == "ip":
            paths.append(native_packages[component.name])
    return list(dict.fromkeys(paths))


def prepare(resolved: ResolvedProject, root: Path, packages: dict[str, str]) -> ProjectContext:
    hw = resolved.definition["hardware"]
    includes, defines = validate_native_scope(resolved.groups)
    manifest_root = Path(resolved.manifest).parent
    bd = dict(hw["block_designs"][0])
    bd["script"] = str(path_at(manifest_root, bd["script"]))
    hooks = []
    for hook in resolved.definition.get("hooks", {}).get("post_project", {}).get("scripts", []):
        hooks.append({"path": str(path_at(manifest_root, hook["path"])), "outputs": [str(root / "work" / "hooks" / output) for output in hook.get("outputs", [])]})
    directory = root / "work" / "vivado"
    return ProjectContext(
        resolved.definition["name"], hw["part"], hw["top"], str(directory),
        str(directory / (resolved.definition["name"] + ".xpr")), hw.get("board_part", ""),
        hw.get("repositories", {}).get("boards", []), repositories(resolved, packages),
        resolved.groups, bd, hw.get("project_properties", {}), hw.get("parameters", {}),
        hw.get("runs", {}), [f"{k}={int(v) if isinstance(v, bool) else v}" for k, v in hw.get("generics", {}).items()],
        includes, [f"{k}={v}" for k, v in defines.items()], hooks,
        str(manifest_root), resolved.request.profile, resolved.request.label,
    )
