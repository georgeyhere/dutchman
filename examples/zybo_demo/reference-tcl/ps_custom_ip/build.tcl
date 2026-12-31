# Dutchman Vivado build
namespace eval ::dutchman { variable cfg }

#--------------------------#
# Build Configuration      #
#--------------------------#

array unset ::dutchman::cfg
set ::dutchman::cfg(stages) [list project synth opt place route bitstream]
set ::dutchman::cfg(part) xc7z020clg400-1
set ::dutchman::cfg(jobs) 4
set ::dutchman::cfg(board_repos) [list <repo>/examples/zybo_demo/deps/vivado-boards/new/board_files]
set ::dutchman::cfg(name) ps_custom_ip
set ::dutchman::cfg(project_dir) <repo>/examples/zybo_demo/build/ps_custom_ip/project
set ::dutchman::cfg(board_part) digilentinc.com:zybo-z7-20:part0:1.2
set ::dutchman::cfg(top) top
set ::dutchman::cfg(ip_repos) [list]
set ::dutchman::cfg(ip_dirs) [list <repo>/examples/zybo_demo/build/ps_custom_ip/project/ps_custom_ip.srcs/sources_1/ip <repo>/examples/zybo_demo/build/ps_custom_ip/project/ps_custom_ip.gen/sources_1/ip]
set ::dutchman::cfg(staging) <repo>/examples/zybo_demo/build/ps_custom_ip/project/ip_staging
set ::dutchman::cfg(rtl) [list <repo>/examples/zybo_demo/ps_custom_ip/rtl/common/axil_pkg.sv <repo>/examples/zybo_demo/ps_custom_ip/rtl/common/axil_connect.svh <repo>/examples/zybo_demo/ps_custom_ip/rtl/led_ctrl/led_ctrl.sv <repo>/examples/zybo_demo/ps_custom_ip/rtl/fpga_core.sv <repo>/examples/zybo_demo/ps_custom_ip/rtl/top.sv]
set ::dutchman::cfg(ip) [list]
set ::dutchman::cfg(constraints) [list <repo>/examples/zybo_demo/ps_custom_ip/constr/zybo_sws.xdc <repo>/examples/zybo_demo/common/constr/zybo_leds.xdc]
set ::dutchman::cfg(designs) [list <repo>/examples/zybo_demo/ps_custom_ip/bd/ps_soc.tcl authored]
set ::dutchman::cfg(include_dirs) [list <repo>/examples/zybo_demo/ps_custom_ip/rtl/common]
set ::dutchman::cfg(project,pre) [list]
set ::dutchman::cfg(project,post) [list]
set ::dutchman::cfg(early_xsa) <repo>/examples/zybo_demo/build/ps_custom_ip/xsa/early.xsa
set ::dutchman::cfg(synth,pre) [list]
set ::dutchman::cfg(synth,post) [list]
set ::dutchman::cfg(synth_args) [list]
set ::dutchman::cfg(synth,dir) <repo>/examples/zybo_demo/build/ps_custom_ip/synth
set ::dutchman::cfg(synth,checkpoint) <repo>/examples/zybo_demo/build/ps_custom_ip/synth/synth.dcp
set ::dutchman::cfg(synth,report:timing) <repo>/examples/zybo_demo/build/ps_custom_ip/synth/synth_timing.rpt
set ::dutchman::cfg(synth,report:utilization) <repo>/examples/zybo_demo/build/ps_custom_ip/synth/synth_utilization.rpt
set ::dutchman::cfg(opt,pre) [list]
set ::dutchman::cfg(opt,post) [list]
set ::dutchman::cfg(opt,input) <repo>/examples/zybo_demo/build/ps_custom_ip/synth/synth.dcp
set ::dutchman::cfg(opt,directive) {}
set ::dutchman::cfg(opt,dir) <repo>/examples/zybo_demo/build/ps_custom_ip/opt
set ::dutchman::cfg(opt,checkpoint) <repo>/examples/zybo_demo/build/ps_custom_ip/opt/opt.dcp
set ::dutchman::cfg(opt,report:timing) <repo>/examples/zybo_demo/build/ps_custom_ip/opt/opt_timing.rpt
set ::dutchman::cfg(opt,report:utilization) <repo>/examples/zybo_demo/build/ps_custom_ip/opt/opt_utilization.rpt
set ::dutchman::cfg(place,pre) [list]
set ::dutchman::cfg(place,post) [list]
set ::dutchman::cfg(place,directive) {}
set ::dutchman::cfg(place,dir) <repo>/examples/zybo_demo/build/ps_custom_ip/place
set ::dutchman::cfg(place,checkpoint) <repo>/examples/zybo_demo/build/ps_custom_ip/place/place.dcp
set ::dutchman::cfg(place,report:timing) <repo>/examples/zybo_demo/build/ps_custom_ip/place/place_timing.rpt
set ::dutchman::cfg(place,report:utilization) <repo>/examples/zybo_demo/build/ps_custom_ip/place/place_utilization.rpt
set ::dutchman::cfg(route,pre) [list]
set ::dutchman::cfg(route,post) [list]
set ::dutchman::cfg(route,directive) {}
set ::dutchman::cfg(route,dir) <repo>/examples/zybo_demo/build/ps_custom_ip/route
set ::dutchman::cfg(route,checkpoint) <repo>/examples/zybo_demo/build/ps_custom_ip/route/route.dcp
set ::dutchman::cfg(route,report:timing) <repo>/examples/zybo_demo/build/ps_custom_ip/route/route_timing.rpt
set ::dutchman::cfg(route,report:utilization) <repo>/examples/zybo_demo/build/ps_custom_ip/route/route_utilization.rpt
set ::dutchman::cfg(route,report:route_status) <repo>/examples/zybo_demo/build/ps_custom_ip/route/route_route_status.rpt
set ::dutchman::cfg(route,report:drc) <repo>/examples/zybo_demo/build/ps_custom_ip/route/route_drc.rpt
set ::dutchman::cfg(bitstream,pre) [list]
set ::dutchman::cfg(bitstream,post) [list]
set ::dutchman::cfg(bitstream,dir) <repo>/examples/zybo_demo/build/ps_custom_ip/bit
set ::dutchman::cfg(bitstream,bitstream) <repo>/examples/zybo_demo/build/ps_custom_ip/bit/top.bit
set ::dutchman::cfg(bitstream,final_xsa) <repo>/examples/zybo_demo/build/ps_custom_ip/bit/ps_custom_ip.xsa

#--------------------------#
# Standalone IP            #
#--------------------------#

proc ::dutchman::create_project_ip {script} {
    variable cfg
    set before [get_ips -quiet]
    if {[catch {uplevel #0 [list source $script]} result]} {
        error "Failed to create standalone IP from $script: $result"
    }

    set created {}
    foreach ip [get_ips -quiet] {
        if {$ip ni $before} { lappend created $ip }
    }
    if {[llength $created] != 1} {
        error "Expected one new IP from $script, found [llength $created]. Use a unique module name."
    }
    # Only generate products for IP in the project tree cleared on replay.
    set path [get_property IP_FILE [lindex $created 0]]
    set root [file normalize [lindex $cfg(ip_dirs) 0]]
    if {[string first "$root/" [file normalize $path]] != 0} {
        error "IP from $script must use the project IP directory. Omit -dir from create_ip."
    }
    return $path
}

proc ::dutchman::import_project_ip {src folder repos} {
    # Vivado creates .Xil beside its input. Keep that lock and the imported
    # products in the workspace, even when two sources share a filename.
    file mkdir $folder
    set copy [file join $folder [file tail $src]]
    file copy -force $src $copy
    if {[catch {import_ip -srcset sources_1 [list $copy]} imported]} {
        set note "no IP repositories configured"
        if {[llength $repos]} { set note "searched IP repositories: [join $repos {, }]" }
        error "Failed to import standalone IP $src ($note): $imported"
    }
    if {![llength $imported]} {
        error "Failed to import standalone IP into the build workspace: $src"
    }
    return $imported
}

proc ::dutchman::generate_ip {files} {
    foreach path $files {
        set ip [get_files [list $path]]
        if {![llength $ip]} {
            error "Standalone IP not found in project: $path"
        }
        generate_target all $ip
    }
}

#--------------------------#
# Block Designs            #
#--------------------------#

proc ::dutchman::create_block_design {script format repos} {
    set before [get_files -quiet -all *.bd]
    set note ""
    if {[llength $repos]} { set note " (searched IP repositories: [join $repos {, }])" }

    # Consumer scripts expect to run at global scope, as in the Vivado console.
    if {[catch {uplevel #0 [list source $script]} result options]} {
        if {$note eq ""} { return -options $options $result }
        error "Block design script failed$note: $result"
    }
    if {$format eq "exported" && [string is integer -strict $result] && $result != 0} {
        error "Block design script returned $result$note: $script"
    }

    set created 0
    foreach bd [get_files -quiet -all *.bd] {
        if {$bd in $before} { continue }
        incr created
        open_bd_design $bd
        validate_bd_design
        save_bd_design
        generate_target all [get_files $bd]
        add_files -norecurse -fileset sources_1 [make_wrapper -top -files [get_files $bd]]
    }
    if {!$created} { error "Block design script created no block design: $script" }
}

#--------------------------#
# Project Setup            #
#--------------------------#

proc ::dutchman::source_hooks {scripts} {
    foreach script $scripts {
        uplevel #0 [list source $script]
    }
}

proc ::dutchman::create_vivado_project {} {
    variable cfg
    create_project -force $cfg(name) $cfg(project_dir) -part $cfg(part)
    if {$cfg(board_part) ne ""} {
        set_property board_part $cfg(board_part) [current_project]
    }
    if {[llength $cfg(ip_repos)]} {
        set_property ip_repo_paths $cfg(ip_repos) [current_project]
        update_ip_catalog -rebuild
    }

    # Remove old imports before hooks can add IP to the new project.
    foreach folder [list {*}$cfg(ip_dirs) $cfg(staging)] {
        file delete -force $folder
    }
    source_hooks $cfg(project,pre)
    if {[llength $cfg(rtl)]} {
        add_files -norecurse -fileset sources_1 $cfg(rtl)
    }
    if {[info exists cfg(include_dirs)] && [llength $cfg(include_dirs)]} {
        set_property include_dirs $cfg(include_dirs) [current_fileset]
    }

    set ip_files {}
    set index 0
    foreach src $cfg(ip) {
        if {[string tolower [file extension $src]] eq ".tcl"} {
            lappend ip_files [create_project_ip $src]
        } else {
            set folder [file join $cfg(staging) [incr index]]
            lappend ip_files {*}[import_project_ip $src $folder $cfg(ip_repos)]
        }
    }
    if {[llength $cfg(constraints)]} {
        add_files -norecurse -fileset constrs_1 $cfg(constraints)
    }
    foreach {script format} $cfg(designs) {
        create_block_design $script $format $cfg(ip_repos)
    }
    generate_ip $ip_files

    set_property top $cfg(top) [current_fileset]
    update_compile_order -fileset sources_1
    source_hooks $cfg(project,post)
    if {[info exists cfg(early_xsa)]} {
        file mkdir [file dirname $cfg(early_xsa)]
        write_hw_platform -fixed -force -file $cfg(early_xsa)
    }
}

#--------------------------#
# Checkpoint Validation    #
#--------------------------#

proc ::dutchman::validate_dcp {expected stage} {
    set part [get_property PART [current_design]]
    if {![string equal -nocase $part $expected]} {
        error "DCP= checkpoint is for part $part, not the \[device\] part $expected"
    }
    # ROUTED_FULLY alone can read true for an unplaced design.
    if {$stage in {phys_opt route bitstream} && ![report_route_status -boolean_check PLACED_FULLY]} {
        set state [expr {$stage eq "bitstream" ? "routed" : "placed"}]
        error "DCP= checkpoint is not fully placed; this stage needs a $state checkpoint"
    }
    if {$stage eq "bitstream" && ![report_route_status -boolean_check ROUTED_FULLY]} {
        error "DCP= checkpoint is not fully routed; this stage needs a routed checkpoint"
    }
}

#--------------------------#
# Synthesis and Outputs    #
#--------------------------#

proc ::dutchman::run_synth {run jobs} {
    reset_runs synth_1
    launch_runs synth_1 -jobs $jobs
    wait_on_runs synth_1
    if {[get_property PROGRESS $run] ne "100%"} {
        error "synth_1 did not complete ([get_property STATUS $run]); see [get_property DIRECTORY $run]/runme.log"
    }
    # Open the linked design so the checkpoint includes IP.
    open_run synth_1
}

proc ::dutchman::write_outputs {stage} {
    variable cfg
    write_checkpoint -force $cfg($stage,checkpoint)
    report_timing_summary -file $cfg($stage,report:timing)
    report_utilization -file $cfg($stage,report:utilization)
    if {$stage eq "route"} {
        report_route_status -file $cfg(route,report:route_status)
        report_drc -file $cfg(route,report:drc)
    }
    foreach key [array names cfg "$stage,report:*"] {
        if {![file exists $cfg($key)]} {
            error "Required report was not written: $cfg($key)"
        }
    }
}

proc ::dutchman::write_bitstream_outputs {} {
    variable cfg
    write_bitstream -force $cfg(bitstream,bitstream)
    if {[info exists cfg(bitstream,final_xsa)]} {
        file mkdir [file dirname $cfg(bitstream,final_xsa)]
        write_hw_platform -fixed -include_bit -force -file $cfg(bitstream,final_xsa)
    }
}

#--------------------------#
# Build Flow               #
#--------------------------#

proc ::dutchman::build {} {
    variable cfg
    set id manual
    if {[info exists ::env(DUTCHMAN_RUN_ID)]} { set id $::env(DUTCHMAN_RUN_ID) }

    set_param general.maxThreads [expr {max(1, min(8, $cfg(jobs)))}]
    if {[info exists cfg(board_repos)] && [llength $cfg(board_repos)]} {
        set_param board.repoPaths $cfg(board_repos)
    }

    set first [lindex $cfg(stages) 0]
    foreach stage $cfg(stages) {
        puts "DUTCHMAN: $id $stage starting"
        if {$stage eq "project"} {
            create_vivado_project
            if {"synth" ni $cfg(stages)} { close_project }
        } else {
            if {$stage eq "synth"} {
                if {$stage eq $first} { open_project $cfg(synth,input) }
                update_compile_order -fileset sources_1
                set run [get_runs synth_1]
                foreach {key value} $cfg(synth_args) {
                    set_property STEPS.SYNTH_DESIGN.ARGS.$key $value $run
                }
            } elseif {$stage eq $first || $stage eq "opt"} {
                open_checkpoint $cfg($stage,input)
                if {$stage eq $first} { validate_dcp $cfg(part) $stage }
            }

            source_hooks $cfg($stage,pre)
            file mkdir $cfg($stage,dir)
            set options {}
            if {[info exists cfg($stage,directive)] && $cfg($stage,directive) ne ""} {
                set options [list -directive $cfg($stage,directive)]
            }
            switch -- $stage {
                synth     { run_synth $run $cfg(jobs) }
                opt       { opt_design {*}$options }
                place     { place_design {*}$options }
                phys_opt  { phys_opt_design {*}$options }
                route     { route_design {*}$options }
                bitstream { write_bitstream_outputs }
                default   { error "Unknown Vivado stage $stage" }
            }
            source_hooks $cfg($stage,post)
            if {$stage ne "bitstream"} { write_outputs $stage }
            if {$stage eq "synth"} { close_project }
        }
        puts "DUTCHMAN: $id $stage complete"
    }
}

::dutchman::build
