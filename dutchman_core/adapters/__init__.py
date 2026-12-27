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
        raise DutchmanError(
            f"Tool version '{version}' is not qualified. Qualified versions: {known}."
        ) from None


def resolve_executable(tool: str, version: str, environ=None) -> str:
    """Validate the sourced vendor installation without launching a tool."""
    adapter = adapter_for(version)
    env = os.environ if environ is None else environ
    variable = {"vivado": "XILINX_VIVADO", "vitis": "XILINX_VITIS"}[tool]
    root = env.get(variable)
    if not root or not os.path.isabs(root):
        raise DutchmanError(
            f"Cannot find {tool} {version}. Source setup.env to set {variable} "
            "to an absolute tool directory."
        )
    executable = adapter.executable_under(tool, root)
    if not os.path.isfile(executable) or not os.access(executable, os.X_OK):
        raise DutchmanError(f"Cannot find {tool} {version} at {executable} (from {variable}).")
    return executable


__all__ = [
    "CHECKPOINT_STATES",
    "CheckpointFacts",
    "ToolAdapter",
    "ADAPTERS",
    "adapter_for",
    "resolve_executable",
]
