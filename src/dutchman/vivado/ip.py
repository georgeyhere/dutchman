"""Prepare owned source-IP packages; native interface customization stays explicit."""

from dataclasses import dataclass, field
from pathlib import Path

from ..inputs import path_at
from ..model import Component, SourceGroup
from ..sources import validate_native_scope


@dataclass
class IpContext:
    name: str
    part: str
    top: str
    vlnv: list[str]
    project_dir: str
    package_dir: str
    groups: list[SourceGroup]
    script: str
    include_dirs: list[str]
    defines: list[str]
    ip_repos: list[str] = field(default_factory=list)


def prepare(component: Component, root: Path, part: str, package_id: str) -> IpContext:
    includes, defines = validate_native_scope(component.groups)
    settings = component.definition["ip"]
    script = component.definition.get("packaging", {}).get("script")
    return IpContext(component.name, part, settings["top"], settings["vlnv"].split(":"),
                     str(root / "work" / "ip" / component.name),
                     str(root / "artifacts" / "ip" / component.name / package_id),
                     component.groups, str(path_at(Path(component.manifest).parent, script)) if script else "", includes,
                     [f"{k}={v}" for k, v in defines.items()])
