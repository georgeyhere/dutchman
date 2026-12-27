# Dutchman stage: place
# Project: blinky  (<repo>/examples/zybo_demo/blinky/dutchman.toml)
# Place from the opt checkpoint.
# Generator: dutchman_core.vivado.generate.stage_checkpoint_step
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/blinky/scripts/place.tcl

################################################################################
# Setup
# Generator: dutchman_core.vivado.generate._Script.__init__
################################################################################
set_param general.maxThreads 4

################################################################################
# Input: opt checkpoint
# Generator: dutchman_core.vivado.generate._open_input
################################################################################
# In a chained make hw, the previous stage left this design open.
if {![info exists dutchman_chain]} {
    open_checkpoint <repo>/examples/zybo_demo/build/blinky/opt/opt.dcp
}

################################################################################
# Hook point place.pre
# Generator: dutchman_core.vivado.generate._Script.hooks
################################################################################
source <repo>/examples/zybo_demo/blinky/timing/report_before_place.tcl

################################################################################
# Main command: place_design
# Generator: dutchman_core.vivado.generate.stage_checkpoint_step
################################################################################
place_design -directive ExtraNetDelay_high

################################################################################
# Hook point place.post: no hooks declared
# Generator: dutchman_core.vivado.generate._Script.hooks
################################################################################

################################################################################
# Products
# Generator: dutchman_core.vivado.generate.stage_checkpoint_step
################################################################################
file mkdir <repo>/examples/zybo_demo/build/blinky/place
write_checkpoint -force <repo>/examples/zybo_demo/build/blinky/place/place.dcp

################################################################################
# Reports
# Generator: dutchman_core.vivado.generate._Script.reports
################################################################################
report_timing_summary -file <repo>/examples/zybo_demo/build/blinky/place/place_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/blinky/place/place_utilization.rpt
foreach rpt [list <repo>/examples/zybo_demo/build/blinky/place/place_timing.rpt <repo>/examples/zybo_demo/build/blinky/place/place_utilization.rpt] {
    if {![file exists $rpt]} {
        error "Required report was not written: $rpt"
    }
}
puts "DUTCHMAN: place finished"
