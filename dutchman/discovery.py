"""Find the projects under a consumer's search path and pick the ones to build."""

import glob
import os

from .config import CONFIG_NAME, load_project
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
        bases = sorted(glob.glob(pattern)) if glob.has_magic(entry) else [pattern]
        if not glob.has_magic(entry) and not os.path.exists(pattern):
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
    by_name = {}
    for p in projects:
        if p.name in by_name:
            errors.append(f"Two projects are both named '{p.name}':\n  {by_name[p.name].config_path}"
                          f"\n  {p.config_path}")
        by_name.setdefault(p.name, p)
    if errors:
        raise DutchmanError("\n".join(errors))
    return sorted(projects, key=lambda p: p.name)


def select(projects, requested, default=None):
    """Pick projects for PROJECT=<requested>: a name, 'all', or empty."""
    names = [p.name for p in projects]
    listing = "\n".join(f"  {p.name:<20} {os.path.relpath(p.config_path)}" for p in projects)
    if not projects:
        raise DutchmanError("No dutchman.toml found under the project search path.")
    requested = (requested or "").strip()
    if requested == "all":
        return list(projects)
    if not requested:
        if len(projects) == 1:
            return list(projects)
        if default:
            requested = default
        else:
            raise DutchmanError("Several projects found; choose one with PROJECT=<name> "
                                "(or PROJECT=all):\n" + listing)
    for p in projects:
        if p.name == requested:
            return [p]
    raise DutchmanError(f"No project named '{requested}'. Projects found:\n" + listing
                        + ("" if requested not in names else ""))
