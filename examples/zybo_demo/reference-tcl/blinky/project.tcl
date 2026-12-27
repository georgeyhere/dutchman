# Dutchman stage: project
# Project: blinky  (<repo>/examples/zybo_demo/blinky/dutchman.toml)
# Create the Vivado project, add sources, build block designs, write the early XSA.
# Generator: dutchman_core.vivado.generate.stage_project
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/blinky/scripts/project.tcl

################################################################################
# Setup
# Generator: dutchman_core.vivado.generate._Script.__init__
################################################################################
set_param general.maxThreads 4
create_project -force blinky <repo>/examples/zybo_demo/build/blinky/project -part xc7z020clg400-1
# Clear prior workspace IP copies and staged sources before hooks or
# standalone IP import so changed consumer files re-import cleanly.
file delete -force <repo>/examples/zybo_demo/build/blinky/project/blinky.srcs/sources_1/ip
file delete -force <repo>/examples/zybo_demo/build/blinky/project/blinky.gen/sources_1/ip
file delete -force <repo>/examples/zybo_demo/build/blinky/project/ip_staging

################################################################################
# Hook point project.pre: no hooks declared
# Generator: dutchman_core.vivado.generate._Script.hooks
################################################################################

################################################################################
# Input sources
# Generator: dutchman_core.vivado.generate.stage_project
################################################################################
# HDL sources
add_files -norecurse -fileset sources_1 [list <repo>/examples/zybo_demo/blinky/rtl/blinky.sv]
# Constraints, in the order declared
add_files -norecurse -fileset constrs_1 [list <repo>/examples/zybo_demo/blinky/constr/clock.xdc <repo>/examples/zybo_demo/common/constr/zybo_leds.xdc]

################################################################################
# Main command: set top and compile order
# Generator: dutchman_core.vivado.generate.stage_project
################################################################################
set_property top blinky [current_fileset]
update_compile_order -fileset sources_1

################################################################################
# Hook point project.post: no hooks declared
# Generator: dutchman_core.vivado.generate._Script.hooks
################################################################################

################################################################################
# Close / session handoff
# Generator: dutchman_core.vivado.generate._close_for_next
################################################################################
# A chained make hw (hw.tcl) keeps the project open for the next stage.
if {![info exists dutchman_chain]} {
    close_project
}
puts "DUTCHMAN: project finished"
