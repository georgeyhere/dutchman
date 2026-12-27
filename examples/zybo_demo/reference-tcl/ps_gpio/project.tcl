# Dutchman stage: project
# Project: ps_gpio  (<repo>/examples/zybo_demo/ps_gpio/dutchman.toml)
# Create the Vivado project, add sources, build block designs, write the early XSA.
# Generator: dutchman_core.vivado.generate.stage_project
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/ps_gpio/scripts/project.tcl

################################################################################
# Setup
# Generator: dutchman_core.vivado.generate._Script.__init__
################################################################################
set_param general.maxThreads 8
# Board repositories must be set before a project is created or opened.
set_param board.repoPaths [list <repo>/examples/zybo_demo/deps/vivado-boards/new/board_files]
create_project -force ps_gpio <repo>/examples/zybo_demo/build/ps_gpio/project -part xc7z020clg400-1
set_property board_part digilentinc.com:zybo-z7-20:part0:1.2 [current_project]
# Clear prior workspace IP copies and staged sources before hooks or
# standalone IP import so changed consumer files re-import cleanly.
file delete -force <repo>/examples/zybo_demo/build/ps_gpio/project/ps_gpio.srcs/sources_1/ip
file delete -force <repo>/examples/zybo_demo/build/ps_gpio/project/ps_gpio.gen/sources_1/ip
file delete -force <repo>/examples/zybo_demo/build/ps_gpio/project/ip_staging

################################################################################
# Hook point project.pre: no hooks declared
# Generator: dutchman_core.vivado.generate._Script.hooks
################################################################################

################################################################################
# Input sources
# Generator: dutchman_core.vivado.generate.stage_project
################################################################################
# Constraints, in the order declared
add_files -norecurse -fileset constrs_1 [list <repo>/examples/zybo_demo/common/constr/zybo_leds.xdc]

# Block design script (authored)
set bds_before [get_files -quiet -all *.bd]
set bd_result [source <repo>/examples/zybo_demo/ps_gpio/bd/system.tcl]
set new_bds {}
foreach f [get_files -quiet -all *.bd] {
    if {$f ni $bds_before} { lappend new_bds $f }
}
if {[llength $new_bds] == 0} {
    error "Block design script created no block design: <repo>/examples/zybo_demo/ps_gpio/bd/system.tcl"
}
foreach bd $new_bds {
    open_bd_design $bd
    validate_bd_design
    save_bd_design
    generate_target all [get_files $bd]
    add_files -norecurse -fileset sources_1 [make_wrapper -top -files [get_files $bd]]
}

################################################################################
# Main command: set top and compile order
# Generator: dutchman_core.vivado.generate.stage_project
################################################################################
set_property top system_wrapper [current_fileset]
update_compile_order -fileset sources_1

################################################################################
# Hook point project.post: no hooks declared
# Generator: dutchman_core.vivado.generate._Script.hooks
################################################################################

################################################################################
# Products
# Generator: dutchman_core.vivado.generate.stage_project
################################################################################
# Early metadata-only XSA: lets firmware build before synthesis.
file mkdir <repo>/examples/zybo_demo/build/ps_gpio/xsa
write_hw_platform -fixed -force -file <repo>/examples/zybo_demo/build/ps_gpio/xsa/early.xsa

################################################################################
# Close / session handoff
# Generator: dutchman_core.vivado.generate._close_for_next
################################################################################
# A chained make hw (hw.tcl) keeps the project open for the next stage.
if {![info exists dutchman_chain]} {
    close_project
}
puts "DUTCHMAN: project finished"
