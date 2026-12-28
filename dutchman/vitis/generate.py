"""Render one self-contained Vitis recipe without loading the vendor API."""

import os
from dataclasses import dataclass
from pathlib import Path
from pprint import pformat

from ..shared.config import App, Project
from ..shared.errors import DutchmanError
from ..shared.files import hard_link_into, validate_file
from ..shared.results import SUCCESS, Result
from .paths import VitisPaths
from .template import check_workspace, platform_current, platform_settings, valid_product


@dataclass(frozen=True)
class Recipe:
    path: str
    text: str
    config: dict
    settings: str | None

    def reuse_platform(self) -> bool:
        platform = self.config["platform"]
        stamp = Path(self.config["workspace"], platform["name"], ".dutchman.json")
        settings = self.settings or platform_settings(platform)
        return platform_current(platform, stamp, settings)


def select_apps(project: Project, name: str | None) -> tuple[App, ...]:
    apps = tuple(app for app in project.apps if not name or app.name == name)
    if name and not apps:
        raise DutchmanError(f"{project.name}: unknown application '{name}'.")
    for app in apps:
        if app.name == f"{project.name}_platform":
            raise DutchmanError(f"Application {app.name} conflicts with the platform name.")
    return apps


def resolve_xsa(
    project: Project, root: str, external: str | None, result: Result | None, *, pending: bool
) -> str:
    """A local handoff must be from a successful project stage or a pending export."""
    if not external:
        if not project.block_designs:
            raise DutchmanError(f"{project.name}: no early XSA. Use FLOW=sw XSA=<file>.")
        path = os.path.join(root, "xsa", "early.xsa")
        if pending:
            return path
        if (
            not result
            or result.state != SUCCESS
            or not valid_product(path)
            or os.path.realpath(path) != path
            or result.outputs.get("early_xsa") != os.path.getsize(path)
        ):
            raise DutchmanError(
                f"{project.name}: need a current {path}. Build through project or supply XSA=<file>."
            )
        return path

    path = validate_file("XSA", external, ".xsa")
    real = os.path.realpath(path)
    if any(
        os.path.commonpath([root, candidate]) == root for candidate in (path, real)
    ) or hard_link_into(real, root):
        raise DutchmanError(f"XSA={path} must be outside this project's build directory.")
    if not os.access(path, os.R_OK) or not os.path.getsize(path):
        raise DutchmanError(f"XSA={path} must be readable and nonempty.")
    return path


def generate(
    project: Project,
    paths: VitisPaths,
    xsa: str,
    apps: tuple[App, ...],
    *,
    pending_xsa: bool = False,
) -> Recipe:
    """Append plain Python literals to the executable template."""
    if project.platform.os != "standalone":
        raise DutchmanError("Only standalone Vitis domains are supported.")
    try:
        check_workspace(Path(paths.workspace))
    except (ValueError, OSError) as exc:
        raise DutchmanError(str(exc)) from None

    #--------------------------#
    # Platform Configuration   #
    #--------------------------#

    platform = {
        "name": paths.platform_name,
        "xsa": xsa,
        "xpfm": paths.xpfm,
        "library": paths.bsp,
        "cpu": project.platform.cpu,
        "os": project.platform.os,
        "domain": paths.domain_name,
        "bsp": dict(project.platform.bsp),
    }

    #--------------------------#
    # Application Settings     #
    #--------------------------#

    applications = {}
    for app in apps:
        if app.cflags:
            raise DutchmanError(f"{app.name}: custom cflags are not supported yet.")
        applications[app.name] = {
            "sources": list(app.sources),
            "include": list(app.include),
            "elf": paths.elf(app.name),
        }

    config = {"workspace": paths.workspace, "platform": platform, "apps": applications}
    source = Path(__file__).with_name("template.py").read_text(encoding="utf-8")
    source += f"\n\nCONFIG = {pformat(config, sort_dicts=False, width=100)}\n"
    source += '\nif __name__ == "__main__":\n    build(CONFIG)\n'
    settings = None if pending_xsa else platform_settings(platform)
    return Recipe(paths.script, source, config, settings)
