# Dutchman stage: synth
# Project: blinky  (<repo>/examples/zybo_demo/blinky/dutchman.toml)
# Synthesise as a project run, then save a linked checkpoint for opt.
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/blinky/scripts/synth.tcl

set_param general.maxThreads 4
open_project <repo>/examples/zybo_demo/build/blinky/project/blinky.xpr
set run [get_runs synth_1]
set_property STEPS.SYNTH_DESIGN.ARGS.DIRECTIVE Default $run
set_property STEPS.SYNTH_DESIGN.ARGS.FLATTEN_HIERARCHY rebuilt $run

# Hook point synth.pre: no hooks declared

reset_runs synth_1
launch_runs synth_1 -jobs 4
# wait_on_runs raises an error if any run fails.
wait_on_runs synth_1
if {[get_property PROGRESS $run] ne "100%"} {
    error "synth_1 did not complete ([get_property STATUS $run]); see [get_property DIRECTORY $run]/runme.log"
}
# The run's own checkpoint leaves IP as black boxes; open_run links them.
open_run synth_1

# Hook point synth.post: no hooks declared

file mkdir <repo>/examples/zybo_demo/build/blinky/synth
write_checkpoint -force <repo>/examples/zybo_demo/build/blinky/synth/synth.dcp
report_timing_summary -file <repo>/examples/zybo_demo/build/blinky/synth/synth_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/blinky/synth/synth_utilization.rpt
close_project
puts "DUTCHMAN: synth finished"
