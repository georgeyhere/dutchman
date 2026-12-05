"""Machine-local settings: where the tools are installed.

These come from an untracked .dutchman.local.toml in the consumer root, or
from environment variables, never from the project config:

    # .dutchman.local.toml
    [tools]
    install_root = "/tools/Xilinx"           # each adapter knows its layout below it

    [tools.vivado]
    "2026.2" = "/opt/other/Vivado/bin/vivado"  # optional explicit executable

Environment variables win over the file:
    DUTCHMAN_XILINX_ROOT          install root for every version
    DUTCHMAN_VIVADO_2026_2        explicit vivado executable for 2026.2
    DUTCHMAN_VITIS_2026_2         explicit vitis executable for 2026.2
"""

import os
from dataclasses import dataclass, field
from typing import Dict, Optional

from . import toml
from .config import _Table
from .errors import ConfigError

LOCAL_NAME = ".dutchman.local.toml"


@dataclass
class LocalSettings:
    install_root: Optional[str] = None
    executables: Dict[str, Dict[str, str]] = field(default_factory=dict)  # tool -> version -> path
    source: Optional[str] = None

    def explicit(self, tool, version, environ=None):
        environ = os.environ if environ is None else environ
        env_name = f"DUTCHMAN_{tool.upper()}_{version.replace('.', '_')}"
        if environ.get(env_name):
            return environ[env_name], env_name
        path = self.executables.get(tool, {}).get(version)
        return (path, self.source) if path else (None, None)

    def root(self, environ=None):
        environ = os.environ if environ is None else environ
        if environ.get("DUTCHMAN_XILINX_ROOT"):
            return environ["DUTCHMAN_XILINX_ROOT"], "DUTCHMAN_XILINX_ROOT"
        return self.install_root, self.source


def load_local(consumer_root):
    path = os.path.join(os.path.abspath(consumer_root), LOCAL_NAME)
    if not os.path.isfile(path):
        return LocalSettings()
    data = toml.load(path)
    problems = []
    top = _Table(data, "", problems)
    tools = top.table("tools")
    install_root = tools.string("install_root")
    executables = {}
    for tool in ("vivado", "vitis"):
        t = tools.table(tool)
        for version, value in t.data.items():
            t.used.add(version)
            if not isinstance(value, str) or not value:
                t.problem(version, "must be a path to the executable")
            else:
                executables.setdefault(tool, {})[version] = value
    tools.finish(["install_root", "vivado", "vitis"])
    top.finish(["tools"])
    if problems:
        raise ConfigError(path, problems)
    return LocalSettings(install_root=install_root, executables=executables, source=path)
