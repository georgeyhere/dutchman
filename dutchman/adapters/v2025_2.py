"""Vivado and Vitis 2025.2 (SW Build 6299465), qualified by the Phase 0 spikes."""

import os

from .base import ToolAdapter


class Adapter2025_2(ToolAdapter):
    version = "2025.2"

    def executable_under(self, tool, install_root):
        # 2025.2 installs as <root>/2025.2/<Tool>/bin/<tool>; older releases used
        # <root>/<Tool>/<version>/bin/<tool>, which is why this lives in the adapter.
        folder = {"vivado": "Vivado", "vitis": "Vitis"}[tool]
        return os.path.join(install_root, self.version, folder, "bin", tool)
