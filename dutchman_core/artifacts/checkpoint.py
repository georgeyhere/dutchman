"""Explicit checkpoint inputs: DCP= on one stage of one project.

check_input() validates a supplied checkpoint, read-only, before anything is
written, and returns what the stage needs plus provenance for the run record:

  * path safety: a readable regular file outside the selected project's
    workspace in the selected build root, and not a hard link to any file
    inside it, so it can never be an output, log or script the run replaces,
    truncates or removes;
  * compatibility: the [device] part and a minimum physical state per stage
    (opt/place unplaced, phys_opt/route placed, bit routed). The adapter
    reads offline metadata to reject early; facts it cannot read stay
    unknown and the stage script's native check decides. Nothing is guessed.
  * provenance: the path and content hash. The effective origin is external.
    A file shaped like a stage result inside another marked Dutchman
    workspace is recorded as a candidate Dutchman origin (build root,
    project, stage), unverified: draft 3 promotes it only with verified
    producer evidence, which the 2H1 store will provide. 2H1 persists these
    fields and may promote the candidate.

An explicit checkpoint never certifies local upstream work: a stage run from
it records no local ancestry, so aggregate builds still rebuild from the first
unverified local boundary.
"""

import hashlib
import json
import os
from dataclasses import asdict, dataclass
from typing import Optional, Tuple

from ..adapters import CHECKPOINT_STATES
from ..errors import DutchmanError
from .layout import STAGE_DIRS
from .workspace import MARKER, SCHEMA, canonical_root

# Minimum physical state each DCP= stage accepts, keyed by stage name.
MIN_STATE = {"opt": "unplaced", "place": "unplaced", "phys_opt": "placed",
             "route": "placed", "bitstream": "routed"}
# Stage results a Dutchman workspace holds as checkpoints.
_CHECKPOINT_STAGES = ("synth", "opt", "place", "phys_opt", "route")


@dataclass(frozen=True)
class Provenance:
    """Where an explicit checkpoint came from. Fields for the run record (2H1)."""
    # Effective origin. "external" until verified producer evidence promotes a
    # candidate; no evidence store exists before 2H1, so always external here.
    origin: str
    path: str                            # absolute path as supplied (normalized)
    realpath: str                        # symlinks resolved
    sha256: str
    size: int
    # A Dutchman origin detected from the workspace marker and path shape
    # alone. Kept for 2H1 to verify against producer evidence.
    candidate_origin: Optional[str] = None       # "dutchman" or None
    candidate_build_root: Optional[str] = None
    candidate_project: Optional[str] = None
    candidate_stage: Optional[str] = None
    candidate_status: Optional[str] = None       # "unverified" when a candidate exists
    # An explicit input never establishes local ancestry for upstream stages.
    certifies_local_ancestry: bool = False

    def record(self):
        """Plain dict for persistence."""
        return asdict(self)


@dataclass(frozen=True)
class CheckpointInput:
    path: str
    stage: str                           # the stage that reads it
    part: str                            # required [device] part
    min_state: str
    provenance: Provenance
    offline_part: Optional[str] = None   # from the file's metadata, if readable
    offline_state: Optional[str] = None
    unchecked: Tuple[str, ...] = ()      # facts left to the native check


def check_input(dcp, project, build_root, stage, adapter):
    """Validate DCP= for stage of project. Read-only; raises DutchmanError."""
    if stage not in MIN_STATE:
        raise DutchmanError(f"DCP= cannot replace the input of stage {stage}.")
    if stage == "phys_opt" and not project.step("phys_opt").enabled:
        raise DutchmanError(f"{project.name}: DCP= on phys_opt requires [phys_opt] enabled = "
                            "true. With phys_opt disabled, route reads the placed checkpoint: "
                            "use make route DCP=<placed.dcp>.")
    path = os.path.normpath(os.path.abspath(dcp))
    real = os.path.realpath(path)
    if not os.path.isfile(real):
        raise DutchmanError(f"DCP={dcp} is not a regular file.")
    workspace = canonical_root(build_root, project.name)
    if _inside(os.path.realpath(workspace), real) or _inside(workspace, path):
        raise DutchmanError(
            f"DCP={dcp} is inside {project.name}'s own workspace {workspace}, whose results "
            "this build root replaces. Run the stage without DCP= to use its local "
            "predecessor, or supply a checkpoint from another build root or a copy.")
    if not os.access(real, os.R_OK):
        raise DutchmanError(f"DCP={dcp} is not readable.")
    alias = _hard_link_into(real, workspace)
    if alias:
        raise DutchmanError(
            f"DCP={dcp} is the same file as {alias} inside {project.name}'s workspace (a hard "
            "link), which a run may replace or truncate. Nothing was changed. Supply an "
            "independent copy of the checkpoint.")

    min_state = MIN_STATE[stage]
    facts = adapter.checkpoint_facts(real)
    shown = "bit" if stage == "bitstream" else stage
    if not facts.is_archive:
        raise DutchmanError(f"DCP={dcp} is not a Vivado checkpoint archive."
                            + (f" ({facts.notes[0]})" if facts.notes else ""))
    problems = []
    if facts.part is not None and facts.part.lower() != project.part.lower():
        problems.append(f"it is for part {facts.part}, but [device] part is {project.part}")
    if facts.state is not None and _rank(facts.state) < _rank(min_state):
        problems.append(f"its physical state is {facts.state} ({facts.design_state}), but "
                        f"{shown} needs at least a {min_state} checkpoint")
    if problems:
        raise DutchmanError(f"{project.name}: DCP={dcp} is incompatible with {shown}: "
                            + "; ".join(problems) + ". Nothing was changed.")
    unchecked = ["part and physical state are verified natively when the stage opens the "
                 "checkpoint"]
    if facts.part is None or facts.state is None:
        unchecked.append("offline metadata incomplete: " + "; ".join(facts.notes))
    return CheckpointInput(path=path, stage=stage, part=project.part, min_state=min_state,
                           provenance=provenance(path, real),
                           offline_part=facts.part, offline_state=facts.state,
                           unchecked=tuple(unchecked))


def provenance(path, real):
    digest, size = _sha256(real)
    candidate = _dutchman_origin(real)
    if candidate:
        return Provenance("external", path, real, digest, size,
                          candidate_origin="dutchman",
                          candidate_build_root=candidate["build_root"],
                          candidate_project=candidate["project"],
                          candidate_stage=candidate["stage"],
                          candidate_status="unverified")
    return Provenance("external", path, real, digest, size)


def _hard_link_into(real, workspace):
    """A file inside workspace with real's (st_dev, st_ino), if any. Symlinks
    are not followed; an absent workspace holds nothing."""
    try:
        st = os.stat(real)
    except OSError:
        return None
    if st.st_nlink < 2 or not os.path.isdir(workspace):
        return None
    key = (st.st_dev, st.st_ino)
    for top, dirs, files in os.walk(workspace, followlinks=False):
        for name in files:
            path = os.path.join(top, name)
            try:
                lst = os.lstat(path)
            except OSError:
                continue
            if (lst.st_dev, lst.st_ino) == key:
                return path
    return None


def _rank(state):
    return CHECKPOINT_STATES.index(state)


def _inside(parent, path):
    parent = parent.rstrip(os.sep) or os.sep
    return path == parent or path.startswith(parent + os.sep)


def _sha256(path):
    h = hashlib.sha256()
    size = 0
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
            size += len(block)
    return h.hexdigest(), size


def _dutchman_origin(real):
    """Candidate build_root, project and stage when real is a stage checkpoint
    inside a marked Dutchman workspace; None otherwise. Evidence is not
    consulted, so the result is only a candidate."""
    folder, name = os.path.split(real)
    workspace, sub = os.path.split(folder)
    stage = name[:-len(".dcp")] if name.endswith(".dcp") else None
    if stage not in _CHECKPOINT_STAGES or STAGE_DIRS[stage] != sub:
        return None
    marker = os.path.join(workspace, MARKER)
    if os.path.islink(marker) or not os.path.isfile(marker):
        return None
    try:
        with open(marker, encoding="utf-8") as f:
            record = json.load(f)
    except (OSError, ValueError):
        return None
    if (not isinstance(record, dict) or record.get("tool") != "dutchman"
            or record.get("schema") != SCHEMA
            or record.get("project") != os.path.basename(workspace)):
        return None
    return {"build_root": os.path.dirname(workspace), "project": record["project"],
            "stage": stage}
