# Stand-in for Vivado under plain tclsh: records each Vivado command with its
# arguments, one Tcl list per line, so tests can check exactly what a generated
# script would ask Vivado to do.
# Usage: tclsh fake_vivado.tcl <script> <bd_result> [<follow prefix>]
# A sourced file under <follow prefix> is really run (hw.tcl's stage scripts);
# any other sourced file (hooks, BD scripts) is only recorded.
lassign $argv script ::bd_result ::follow
set ::bd_queries 0

proc record {args} { puts stdout [list CALL {*}$args]; return "" }
foreach cmd {set_param create_project set_property update_ip_catalog add_files
             open_bd_design validate_bd_design save_bd_design generate_target
             update_compile_order write_hw_platform close_project open_project
             reset_runs launch_runs wait_on_runs open_run write_checkpoint
             report_timing_summary report_utilization report_drc
             open_checkpoint opt_design place_design phys_opt_design route_design
             write_bitstream current_fileset current_project} {
    proc $cmd args "record $cmd {*}\$args"
}
proc get_runs args { return synth_1 }
proc get_timing_paths args { return path }
# An explicit checkpoint's part and physical state come from the environment:
# FAKE_DCP_PART, FAKE_DCP_PLACED and FAKE_DCP_ROUTED (0 or 1).
proc fake_env {name default} {
    if {[info exists ::env($name)]} { return $::env($name) }
    return $default
}
proc current_design args { return design_1 }
proc get_property {name obj} {
    switch -- $name {
        PROGRESS { return 100% } SLACK { return 1.5 } PART { return [fake_env FAKE_DCP_PART x] }
        default { return x }
    }
}
proc report_route_status args {
    record report_route_status {*}$args
    set i [lsearch -exact $args -boolean_check]
    if {$i < 0} { return "" }
    switch -- [lindex $args [expr {$i + 1}]] {
        PLACED_FULLY { return [fake_env FAKE_DCP_PLACED 0] }
        ROUTED_FULLY { return [fake_env FAKE_DCP_ROUTED 0] }
    }
    return 0
}
proc make_wrapper args { record make_wrapper {*}$args; return /gen/system_wrapper.v }
# The first *.bd query (before the BD script) sees none; later ones see one.
proc get_files args {
    if {"*.bd" in $args} {
        incr ::bd_queries
        return [expr {$::bd_queries > 1 ? [list /gen/system.bd] : {}}]
    }
    return [lindex $args end]
}
rename source _real_source
rename file _real_file
proc source {args} {
    set path [lindex $args end]
    if {$::follow ne "" && [string first $::follow $path] == 0} {
        record source {*}$args
        return [uplevel #0 [list _real_source $path]]
    }
    record source $path
    return $::bd_result
}
proc file {sub args} {
    if {$sub eq "mkdir"} { record file mkdir {*}$args; return }
    uplevel 1 [list ::_real_file $sub {*}$args]
}

if {[catch {_real_source $script} msg]} {
    puts stdout [list ERROR $msg]
    exit 1
}
