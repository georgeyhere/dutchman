# Dutchman stage: phys_opt (attempt default)
# Project: blinky  (<repo>/examples/zybo_demo/blinky/dutchman.toml)
# Physical optimisation from the placed checkpoint.
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/blinky/scripts/default/phys_opt.tcl

set_param general.maxThreads 4
# In a chained make hw, the previous stage left this design open.
if {![info exists dutchman_chain]} {
    open_checkpoint <repo>/examples/zybo_demo/build/blinky/attempts/default/place.dcp
}

# Hook point phys_opt.pre: no hooks declared

phys_opt_design -directive Explore

# Hook point phys_opt.post: no hooks declared

file mkdir <repo>/examples/zybo_demo/build/blinky/attempts/default
write_checkpoint -force <repo>/examples/zybo_demo/build/blinky/attempts/default/phys_opt.dcp
report_timing_summary -file <repo>/examples/zybo_demo/build/blinky/attempts/default/phys_opt_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/blinky/attempts/default/phys_opt_utilization.rpt
puts "DUTCHMAN: phys_opt finished"
