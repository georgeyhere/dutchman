"""Find the projects under a consumer's search path and pick the ones to build."""

import glob
import os
from dataclasses import dataclass
from typing import TextIO

from .config import (
    CONFIG_NAME,
    load_project,
    manifest_name,
    read_manifest,
    validate_manifest_schema,
)
from .errors import ConfigError, DutchmanError

# Folders never searched: build output, VCS data, and Vivado/Vitis workspaces.
SKIP_DIRS = {".git", ".hg", ".svn", "build", "__pycache__", ".Xil", "node_modules"}


def find_configs(consumer_root, search_paths, exclude=()):
    """Return sorted absolute paths of every dutchman.toml under the search paths.

    Each search path is relative to consumer_root and may be a glob such as
    ``prj/*``. Folders in ``exclude`` (for example the Dutchman checkout itself)
    are skipped with everything below them.
    """
    consumer_root = os.path.abspath(consumer_root)
    excluded = {os.path.realpath(e) for e in exclude}
    found = set()
    for entry in search_paths or ["."]:
        pattern = os.path.join(consumer_root, entry)
        if os.path.exists(pattern):
            bases = [pattern]
        elif glob.has_magic(entry):
            bases = sorted(
                os.path.normpath(os.path.join(consumer_root, match))
                for match in glob.glob(entry, root_dir=consumer_root)
            )
        else:
            raise DutchmanError(f"Project search path not found: {entry} (under {consumer_root})")
        for base in bases:
            if os.path.isfile(base) and os.path.basename(base) == CONFIG_NAME:
                found.add(os.path.abspath(base))
                continue
            for dirpath, dirnames, filenames in os.walk(base):
                if os.path.realpath(dirpath) in excluded:
                    dirnames[:] = []
                    continue
                dirnames[:] = sorted(d for d in dirnames
                                     if d not in SKIP_DIRS and not d.startswith(".")
                                     and os.path.realpath(os.path.join(dirpath, d)) not in excluded)
                if CONFIG_NAME in filenames:
                    found.add(os.path.abspath(os.path.join(dirpath, CONFIG_NAME)))
    return sorted(found)


def load_projects(consumer_root, search_paths, exclude=()):
    """Load every project found. Problems in all configs are reported together."""
    projects, errors = [], []
    for path in find_configs(consumer_root, search_paths, exclude):
        try:
            projects.append(load_project(path))
        except ConfigError as exc:
            errors.append(str(exc))
    errors.extend(map(str, _duplicates(projects)))
    if errors:
        raise DutchmanError("\n".join(errors))
    return sorted(projects, key=lambda p: p.name)


@dataclass(frozen=True)
class ProjectInfo:
    name: str
    config_path: str


@dataclass(frozen=True)
class Discovery:
    manifests: tuple[ProjectInfo, ...]
    diagnostics: tuple[ConfigError, ...]
    unidentified: tuple[ConfigError, ...]


def discover_projects(consumer_root, search_paths, exclude=()):
    """Read manifest identities and schema without checking build dependencies."""
    manifests, diagnostics, unidentified = [], [], []
    for path in find_configs(consumer_root, search_paths, exclude):
        try:
            data = read_manifest(path)
            name = manifest_name(path, data)
        except ConfigError as exc:
            diagnostics.append(exc)
            unidentified.append(exc)
            continue
        manifests.append(ProjectInfo(name, path))
        try:
            validate_manifest_schema(path, data)
        except ConfigError as exc:
            diagnostics.append(exc)
    duplicates = _duplicates(manifests)
    return Discovery(tuple(sorted(manifests, key=lambda p: p.name)),
                     tuple(diagnostics + duplicates), tuple(unidentified))


def _duplicates(projects):
    first = {}
    errors = []
    for p in projects:
        if p.name in first:
            errors.append(ConfigError(p.config_path, [
                f"Two projects are both named '{p.name}': {first[p.name]} and {p.config_path}"
            ]))
        first.setdefault(p.name, p.config_path)
    return errors


def select_projects(
    discovery: Discovery, requested: str, default: str | None = None
) -> list[ProjectInfo]:
    """Resolve selection independently of the requested operation's inputs."""
    requested = (requested or "").strip()
    default = (default or "").strip()
    if not requested and default == "all":
        raise DutchmanError(
            "The default project must be a name; 'all' is reserved for explicit selection."
        )
    if discovery.unidentified and (requested == "all" or not discovery.manifests):
        raise DutchmanError("\n".join(map(str, discovery.unidentified)))
    return select(discovery.manifests, requested, default)


def select(projects, requested, default=None):
    """Pick projects for PROJECT=<requested>: a name, 'all', or empty."""
    projects = sorted(projects, key=lambda p: p.name)
    listing = "\n".join(f"  {p.name:<20} {os.path.relpath(p.config_path)}" for p in projects)
    if not projects:
        raise DutchmanError("No dutchman.toml found under the project search path.")
    requested = (requested or "").strip()
    if requested == "all":
        chosen = projects
    else:
        name = requested or default
        if not name and len(projects) == 1:
            return projects
        if not name:
            raise DutchmanError(
                "Several projects found; choose one with PROJECT=<name> "
                "(or PROJECT=all):\n" + listing
            )
        chosen = [p for p in projects if p.name == name]
        if not chosen:
            raise DutchmanError(f"No project named '{name}'. Projects found:\n" + listing)
    errors = _duplicates(chosen)
    if errors:
        raise DutchmanError("\n".join(map(str, errors)))
    return chosen


def list_projects(discovery: Discovery, root: str, default: str, out: TextIO) -> None:
    single = len(discovery.manifests) == 1 and not default
    for m in discovery.manifests:
        mark = "  (default)" if m.name == default or single else ""
        print(f"{m.name:<20} {os.path.relpath(m.config_path, root)}{mark}", file=out)
    if discovery.diagnostics:
        print("problems:", file=out)
        for step in discovery.diagnostics:
            for line in str(step).splitlines():
                print(f"  {line}", file=out)
    if not discovery.manifests and not discovery.diagnostics:
        print("No dutchman.toml found under the project search path.", file=out)
