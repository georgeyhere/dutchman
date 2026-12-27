"""Check sourced Xilinx installations without executing vendor scripts."""

import os
import sys
from collections.abc import Mapping

from ..shared.errors import DutchmanError

# Qualification is advisory. The installation must always match the project.
QUALIFIED_VERSIONS = {"2026.2"}


def warn_unqualified(tool: str, version: str) -> None:
    """Tell the user when the project selects a release outside the tested set."""
    if version not in QUALIFIED_VERSIONS:
        name = {"vivado": "Vivado", "vitis": "Vitis"}[tool]
        print(
            f"dutchman: warning: {name} {version} is not qualified with Dutchman. "
            f"Qualified versions: {', '.join(sorted(QUALIFIED_VERSIONS))}.",
            file=sys.stderr,
        )


def resolve_executable(tool: str, version: str, environ: Mapping[str, str] | None = None) -> str:
    """Return a runnable tool path only when its installation confirms the exact version."""
    env = os.environ if environ is None else environ
    variable = {"vivado": "XILINX_VIVADO", "vitis": "XILINX_VITIS"}[tool]
    root = env.get(variable)
    if not root or not os.path.isabs(root):
        raise DutchmanError(
            f"Cannot find {tool} {version}. Source setup.env to set {variable} "
            "to an absolute tool directory."
        )

    key = "XILINX_VERSION_VITIS" if tool == "vitis" else "XILINX_VERSION_DEFAULT"
    path = os.path.join(root, "data", "version.sh")
    try:
        with open(path, encoding="utf-8") as metadata:
            values = [
                line.partition("=")[2].strip() for line in metadata if line.startswith(key + "=")
            ]
    except (OSError, UnicodeError) as exc:
        raise DutchmanError(f"Cannot find {tool} {version}: {exc}") from exc
    if values != [version]:
        found = values[0] if len(values) == 1 else "unknown"
        raise DutchmanError(
            f"{tool} requires {version}, found {found} in {path}. Source setup.env again."
        )

    executable = os.path.join(root, "bin", tool)
    if not os.path.isfile(executable) or not os.access(executable, os.X_OK):
        raise DutchmanError(f"Cannot find {tool} {version} at {executable} (from {variable}).")
    return executable
