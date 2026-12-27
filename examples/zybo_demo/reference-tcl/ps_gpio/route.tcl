# Dutchman stage: route
# Project: ps_gpio  (<repo>/examples/zybo_demo/ps_gpio/dutchman.toml)
# Route from the placed (or phys_opt) checkpoint.
# Generator: dutchman_core.vivado.route.stage_route
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/ps_gpio/scripts/route.tcl

################################################################################
# Setup
# Generator: dutchman_core.vivado.script.Script.__init__
################################################################################
set_param general.maxThreads 8

################################################################################
# Input: place checkpoint
# Generator: dutchman_core.vivado.script.open_input
################################################################################
# In a chained make hw, the previous stage left this design open.
if {![info exists dutchman_chain]} {
    open_checkpoint <repo>/examples/zybo_demo/build/ps_gpio/place/place.dcp
}

################################################################################
# Hook point route.pre: no hooks declared
# Generator: dutchman_core.vivado.script.Script.hooks
################################################################################

################################################################################
# Main command: route_design
# Generator: dutchman_core.vivado.route.stage_route
################################################################################
route_design -directive Default

################################################################################
# Hook point route.post: no hooks declared
# Generator: dutchman_core.vivado.script.Script.hooks
################################################################################

################################################################################
# Products
# Generator: dutchman_core.vivado.route.stage_route
################################################################################
file mkdir <repo>/examples/zybo_demo/build/ps_gpio/route
write_checkpoint -force <repo>/examples/zybo_demo/build/ps_gpio/route/route.dcp

################################################################################
# Reports
# Generator: dutchman_core.vivado.script.Script.reports
################################################################################
report_timing_summary -file <repo>/examples/zybo_demo/build/ps_gpio/route/route_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/ps_gpio/route/route_utilization.rpt
report_route_status -file <repo>/examples/zybo_demo/build/ps_gpio/route/route_route_status.rpt
report_drc -file <repo>/examples/zybo_demo/build/ps_gpio/route/route_drc.rpt
foreach rpt [list <repo>/examples/zybo_demo/build/ps_gpio/route/route_timing.rpt <repo>/examples/zybo_demo/build/ps_gpio/route/route_utilization.rpt <repo>/examples/zybo_demo/build/ps_gpio/route/route_route_status.rpt <repo>/examples/zybo_demo/build/ps_gpio/route/route_drc.rpt] {
    if {![file exists $rpt]} {
        error "Required report was not written: $rpt"
    }
}
puts "DUTCHMAN: route finished"
