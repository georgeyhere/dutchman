# Dutchman stage: synth
# Project: ps_gpio  (<repo>/examples/zybo_demo/ps_gpio/dutchman.toml)
# Synthesise as a project run, then save a linked checkpoint for opt.
# Generator: dutchman_core.vivado.generate.stage_synth
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/ps_gpio/scripts/synth.tcl

################################################################################
# Setup
# Generator: dutchman_core.vivado.generate._Script.__init__
################################################################################
set_param general.maxThreads 8
# Board repositories must be set before a project is created or opened.
set_param board.repoPaths [list <repo>/examples/zybo_demo/deps/vivado-boards/new/board_files]

################################################################################
# Input: project
# Generator: dutchman_core.vivado.generate._open_input
################################################################################
# In a chained make hw, the project stage left the project open.
if {![info exists dutchman_chain]} {
    open_project <repo>/examples/zybo_demo/build/ps_gpio/project/ps_gpio.xpr
}

################################################################################
# Setup: synthesis run
# Generator: dutchman_core.vivado.generate.stage_synth
################################################################################
# Files may have changed since the project stage; refresh before synthesis.
update_compile_order -fileset sources_1
set run [get_runs synth_1]

################################################################################
# Hook point synth.pre: no hooks declared
# Generator: dutchman_core.vivado.generate._Script.hooks
################################################################################

################################################################################
# Main command: synth_1
# Generator: dutchman_core.vivado.generate.stage_synth
################################################################################
reset_runs synth_1
launch_runs synth_1 -jobs 8
# wait_on_runs raises an error if any run fails.
wait_on_runs synth_1
if {[get_property PROGRESS $run] ne "100%"} {
    error "synth_1 did not complete ([get_property STATUS $run]); see [get_property DIRECTORY $run]/runme.log"
}
# The run's own checkpoint leaves IP as black boxes; open_run links them.
open_run synth_1

################################################################################
# Hook point synth.post: no hooks declared
# Generator: dutchman_core.vivado.generate._Script.hooks
################################################################################

################################################################################
# Products
# Generator: dutchman_core.vivado.generate.stage_synth
################################################################################
file mkdir <repo>/examples/zybo_demo/build/ps_gpio/synth
write_checkpoint -force <repo>/examples/zybo_demo/build/ps_gpio/synth/synth.dcp

################################################################################
# Reports
# Generator: dutchman_core.vivado.generate._Script.reports
################################################################################
report_timing_summary -file <repo>/examples/zybo_demo/build/ps_gpio/synth/synth_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/ps_gpio/synth/synth_utilization.rpt
foreach rpt [list <repo>/examples/zybo_demo/build/ps_gpio/synth/synth_timing.rpt <repo>/examples/zybo_demo/build/ps_gpio/synth/synth_utilization.rpt] {
    if {![file exists $rpt]} {
        error "Required report was not written: $rpt"
    }
}

################################################################################
# Close / session handoff
# Generator: dutchman_core.vivado.generate.stage_synth
################################################################################
# Always close, even in a chained make hw: opt reopens the checkpoint so
# every later stage works on a checkpoint design outside the project, as
# a single-stage run does. (In project mode write_hw_platform -include_bit
# looks for the bitstream of the project's impl_1 run and fails.)
close_project
puts "DUTCHMAN: synth finished"
