"""Paths for one shared Vitis platform and its standalone applications."""

import os

from ..shared.build_directory import canonical_root
from ..shared.config import Project


class VitisPaths:
    def __init__(self, build_root: str, project: Project):
        self.root = canonical_root(build_root, project.name)
        self.workspace = os.path.join(self.root, "vitis")
        self.script = os.path.join(self.root, "scripts", "build.py")
        self.log = os.path.join(self.root, "logs", "vitis.log")
        self.platform_name = f"{project.name}_platform"
        self.platform_dir = os.path.join(self.workspace, self.platform_name)
        if project.platform:
            self.domain_name = f"{project.platform.os}_{project.platform.cpu}"
            export = os.path.join(self.platform_dir, "export", self.platform_name)
            self.xpfm = os.path.join(export, f"{self.platform_name}.xpfm")
            self.bsp = os.path.join(export, "sw", self.domain_name, "lib", "libxil.a")

    def app_dir(self, name: str) -> str:
        return os.path.join(self.workspace, name)

    def elf(self, name: str) -> str:
        return os.path.join(self.app_dir(name), "build", f"{name}.elf")
