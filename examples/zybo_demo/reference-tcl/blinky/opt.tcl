# Dutchman stage: opt
# Project: blinky  (<repo>/examples/zybo_demo/blinky/dutchman.toml)
# Optimise the netlist from the synthesis checkpoint.
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/blinky/scripts/opt.tcl

set_param general.maxThreads 4
# opt always opens the synth checkpoint; synth closes its project.
open_checkpoint <repo>/examples/zybo_demo/build/blinky/synth/synth.dcp

# Hook point opt.pre: no hooks declared

opt_design

# Hook point opt.post: no hooks declared

file mkdir <repo>/examples/zybo_demo/build/blinky/opt
write_checkpoint -force <repo>/examples/zybo_demo/build/blinky/opt/opt.dcp
report_timing_summary -file <repo>/examples/zybo_demo/build/blinky/opt/opt_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/blinky/opt/opt_utilization.rpt
foreach rpt [list <repo>/examples/zybo_demo/build/blinky/opt/opt_timing.rpt <repo>/examples/zybo_demo/build/blinky/opt/opt_utilization.rpt] {
    if {![file exists $rpt]} {
        error "Required report was not written: $rpt"
    }
}
puts "DUTCHMAN: opt finished"
