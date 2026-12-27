"""Generate Tcl to write the bitstream and bit-inclusive handoff."""

from ..shared.tcl import quote
from .dcp import CheckpointInput
from .paths import VivadoPaths
from .script import Script, StageScript, open_explicit, open_input


def stage_bitstream(paths: VivadoPaths, checkpoint: CheckpointInput | None = None) -> StageScript:
    """Render the bitstream stage with its expected products."""
    project = paths.project
    hooks = project.bitstream_hooks
    source = f"{__name__}.stage_bitstream"
    script = Script(
        paths,
        "bitstream",
        "Write the bitstream and final XSA from the routed checkpoint.",
        source,
        external=checkpoint is not None,
    )
    input_path = paths.checkpoint("route")
    script.blank()
    if checkpoint is not None:
        input_path = checkpoint.path
        open_explicit(script, checkpoint)
    else:
        open_input(
            script,
            f"open_checkpoint {quote(input_path)}",
            "In a chained make hw, route left the routed design open.",
            label="Input: route checkpoint",
        )
    script.blank()
    script.hooks("bitstream.pre", hooks.pre)
    script.blank()
    script.section("Main command and products", source)
    script.add(
        "# Negative slack alone does not block bitstream generation; Vivado",
        "# enforces fatal DRCs during write_bitstream.",
    )
    script.blank()
    script.add(f"write_bitstream -force {quote(paths.bitstream)}")
    if project.block_designs:
        script.add(
            "# The XSA carries its own copy of the bitstream (written again by this command).",
            f"write_hw_platform -fixed -include_bit -force -file {quote(paths.final_xsa)}",
        )
    script.blank()
    script.hooks("bitstream.post", hooks.post)
    script.add('puts "DUTCHMAN: bitstream finished"')
    return script.finish(input_path)
