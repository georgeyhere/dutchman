"""Generate Tcl to run synthesis and save a linked checkpoint."""

from ..shared.tcl import quote
from .paths import VivadoPaths
from .script import Script, StageScript, board_repos, open_input


def stage_synth(paths: VivadoPaths) -> StageScript:
    """Render the synth stage with its expected products."""
    project = paths.project
    step = project.step("synth")
    source = f"{__name__}.stage_synth"
    script = Script(
        paths,
        "synth",
        "Synthesise as a project run, then save a linked checkpoint for opt.",
        source,
    )
    board_repos(script, project)
    script.blank()
    open_input(
        script,
        f"open_project {quote(paths.xpr)}",
        "In a chained make hw, the project stage left the project open.",
        label="Input: project",
    )
    script.blank()
    script.section("Setup: synthesis run", source)
    script.add(
        "# Files may have changed since the project stage; refresh before synthesis.",
        "update_compile_order -fileset sources_1",
    )
    script.add("set run [get_runs synth_1]")
    for prop, value in step.args:
        script.add(f"set_property {quote('STEPS.SYNTH_DESIGN.ARGS.' + prop)} {quote(value)} $run")
    script.blank()
    script.hooks("synth.pre", step.hooks.pre)
    script.blank()
    script.section("Main command: synth_1", source)
    script.add(
        "reset_runs synth_1",
        f"launch_runs synth_1 -jobs {project.jobs}",
        "# wait_on_runs raises an error if any run fails.",
        "wait_on_runs synth_1",
        'if {[get_property PROGRESS $run] ne "100%"} {',
        '    error "synth_1 did not complete ([get_property STATUS $run]); see [get_property DIRECTORY $run]/runme.log"',
        "}",
        "# The run's own checkpoint leaves IP as black boxes; open_run links them.",
        "open_run synth_1",
    )
    script.blank()
    script.hooks("synth.post", step.hooks.post)
    script.blank()
    script.section("Products", source)
    script.add(f"file mkdir {quote(paths.stage_dir('synth'))}")
    script.add(f"write_checkpoint -force {quote(paths.checkpoint('synth'))}")
    script.blank()
    script.reports()
    script.blank()
    script.section("Close / session handoff", source)
    script.add(
        "# Always close, even in a chained make hw: opt reopens the checkpoint so",
        "# every later stage works on a checkpoint design outside the project, as",
        "# a single-stage run does. (In project mode write_hw_platform -include_bit",
        "# looks for the bitstream of the project's impl_1 run and fails.)",
        "close_project",
    )
    script.add('puts "DUTCHMAN: synth finished"')
    return script.finish(paths.xpr)
