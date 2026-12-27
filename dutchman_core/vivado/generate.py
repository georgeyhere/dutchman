"""Generate and write standalone stage scripts and run-specific Vivado drivers."""

import os

from .bitstream import stage_bitstream
from .dcp import CheckpointInput
from .opt import stage_opt
from .paths import HW, VivadoPaths
from .phys_opt import stage_phys_opt
from .place import stage_place
from .project import stage_project
from .route import stage_route
from .script import CHAIN_VAR, StageScript, _check_comment_text, _section_banner
from .stages import stages_for
from .synth import stage_synth
from .tcl import quote

_CHECKPOINT_STAGES = {
    "opt": stage_opt,
    "place": stage_place,
    "phys_opt": stage_phys_opt,
    "route": stage_route,
    "bitstream": stage_bitstream,
}


def generate(
    paths: VivadoPaths, stage: str, checkpoint: CheckpointInput | None = None
) -> StageScript:
    """Render one stage, optionally replacing its predecessor with a validated DCP= input."""
    if checkpoint is not None and (stage in ("project", "synth") or checkpoint.stage != stage):
        raise ValueError(f"an explicit checkpoint cannot feed stage {stage}")
    if stage == "project":
        return stage_project(paths)
    if stage == "synth":
        return stage_synth(paths)
    return _CHECKPOINT_STAGES[stage](paths, checkpoint)


def marker(run_id, stage, event):
    """The marker a run driver prints: event is starting or complete.

    Only the driver prints these, so a hand replay of a standalone stage script
    (which prints its own "DUTCHMAN: <stage> finished") can never pass for one.
    """
    return f"DUTCHMAN: {run_id} {stage} {event}"


def generate_driver(paths, run_id, stage_scripts, chain):
    """A run-specific driver, scripts/<run-id>/<name>.tcl, generated for one session.

    chain (single session): every given stage in one Vivado process, handing
    the open design from stage to stage; the name is hw. Otherwise exactly one
    stage, named after it. The driver sources the standalone stage scripts
    unchanged and prints a marker before and after each one: `source` returns
    only when the stage script ran to its end, so a complete marker records
    that the stage's own Tcl finished in this run. Python still checks every
    product before it accepts the stage.
    """
    project = paths.project
    if not chain and len(stage_scripts) != 1:
        raise ValueError("a per-stage driver runs exactly one stage")
    name = HW if chain else stage_scripts[0].stage
    path = paths.driver(run_id, name)
    run_id_text = _check_comment_text(run_id, "run id")
    name_text = _check_comment_text(name, "stage")
    project_name = _check_comment_text(project.name, "project name")
    config_path = _check_comment_text(project.config_path, "config path")
    lines = [
        f"# Dutchman run {run_id_text}: "
        + (
            "every selected stage in one Vivado session"
            if chain
            else f"the {name_text} stage in a fresh process"
        ),
        f"# Project: {project_name}  ({config_path})",
        f"# Generator: {__name__}.generate_driver",
        "# Generated for this run only; Dutchman reads its markers from this run's log.",
        "# To replay a stage by hand, source its standalone script instead (a replay",
        "# is diagnostic and never records a result).",
        "",
    ]
    if chain:
        lines += _section_banner("Setup", f"{__name__}.generate_driver")
        lines += [
            "# Stages keep their design open for the next stage, except that opt",
            "# opens the synth checkpoint (see synth.tcl).",
            f"set {CHAIN_VAR} 1",
            "",
        ]
    lines += _section_banner("Main command: source stage scripts", f"{__name__}.generate_driver")
    for sc in stage_scripts:
        lines += [
            f"puts {quote(marker(run_id, sc.stage, 'starting'))}",
            f"source -notrace {quote(sc.path)}",
            f"puts {quote(marker(run_id, sc.stage, 'complete'))}",
        ]
    outputs = tuple(o for sc in stage_scripts for o in sc.outputs)
    return StageScript(name, path, "\n".join(lines) + "\n", stage_scripts[0].inputs, outputs)


def generate_all(paths):
    """Every standalone stage script. Run drivers are written only when a run starts."""
    return [generate(paths, st) for st in stages_for(paths.project)]


def write_scripts(scripts):
    """Write scripts, touching only files whose text changed. Returns paths written."""
    written = []
    for sc in scripts:
        os.makedirs(os.path.dirname(sc.path), exist_ok=True)
        try:
            with open(sc.path, encoding="utf-8") as f:
                if f.read() == sc.text:
                    continue
        except FileNotFoundError:
            pass
        tmp = sc.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(sc.text)
        os.replace(tmp, sc.path)
        written.append(sc.path)
    return written
