"""Physical optimisation from the placed checkpoint."""

from ..shared.tcl import quote
from .dcp import CheckpointInput
from .paths import VivadoPaths
from .script import Script, StageScript, open_explicit, open_input
from .stages import previous_stage


def stage_phys_opt(paths: VivadoPaths, checkpoint: CheckpointInput | None = None) -> StageScript:
    """Render the phys_opt stage, optionally using an explicit checkpoint."""
    stage = "phys_opt"
    step = paths.project.step(stage)
    predecessor = previous_stage(paths.project, stage)
    input_path = checkpoint.path if checkpoint is not None else paths.checkpoint(predecessor)
    source = f"{__name__}.stage_phys_opt"
    script = Script(
        paths,
        stage,
        "Physical optimisation from the placed checkpoint.",
        source,
        external=checkpoint is not None,
    )
    script.blank()
    if checkpoint is not None:
        open_explicit(script, checkpoint)
    else:
        open_input(
            script,
            f"open_checkpoint {quote(input_path)}",
            "In a chained make hw, the previous stage left this design open.",
            label=f"Input: {predecessor} checkpoint",
        )
    script.blank()
    script.hooks(f"{stage}.pre", step.hooks.pre)
    script.blank()
    script.section("Main command: phys_opt_design", source)
    directive = f" -directive {quote(step.directive)}" if step.directive else ""
    script.add(f"phys_opt_design{directive}")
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
