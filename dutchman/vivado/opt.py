"""Optimise the netlist from the synthesis checkpoint."""

from ..shared.tcl import quote
from .dcp import CheckpointInput
from .paths import VivadoPaths
from .script import Script, StageScript, open_explicit
from .stages import previous_stage


def stage_opt(paths: VivadoPaths, checkpoint: CheckpointInput | None = None) -> StageScript:
    """Render the opt stage, optionally using an explicit checkpoint."""
    stage = "opt"
    step = paths.project.step(stage)
    predecessor = previous_stage(paths.project, stage)
    input_path = checkpoint.path if checkpoint is not None else paths.checkpoint(predecessor)
    source = f"{__name__}.stage_opt"
    script = Script(
        paths,
        stage,
        "Optimise the netlist from the synthesis checkpoint.",
        source,
        external=checkpoint is not None,
    )
    script.blank()
    if checkpoint is not None:
        open_explicit(script, checkpoint)
    else:
        script.section("Input: synth checkpoint", source)
        script.add(
            "# opt always opens the synth checkpoint; synth closes its project.",
            f"open_checkpoint {quote(input_path)}",
        )
    script.blank()
    script.hooks(f"{stage}.pre", step.hooks.pre)
    script.blank()
    script.section("Main command: opt_design", source)
    directive = f" -directive {quote(step.directive)}" if step.directive else ""
    script.add(f"opt_design{directive}")
    script.blank()
    script.hooks(f"{stage}.post", step.hooks.post)
    script.blank()
    script.section("Products", source)
    script.add(f"file mkdir {quote(paths.stage_dir(stage))}")
    script.add(f"write_checkpoint -force {quote(paths.checkpoint(stage))}")
    script.blank()
    script.reports()
    script.add(f'puts "DUTCHMAN: {stage} finished"')
    return script.finish(input_path)
