# Dutchman stage: route
# Project: blinky  (<repo>/examples/zybo_demo/blinky/dutchman.toml)
# Route from the placed (or phys_opt) checkpoint.
# Generator: dutchman_core.vivado.generate.stage_checkpoint_step
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/blinky/scripts/route.tcl

################################################################################
# Setup
# Generator: dutchman_core.vivado.generate._Script.__init__
################################################################################
set_param general.maxThreads 4

################################################################################
# Input: phys_opt checkpoint
# Generator: dutchman_core.vivado.generate._open_input
################################################################################
# In a chained make hw, the previous stage left this design open.
if {![info exists dutchman_chain]} {
    open_checkpoint <repo>/examples/zybo_demo/build/blinky/phys_opt/phys_opt.dcp
}

################################################################################
# Hook point route.pre: no hooks declared
# Generator: dutchman_core.vivado.generate._Script.hooks
################################################################################

################################################################################
# Main command: route_design
# Generator: dutchman_core.vivado.generate.stage_checkpoint_step
################################################################################
route_design

################################################################################
# Hook point route.post: no hooks declared
# Generator: dutchman_core.vivado.generate._Script.hooks
################################################################################

################################################################################
# Products
# Generator: dutchman_core.vivado.generate.stage_checkpoint_step
################################################################################
file mkdir <repo>/examples/zybo_demo/build/blinky/route
write_checkpoint -force <repo>/examples/zybo_demo/build/blinky/route/route.dcp

################################################################################
# Reports
# Generator: dutchman_core.vivado.generate._Script.reports
################################################################################
report_timing_summary -file <repo>/examples/zybo_demo/build/blinky/route/route_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/blinky/route/route_utilization.rpt
report_route_status -file <repo>/examples/zybo_demo/build/blinky/route/route_route_status.rpt
report_drc -file <repo>/examples/zybo_demo/build/blinky/route/route_drc.rpt
foreach rpt [list <repo>/examples/zybo_demo/build/blinky/route/route_timing.rpt <repo>/examples/zybo_demo/build/blinky/route/route_utilization.rpt <repo>/examples/zybo_demo/build/blinky/route/route_route_status.rpt <repo>/examples/zybo_demo/build/blinky/route/route_drc.rpt] {
    if {![file exists $rpt]} {
        error "Required report was not written: $rpt"
    }
}
puts "DUTCHMAN: route finished"
