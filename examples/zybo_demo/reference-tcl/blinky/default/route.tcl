# Dutchman stage: route (attempt default)
# Project: blinky  (<repo>/examples/zybo_demo/blinky/dutchman.toml)
# Route from the placed (or phys_opt) checkpoint.
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/blinky/scripts/default/route.tcl

set_param general.maxThreads 4
# In a chained make hw, the previous stage left this design open.
if {![info exists dutchman_chain]} {
    open_checkpoint <repo>/examples/zybo_demo/build/blinky/attempts/default/phys_opt.dcp
}

# Hook point route.pre: no hooks declared

route_design

# Hook point route.post: no hooks declared

file mkdir <repo>/examples/zybo_demo/build/blinky/attempts/default
write_checkpoint -force <repo>/examples/zybo_demo/build/blinky/attempts/default/route.dcp
report_timing_summary -file <repo>/examples/zybo_demo/build/blinky/attempts/default/route_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/blinky/attempts/default/route_utilization.rpt
report_route_status -file <repo>/examples/zybo_demo/build/blinky/attempts/default/route_route_status.rpt
report_drc -file <repo>/examples/zybo_demo/build/blinky/attempts/default/route_drc.rpt
puts "DUTCHMAN: route finished"
