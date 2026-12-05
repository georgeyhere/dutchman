# Dutchman stage: place (attempt default)
# Project: blinky  (<repo>/examples/zybo_demo/blinky/dutchman.toml)
# Place from the opt checkpoint.
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/blinky/scripts/default/place.tcl

set_param general.maxThreads 4
# In a chained make hw, the previous stage left this design open.
if {![info exists dutchman_chain]} {
    open_checkpoint <repo>/examples/zybo_demo/build/blinky/opt/opt.dcp
}

# Hook point place.pre
source <repo>/examples/zybo_demo/blinky/timing/report_before_place.tcl

place_design -directive ExtraNetDelay_high

# Hook point place.post: no hooks declared

file mkdir <repo>/examples/zybo_demo/build/blinky/attempts/default
write_checkpoint -force <repo>/examples/zybo_demo/build/blinky/attempts/default/place.dcp
report_timing_summary -file <repo>/examples/zybo_demo/build/blinky/attempts/default/place_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/blinky/attempts/default/place_utilization.rpt
puts "DUTCHMAN: place finished"
