# Bounded qualification fixture, deliberately without configuration/planning logic.
if {[llength $argv] != 2} { error "Usage: native_project_probe.tcl CONSUMER OUTPUT" }
set consumer [file normalize [lindex $argv 0]]
set output [file normalize [lindex $argv 1]]
file mkdir $output
try {
    puts "DUTCHMAN_TOOL [version]"
    set_param board.repoPaths [list [file join $consumer deps vivado-boards new board_files]]
    create_project zybo_minimal [file join $output project] -part xc7z020clg400-1
    set_property BOARD_PART digilentinc.com:zybo-z7-20:part0:1.2 [current_project]
    source [file join $consumer prj zybo_minimal bd system.tcl]
    validate_bd_design
    save_bd_design
    set bd [get_files */system.bd]
    generate_target all $bd
    make_wrapper -top -add $bd
    add_files -fileset constrs_1 -norecurse [list [file join $consumer prj zybo_minimal constr leds.xdc]]
    set_property top system_wrapper [get_filesets sources_1]
    update_compile_order -fileset sources_1
    write_hw_platform -fixed -force -file [file join $output design.xsa]
    puts "DUTCHMAN_SYNTH_STATUS [get_property STATUS [get_runs synth_1]]"
    puts "DUTCHMAN_IMPL_STATUS [get_property STATUS [get_runs impl_1]]"
    close_project
} on error {message options} {
    puts stderr [dict get $options -errorinfo]
    exit 1
}
exit 0
