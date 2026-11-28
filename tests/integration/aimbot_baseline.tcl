# Independent baseline from the unchanged versioned design inputs, not the
# generated adapter. Legacy setup's path/top assumptions are not acceptance rules.
if {[llength $argv] != 3} { error "Usage: aimbot_baseline.tcl CONSUMER OUTPUT RUNTIME" }
set consumer [file normalize [lindex $argv 0]]
set output [file normalize [lindex $argv 1]]
set runtime [file normalize [lindex $argv 2]]
source [file join $runtime checks.tcl]
source [file join $runtime observations.tcl]
file mkdir $output
try {
    set_param board.repoPaths [list [file join $consumer deps boards new board_files]]
    create_project tpg_vdma [file join $output project] -part xc7z020clg400-1
    set_property BOARD_PART digilentinc.com:zybo-z7-20:part0:1.2 [current_project]
    set_property ip_repo_paths [list [file join $consumer deps ip]] [current_project]
    update_ip_catalog
    set ::origin_dir_loc [file join $output remote]
    set outcome [source [file join $consumer prj tpg_vdma bd tpg_vdma_bd.tcl]]
    if {$outcome ne "" && $outcome ne "0"} { error "Baseline exported BD failed: $outcome" }
    set bd_file [get_files -all */tpg_vdma_bd.bd]
    open_bd_design $bd_file
    validate_bd_design
    save_bd_design
    generate_target all $bd_file
    make_wrapper -top -add $bd_file
    add_files -fileset constrs_1 -norecurse [list [file join $consumer prj tpg_vdma constr tpg_vdma_pin.xdc]]
    set_property TOP tpg_vdma_bd_wrapper [get_filesets sources_1]
    update_compile_order -fileset sources_1
    dutchman::require_unstarted_runs
    dutchman::project_observation $bd_file $output
    write_hw_platform -fixed -force -file [file join $output baseline.xsa]
    close_project
} on error {message options} {
    puts stderr [dict get $options -errorinfo]
    exit 1
}
exit 0
