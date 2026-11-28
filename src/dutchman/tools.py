"""Explicit local tool selection and controlled vendor child environments."""

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .config import keys
from .model import BuildError

try:
    import tomllib
except ImportError:
    import tomli as tomllib


@dataclass
class Vivado:
    executable: str
    environment: dict[str, str]
    identity: dict


def configured(consumer: Path) -> tuple[str, dict]:
    path = consumer / ".dutchman.local.toml"
    config = {}
    if path.exists():
        try:
            config = tomllib.loads(path.read_text())
        except (OSError, ValueError) as exc:
            raise BuildError("invalid-request", f"Invalid local tool configuration: {exc}") from exc
    keys(config, {"tools"}, str(path))
    keys(config.get("tools", {}), {"vivado"}, "local.tools")
    tool = config.get("tools", {}).get("vivado", {})
    keys(tool, {"executable", "settings"}, "local.tools.vivado")
    environment = dict(os.environ)
    environment.pop("DISPLAY", None)
    settings = os.environ.get("DUTCHMAN_VIVADO_SETTINGS", tool.get("settings"))
    if settings:
        settings = str((consumer / settings).resolve())
        if not Path(settings).is_file():
            raise BuildError("tool-unavailable", f"Missing Vivado settings script {settings}")
        try:
            result = subprocess.run(["bash", "--noprofile", "--norc", "-c", 'set -e; source "$1" >/dev/null; env -0', "dutchman-settings", settings], env=environment, capture_output=True, timeout=30, check=True)
        except (OSError, subprocess.SubprocessError) as exc:
            raise BuildError("tool-unavailable", "Cannot activate the declared Vivado settings script") from exc
        environment = dict(item.decode().split("=", 1) for item in result.stdout.split(b"\0") if b"=" in item)
        environment.pop("DISPLAY", None)
    requested = os.environ.get("DUTCHMAN_VIVADO", tool.get("executable", "vivado"))
    executable = shutil.which(requested, path=environment.get("PATH"))
    if not executable:
        raise BuildError("tool-unavailable", "Configure tools.vivado.executable locally or set DUTCHMAN_VIVADO")
    return executable, environment


def probe(consumer: Path) -> Vivado:
    executable, environment = configured(consumer)
    try:
        result = subprocess.run([executable, "-version"], env=environment, capture_output=True, text=True, timeout=30, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise BuildError("tool-unavailable", f"Cannot probe Vivado: {exc}") from exc
    release = re.search(r"Vivado v([0-9.]+)", result.stdout, re.I)
    build = re.search(r"SW Build (\d+)", result.stdout)
    if not release or release[1] != "2025.2" or not build:
        raise BuildError("unsupported-capability", "Expected a qualified Vivado 2025.2 build")
    if build[1] != "6299465":
        raise BuildError("unsupported-capability", "This adapter is qualified on Vivado 2025.2 SW Build 6299465; qualify another build before enabling it")
    return Vivado(executable, environment, {"release": release[1], "build": build[1], "executable": str(Path(executable).resolve())})
