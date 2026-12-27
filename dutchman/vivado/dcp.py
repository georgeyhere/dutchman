"""Explicit checkpoint inputs: DCP= on one stage of one project.

check_input() validates a supplied checkpoint, read-only, before anything is
written, and returns what the stage needs plus provenance for the run record:

  * path safety: a readable regular file outside the selected project's
    workspace in the selected build root, and not a hard link to any file
    inside it, so it can never be an output, log or script the run replaces,
    truncates or removes;
  * compatibility: the [device] part and a minimum physical state per stage
    (opt/place unplaced, phys_opt/route placed, bit routed). Offline metadata
    can reject a checkpoint early. The stage script's native check decides
    when the offline facts are unavailable.
  * provenance: the path and content hash. The effective origin is external.
    A file shaped like a stage result inside another marked Dutchman
    workspace is recorded as a candidate Dutchman origin (build root,
    project, stage). The location alone cannot prove which run wrote the file.

An explicit checkpoint never certifies local upstream work.
"""

import hashlib
import json
import os
import re
import zipfile
from dataclasses import asdict, dataclass
from typing import Optional, Tuple

from ..shared.build_directory import MARKER, SCHEMA, canonical_root
from ..shared.config import Project
from ..shared.errors import DutchmanError
from ..shared.tcl import quote
from .paths import STAGE_DIRS

# Physical states of a design checkpoint, least to most complete.
CHECKPOINT_STATES = ("unplaced", "placed", "routed")

# report_header.designstate values observed during Vivado 2026.2 qualification
# (Datashard mem-6a339a3616324956ab08ba7b4520226f).
_DESIGN_STATES = {
    "synthesized": "unplaced",
    "optimized": "unplaced",
    "fully placed": "placed",
    "physopt postplace": "placed",
    "routed": "routed",
}
_PART = re.compile(r'<Part\b[^>]*\bName="([^"]+)"')
_MAX_MEMBER = 64 * 1024 * 1024

# Minimum physical state each DCP= stage accepts, keyed by stage name.
MIN_STATE = {
    "opt": "unplaced",
    "place": "unplaced",
    "phys_opt": "placed",
    "route": "placed",
    "bitstream": "routed",
}
# Stage results a Dutchman workspace holds as checkpoints.
_CHECKPOINT_STAGES = ("synth", "opt", "place", "phys_opt", "route")


@dataclass(frozen=True)
class Provenance:
    """The input file identity and any unverified clues about where it was built."""

    # A path inside a Dutchman workspace alone cannot establish the producer.
    origin: str
    path: str                            # absolute path as supplied (normalized)
    realpath: str                        # symlinks resolved
    sha256: str
    size: int
    # A Dutchman origin detected from the workspace marker and path shape
    # alone. Keep this separate from the verified identity of the file.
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
    stage: str  # the stage that reads it
    part: str  # required [device] part
    min_state: str
    provenance: Provenance
    offline_part: Optional[str] = None  # from the file's metadata, if readable
    offline_state: Optional[str] = None
    unchecked: Tuple[str, ...] = ()  # facts left to the native check


@dataclass(frozen=True)
class CheckpointFacts:
    """What could be read from a checkpoint file without starting the tool.

    None means unknown: the native check in the stage script decides. A fact
    is never guessed.
    """

    is_archive: bool
    part: Optional[str] = None
    state: Optional[str] = None  # one of CHECKPOINT_STATES
    design_state: Optional[str] = None  # the raw value the state came from
    notes: Tuple[str, ...] = ()


def checkpoint_facts(path: str) -> CheckpointFacts:
    """Read checkpoint metadata without launching Vivado.

    The archive metadata format is undocumented. Missing or unfamiliar facts
    stay unknown so the native check can decide.
    """
    try:
        if not zipfile.is_zipfile(path):
            return CheckpointFacts(is_archive=False)
        with zipfile.ZipFile(path) as archive:
            members = {member.filename: member for member in archive.infolist()}
            part = state = raw = None
            notes = []
            xml = members.get("dcp.xml")
            if xml is not None and xml.file_size <= _MAX_MEMBER:
                part_match = _PART.search(archive.read(xml).decode("utf-8", "replace"))
                part = part_match.group(1) if part_match else None
            if part is None:
                notes.append("no part in dcp.xml")
            reports = [name for name in members if name.endswith("_rda.json") and "/" not in name]
            if len(reports) == 1 and members[reports[0]].file_size <= _MAX_MEMBER:
                try:
                    header = json.loads(archive.read(reports[0]).decode("utf-8")).get(
                        "report_header"
                    )
                    raw = header.get("designstate") if isinstance(header, dict) else None
                except (ValueError, AttributeError, UnicodeDecodeError):
                    raw = None
            if isinstance(raw, str):
                state = _DESIGN_STATES.get(raw.strip().lower())
                if state is None:
                    notes.append(f"unrecognised design state {raw!r}")
            else:
                raw = None
                notes.append("no design state in the checkpoint metadata")
            return CheckpointFacts(True, part, state, raw, tuple(notes))
    except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
        return CheckpointFacts(is_archive=False, notes=(f"unreadable: {exc}",))


def checkpoint_guard(part: str, min_state: str) -> list[str]:
    """Render the native part and physical-state checks for an open checkpoint."""
    lines = [
        "# Explicit checkpoint check. open_checkpoint accepts a DCP",
        "# for another part without complaint, so the part is compared here.",
        f"set dcp_expected_part {quote(part)}",
        "set dcp_part [get_property PART [current_design]]",
        "if {![string equal -nocase $dcp_part $dcp_expected_part]} {",
        '    error "DCP= checkpoint is for part $dcp_part, not the \\[device\\] part '
        '$dcp_expected_part"',
        "}",
    ]
    if min_state in ("placed", "routed"):
        lines += [
            "# Check PLACED_FULLY first: ROUTED_FULLY alone can read 1 on an unplaced design.",
            "set dcp_placed [report_route_status -boolean_check PLACED_FULLY]",
            "if {!$dcp_placed} {",
            f'    error "DCP= checkpoint is not fully placed; this stage needs a '
            f'{min_state} checkpoint"',
            "}",
        ]
    if min_state == "routed":
        lines += [
            "set dcp_routed [report_route_status -boolean_check ROUTED_FULLY]",
            "if {!$dcp_routed} {",
            '    error "DCP= checkpoint is not fully routed; this stage needs a routed checkpoint"',
            "}",
        ]
    return lines


def check_input(dcp: str, project: Project, build_root: str, stage: str) -> CheckpointInput:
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
    facts = checkpoint_facts(real)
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
