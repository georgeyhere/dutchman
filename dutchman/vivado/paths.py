"""Workspace paths and required products for one Vivado build."""

import os

from ..shared.build_directory import LOCK, MARKER, canonical_root

# Folder of each stage's result. The bitstream stage is `make bit`.
STAGE_DIRS = {
    "project": "project",
    "synth": "synth",
    "opt": "opt",
    "place": "place",
    "phys_opt": "phys_opt",
    "route": "route",
    "bitstream": "bit",
}
# Label for failures in a multi-stage build.
HW = "hw"

# Reports each stage must write beside its checkpoint. A missing one fails the
# stage that produces it. Dutchman only requires the reports to exist; it sets
# no thresholds on what they say.
REPORT_KINDS = {
    "synth": ("timing", "utilization"),
    "opt": ("timing", "utilization"),
    "place": ("timing", "utilization"),
    "phys_opt": ("timing", "utilization"),
    "route": ("timing", "utilization", "route_status", "drc"),
}


def required_products(paths, stage):
    """Every file a successful `stage` must leave, as ordered (kind, path) pairs.

    The early XSA (project stage) and the bit-inclusive
    final XSA (bitstream stage) are separate products in separate folders.
    """
    project = paths.project
    if stage == "project":
        found = [("project", paths.xpr)]
        if project.block_designs:
            found.append(("early_xsa", paths.early_xsa))
        return tuple(found)
    if stage == "bitstream":
        found = [("bitstream", paths.bitstream)]
        if project.block_designs:
            found.append(("final_xsa", paths.final_xsa))
        return tuple(found)
    return (("checkpoint", paths.checkpoint(stage)),) + tuple(
        (f"report:{k}", paths.report(stage, k)) for k in REPORT_KINDS[stage]
    )


class VivadoPaths:
    def __init__(self, build_root, project):
        self.project = project
        # The same canonical location the workspace guard binds ownership to.
        self.root = canonical_root(build_root, project.name)

    def path(self, *parts):
        return os.path.join(self.root, *parts)

    @property
    def lock(self):
        return self.path(LOCK)

    @property
    def marker(self):
        return self.path(MARKER)

    @property
    def xpr(self):
        return self.path("project", f"{self.project.name}.xpr")

    @property
    def project_dir(self):
        return self.path("project")

    @property
    def early_xsa(self):
        return self.path("xsa", "early.xsa")

    def stage_dir(self, stage):
        return self.path(STAGE_DIRS[stage])

    def checkpoint(self, stage):
        return os.path.join(self.stage_dir(stage), f"{stage}.dcp")

    def report(self, stage, kind):
        return os.path.join(self.stage_dir(stage), f"{stage}_{kind}.rpt")

    @property
    def script(self) -> str:
        return self.path("scripts", "build.tcl")

    def run_logs(self, run_id):
        """Folder of one run's session logs; never shared with another run."""
        return self.path("logs", run_id)

    def session_log(self, run_id, name):
        return os.path.join(self.run_logs(run_id), f"{name}.log")

    @property
    def bitstream(self):
        return os.path.join(self.stage_dir("bitstream"), f"{self.project.top}.bit")

    @property
    def final_xsa(self):
        return os.path.join(self.stage_dir("bitstream"), f"{self.project.name}.xsa")
