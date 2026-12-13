"""Vivado and Vitis 2026.2, qualified on the-closet by the zybo_demo builds."""

import os

from .base import ToolAdapter


class Adapter2026_2(ToolAdapter):
    version = "2026.2"

    def executable_under(self, tool, install_root):
        # 2026.2 installs as <root>/2026.2/<Tool>/bin/<tool>; older releases used
        # <root>/<Tool>/<version>/bin/<tool>, which is why this lives in the adapter.
        folder = {"vivado": "Vivado", "vitis": "Vitis"}[tool]
        return os.path.join(install_root, self.version, folder, "bin", tool)
