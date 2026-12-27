# Dutchman stage: phys_opt
# Project: blinky  (<repo>/examples/zybo_demo/blinky/dutchman.toml)
# Physical optimisation from the placed checkpoint.
# Generator: dutchman_core.vivado.phys_opt.stage_phys_opt
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/blinky/scripts/phys_opt.tcl

################################################################################
# Setup
# Generator: dutchman_core.vivado.script.Script.__init__
################################################################################
set_param general.maxThreads 4

################################################################################
# Input: place checkpoint
# Generator: dutchman_core.vivado.script.open_input
################################################################################
# In a chained make hw, the previous stage left this design open.
if {![info exists dutchman_chain]} {
    open_checkpoint <repo>/examples/zybo_demo/build/blinky/place/place.dcp
}

################################################################################
# Hook point phys_opt.pre: no hooks declared
# Generator: dutchman_core.vivado.script.Script.hooks
################################################################################

################################################################################
# Main command: phys_opt_design
# Generator: dutchman_core.vivado.phys_opt.stage_phys_opt
################################################################################
phys_opt_design -directive Explore

################################################################################
# Hook point phys_opt.post: no hooks declared
# Generator: dutchman_core.vivado.script.Script.hooks
################################################################################

################################################################################
# Products
# Generator: dutchman_core.vivado.phys_opt.stage_phys_opt
################################################################################
file mkdir <repo>/examples/zybo_demo/build/blinky/phys_opt
write_checkpoint -force <repo>/examples/zybo_demo/build/blinky/phys_opt/phys_opt.dcp

################################################################################
# Reports
# Generator: dutchman_core.vivado.script.Script.reports
################################################################################
report_timing_summary -file <repo>/examples/zybo_demo/build/blinky/phys_opt/phys_opt_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/blinky/phys_opt/phys_opt_utilization.rpt
foreach rpt [list <repo>/examples/zybo_demo/build/blinky/phys_opt/phys_opt_timing.rpt <repo>/examples/zybo_demo/build/blinky/phys_opt/phys_opt_utilization.rpt] {
    if {![file exists $rpt]} {
        error "Required report was not written: $rpt"
    }
}
puts "DUTCHMAN: phys_opt finished"
