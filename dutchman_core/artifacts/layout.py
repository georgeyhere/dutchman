"""Where everything goes inside a project's build folder.

Each project keeps one active result per stage in the selected build root.
A second set of results needs a second build root (DUTCHMAN_BUILD_DIR).

build/<project>/
  .dutchman-workspace, .lock         ownership marker and writer lock (workspace.py)
  scripts/<stage>.tcl                standalone stage scripts
  scripts/dcp/<stage>.tcl            a stage run from an explicit DCP= checkpoint
  scripts/<run-id>/hw.tcl            run-specific driver for one single-session run
  scripts/<run-id>/<stage>.tcl       run-specific driver for one stage process
  logs/<run-id>/hw.log, <stage>.log  the log of each session in that run
  evidence/<stage>/result/           result records and per-run logs and reports
  project/<project>.xpr              the Vivado project
  xsa/early.xsa                      metadata-only XSA
  synth/synth.dcp                    linked design
  opt/opt.dcp
  place/place.dcp
  phys_opt/phys_opt.dcp              when enabled
  route/route.dcp                    reports alongside each checkpoint
  bit/<top>.bit, bit/<project>.xsa   bitstream and bit-inclusive handoff
"""

import os
import secrets
import time

from .workspace import LOCK, MARKER, canonical_root

STAGES = ("project", "synth", "opt", "place", "phys_opt", "route", "bitstream")
# Folder of each stage's result. The bitstream stage is `make bit`.
STAGE_DIRS = {"project": "project", "synth": "synth", "opt": "opt", "place": "place",
              "phys_opt": "phys_opt", "route": "route", "bitstream": "bit"}
# The name of the single-session driver and its log.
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


def required_products(layout, stage):
    """Every file a successful `stage` must leave, as ordered (kind, path) pairs.

    One source of truth for the stage scripts, their declared outputs and the
    chained hw script. The early XSA (project stage) and the bit-inclusive
    final XSA (bitstream stage) are separate products in separate folders.
    """
    p = layout.project
    if stage == "project":
        found = [("project", layout.xpr)]
        if p.block_designs:
            found.append(("early_xsa", layout.early_xsa))
        return tuple(found)
    if stage == "bitstream":
        found = [("bitstream", layout.bitstream)]
        if p.block_designs:
            found.append(("final_xsa", layout.final_xsa))
        return tuple(found)
    return ((("checkpoint", layout.checkpoint(stage)),)
            + tuple((f"report:{k}", layout.report(stage, k)) for k in REPORT_KINDS[stage]))


def new_run_id():
    """A readable, sortable, random identifier for one invocation's sessions."""
    return time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)



class Layout:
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

    def script(self, stage, external=False):
        """A stage's script. external: the variant that opens a DCP= checkpoint,
        kept apart so `make tcl` and the standalone scripts are not affected."""
        if external:
            return self.path("scripts", "dcp", f"{stage}.tcl")
        return self.path("scripts", f"{stage}.tcl")

    def run_scripts(self, run_id):
        """Folder of one run's drivers; never shared with another run."""
        return self.path("scripts", run_id)

    def run_logs(self, run_id):
        """Folder of one run's session logs; never shared with another run."""
        return self.path("logs", run_id)

    def driver(self, run_id, name):
        """A run-specific driver: name is "hw" (one session) or a stage."""
        return os.path.join(self.run_scripts(run_id), f"{name}.tcl")

    def session_log(self, run_id, name):
        return os.path.join(self.run_logs(run_id), f"{name}.log")

    @property
    def bitstream(self):
        return os.path.join(self.stage_dir("bitstream"), f"{self.project.top}.bit")

    @property
    def final_xsa(self):
        return os.path.join(self.stage_dir("bitstream"), f"{self.project.name}.xsa")

    def predecessor(self, stage):
        """The stage whose checkpoint this stage reads locally (route follows
        phys_opt when it is enabled, else place)."""
        if stage == "route":
            return "phys_opt" if self.project.step("phys_opt").enabled else "place"
        return {"synth": "project", "opt": "synth", "place": "opt", "phys_opt": "place",
                "bitstream": "route"}.get(stage)

    def routed_input(self):
        """Checkpoint route reads: phys_opt's when enabled, else place's."""
        return self.checkpoint(self.predecessor("route"))
