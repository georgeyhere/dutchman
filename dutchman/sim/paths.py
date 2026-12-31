"""Paths for simulation workspaces, standalone recipes and logs."""

import os

from ..shared.build_directory import canonical_root
from ..shared.config import Project


class SimPaths:
    def __init__(self, build_root: str, project: Project):
        self.root = canonical_root(build_root, project.name)
        self.sim_dir = os.path.join(self.root, "sim")
        self.script = os.path.join(self.root, "scripts", "sim.py")
        self.log = os.path.join(self.root, "logs", "sim.log")

    def work_dir(self, sim_name: str, simulator: str, *, waves: bool = False) -> str:
        folder = f"{simulator}_waves" if waves else simulator
        return os.path.join(self.sim_dir, sim_name, folder)

    def case_dir(self, sim_name: str, test_name: str, simulator: str, seed: int) -> str:
        return os.path.join(self.sim_dir, sim_name, test_name, simulator, str(seed))
