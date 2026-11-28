"""Small data records shared by the CLI, application, and native adapters."""

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


class BuildError(Exception):
    def __init__(self, category: str, message: str, **context: Any):
        super().__init__(message)
        self.category = category
        self.context = context


@dataclass
class BuildRequest:
    consumer_root: str
    build_root: str
    label: str
    project: str
    profile: str = "dev"
    targets: list[str] = field(default_factory=lambda: ["project"])
    options: dict = field(default_factory=dict)
    component_overrides: dict[str, str] = field(default_factory=dict)
    schema: int = 1


@dataclass
class SourceFile:
    path: str
    properties: dict[str, Any]


@dataclass
class SourceGroup:
    origin: str
    owner: str
    role: str
    files: list[SourceFile]
    include_dirs: list[str]
    export_include_dirs: list[str]
    defines: dict[str, str]
    context: dict[str, str]


@dataclass
class Component:
    name: str
    kind: str
    manifest: str
    definition: dict
    dependencies: list[str]
    groups: list[SourceGroup]
    supplied_vlnvs: list[str] = field(default_factory=list)


@dataclass
class ResolvedProject:
    request: BuildRequest
    manifest: str
    definition: dict
    components: list[Component]
    groups: list[SourceGroup]
    inventory: dict[str, str]
    provenance: list[dict]
    selections: list[dict]
    project_identity: str
    component_identities: dict[str, str]


@dataclass
class Operation:
    key: str
    action: str
    reason: str
    predecessors: list[str]


@dataclass
class BuildPlan:
    operations: list[Operation]
    live_checks: list[str] = field(default_factory=lambda: ["Vivado project identity and products"])


def data(value: Any) -> Any:
    """Convert only our simple records into JSON data."""
    if hasattr(value, "__dataclass_fields__"):
        value = asdict(value)
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): data(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [data(v) for v in value]
    return value
