# Dutchman stage: opt
# Project: ps_gpio  (<repo>/examples/zybo_demo/ps_gpio/dutchman.toml)
# Optimise the netlist from the synthesis checkpoint.
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/ps_gpio/scripts/opt.tcl

set_param general.maxThreads 8
# opt always opens the synth checkpoint; synth closes its project.
open_checkpoint <repo>/examples/zybo_demo/build/ps_gpio/synth/synth.dcp

# Hook point opt.pre: no hooks declared

opt_design

# Hook point opt.post: no hooks declared

file mkdir <repo>/examples/zybo_demo/build/ps_gpio/opt
write_checkpoint -force <repo>/examples/zybo_demo/build/ps_gpio/opt/opt.dcp
report_timing_summary -file <repo>/examples/zybo_demo/build/ps_gpio/opt/opt_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/ps_gpio/opt/opt_utilization.rpt
foreach rpt [list <repo>/examples/zybo_demo/build/ps_gpio/opt/opt_timing.rpt <repo>/examples/zybo_demo/build/ps_gpio/opt/opt_utilization.rpt] {
    if {![file exists $rpt]} {
        error "Required report was not written: $rpt"
    }
}
puts "DUTCHMAN: opt finished"
