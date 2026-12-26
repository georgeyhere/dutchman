"""Tool adapters: everything that differs between Vivado/Vitis versions lives here.

A project pins its version in [tools]. Only versions with an adapter are
qualified; any other version fails clearly before anything runs. Adding a
version means adding one small module and registering it below.
"""

import os

from ..errors import DutchmanError
from .base import CHECKPOINT_STATES, CheckpointFacts, ToolAdapter
from .v2026_2 import Adapter2026_2

ADAPTERS = {a.version: a for a in (Adapter2026_2(),)}


def adapter_for(version):
    try:
        return ADAPTERS[version]
    except KeyError:
        known = ", ".join(sorted(ADAPTERS))
        raise DutchmanError(f"Tool version '{version}' is not qualified. Qualified versions: {known}.") from None


def resolve_executable(tool, version, local, environ=None):
    """Find the executable for tool ('vivado' or 'vitis') at version.

    Order: explicit path (env, then local file), then the adapter's layout under
    the install root (env, then local file). Fails with what was tried.
    """
    adapter = adapter_for(version)
    path, origin = local.explicit(tool, version, environ)
    tried = []
    if path:
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
        raise DutchmanError(f"{tool} {version}: '{path}' (from {origin}) is not an executable file.")
    root, origin = local.root(environ)
    if root:
        candidate = adapter.executable_under(tool, root)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
        tried.append(f"{candidate} (install root from {origin})")
    env_var = f"DUTCHMAN_{tool.upper()}_{version.replace('.', '_')}"
    detail = ("\n  tried: " + "\n  tried: ".join(tried)) if tried else ""
    raise DutchmanError(
        f"Cannot find {tool} {version}.{detail}\n"
        f"Set install_root in .dutchman.local.toml, or DUTCHMAN_XILINX_ROOT, or {env_var}.")


__all__ = ["CHECKPOINT_STATES", "CheckpointFacts", "ToolAdapter", "ADAPTERS", "adapter_for", "resolve_executable"]
