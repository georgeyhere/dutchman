# Dutchman stage: place
# Project: ps_gpio  (<repo>/examples/zybo_demo/ps_gpio/dutchman.toml)
# Place from the opt checkpoint.
# Generator: dutchman_core.vivado.generate.stage_checkpoint_step
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/ps_gpio/scripts/place.tcl

################################################################################
# Setup
# Generator: dutchman_core.vivado.generate._Script.__init__
################################################################################
set_param general.maxThreads 8

################################################################################
# Input: opt checkpoint
# Generator: dutchman_core.vivado.generate._open_input
################################################################################
# In a chained make hw, the previous stage left this design open.
if {![info exists dutchman_chain]} {
    open_checkpoint <repo>/examples/zybo_demo/build/ps_gpio/opt/opt.dcp
}

################################################################################
# Hook point place.pre: no hooks declared
# Generator: dutchman_core.vivado.generate._Script.hooks
################################################################################

################################################################################
# Main command: place_design
# Generator: dutchman_core.vivado.generate.stage_checkpoint_step
################################################################################
place_design -directive Default

################################################################################
# Hook point place.post: no hooks declared
# Generator: dutchman_core.vivado.generate._Script.hooks
################################################################################

################################################################################
# Products
# Generator: dutchman_core.vivado.generate.stage_checkpoint_step
################################################################################
file mkdir <repo>/examples/zybo_demo/build/ps_gpio/place
write_checkpoint -force <repo>/examples/zybo_demo/build/ps_gpio/place/place.dcp

################################################################################
# Reports
# Generator: dutchman_core.vivado.generate._Script.reports
################################################################################
report_timing_summary -file <repo>/examples/zybo_demo/build/ps_gpio/place/place_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/ps_gpio/place/place_utilization.rpt
foreach rpt [list <repo>/examples/zybo_demo/build/ps_gpio/place/place_timing.rpt <repo>/examples/zybo_demo/build/ps_gpio/place/place_utilization.rpt] {
    if {![file exists $rpt]} {
        error "Required report was not written: $rpt"
    }
}
puts "DUTCHMAN: place finished"
