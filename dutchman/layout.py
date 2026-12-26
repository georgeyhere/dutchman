"""Where everything goes inside a project's build folder.

build/<project>/
  .dutchman-workspace, .lock                        ownership marker and writer lock
                                                    (see workspace.py)
  scripts/project.tcl, synth.tcl, opt.tcl          shared stages
  scripts/<attempt>/place.tcl ... bitstream.tcl    per-attempt stages
  scripts/<attempt>/hw.tcl                          make hw in one session
  logs/<stage>.log, logs/<attempt>/<stage>.log, logs/<attempt>/hw.log
  project/<project>.xpr                             the Vivado project
  xsa/early.xsa                                     metadata-only XSA
  synth/synth.dcp, opt/opt.dcp                      shared checkpoints
  attempts/<attempt>/place.dcp ... route.dcp, <top>.bit, <project>.xsa
"""

import os
import re

from .errors import DutchmanError
from .workspace import LOCK, MARKER, canonical_root

ATTEMPT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
DEFAULT_ATTEMPT = "default"

SHARED_STAGES = ("project", "synth", "opt")
ATTEMPT_STAGES = ("place", "phys_opt", "route", "bitstream")
STAGES = SHARED_STAGES + ATTEMPT_STAGES
# The chained script for `make hw`. It covers an attempt, so it lives with the
# attempt's scripts and logs.
HW = "hw"


def check_attempt(name):
    if not ATTEMPT_RE.match(name or ""):
        raise DutchmanError(f"Attempt name '{name}' must start with a letter or digit and use "
                            "only letters, digits, '.', '_' and '-'.")
    return name


class Layout:
    def __init__(self, build_root, project, attempt=DEFAULT_ATTEMPT):
        self.project = project
        self.attempt = check_attempt(attempt)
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
        if stage in ATTEMPT_STAGES:
            return self.path("attempts", self.attempt)
        return self.path(stage) if stage != "project" else self.path("project")

    def checkpoint(self, stage):
        return os.path.join(self.stage_dir(stage), f"{stage}.dcp")

    def report(self, stage, kind):
        return os.path.join(self.stage_dir(stage), f"{stage}_{kind}.rpt")

    def script(self, stage):
        if stage in ATTEMPT_STAGES or stage == HW:
            return self.path("scripts", self.attempt, f"{stage}.tcl")
        return self.path("scripts", f"{stage}.tcl")

    def log(self, stage):
        if stage in ATTEMPT_STAGES or stage == HW:
            return self.path("logs", self.attempt, f"{stage}.log")
        return self.path("logs", f"{stage}.log")

    @property
    def bitstream(self):
        return os.path.join(self.stage_dir("bitstream"), f"{self.project.top}.bit")

    @property
    def final_xsa(self):
        return os.path.join(self.stage_dir("bitstream"), f"{self.project.name}.xsa")

    def routed_input(self):
        """Checkpoint route reads: phys_opt's when enabled, else place's."""
        if self.project.step("phys_opt").enabled:
            return self.checkpoint("phys_opt")
        return self.checkpoint("place")
