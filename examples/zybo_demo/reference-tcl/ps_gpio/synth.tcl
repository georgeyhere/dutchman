# Dutchman stage: synth
# Project: ps_gpio  (<repo>/examples/zybo_demo/ps_gpio/dutchman.toml)
# Synthesise as a project run, then save a linked checkpoint for opt.
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/ps_gpio/scripts/synth.tcl

set_param general.maxThreads 8
# Board repositories must be set before a project is created or opened.
set_param board.repoPaths [list <repo>/examples/zybo_demo/deps/vivado-boards/new/board_files]
open_project <repo>/examples/zybo_demo/build/ps_gpio/project/ps_gpio.xpr
set run [get_runs synth_1]

# Hook point synth.pre: no hooks declared

reset_runs synth_1
launch_runs synth_1 -jobs 8
# wait_on_runs raises an error if any run fails.
wait_on_runs synth_1
if {[get_property PROGRESS $run] ne "100%"} {
    error "synth_1 did not complete ([get_property STATUS $run]); see [get_property DIRECTORY $run]/runme.log"
}
# The run's own checkpoint leaves IP as black boxes; open_run links them.
open_run synth_1

# Hook point synth.post: no hooks declared

file mkdir <repo>/examples/zybo_demo/build/ps_gpio/synth
write_checkpoint -force <repo>/examples/zybo_demo/build/ps_gpio/synth/synth.dcp
report_timing_summary -file <repo>/examples/zybo_demo/build/ps_gpio/synth/synth_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/ps_gpio/synth/synth_utilization.rpt
close_project
puts "DUTCHMAN: synth finished"
