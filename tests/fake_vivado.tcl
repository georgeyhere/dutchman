# Stand-in for Vivado under plain tclsh: records each Vivado command with its
# arguments, one Tcl list per line, so tests can check exactly what a generated
# script would ask Vivado to do.
#
# Usage: tclsh fake_vivado.tcl <script> <bd_result> [<follow prefix>]
#
# In default mode (used by test_generate.py), a sourced file under
# <follow prefix> is really run in the caller's scope. Any other sourced
# file (hooks, BD scripts) is only recorded and returns <bd_result>.
#
# When FAKE_VIVADO_REPLAY=1 is set in the environment, project-stage commands
# operate on the temporary build workspace on disk: scanning ip_repo_paths for
# component.xml VLNVs (read-only), copying standalone .xci/.xcix files on
# import_ip (enforcing Vivado's no-force rule; a .xcix import leaves a .Xil
# lock folder beside the imported file, and the .xpr records an ImportPath),
# sourcing real BD scripts,
# checking catalog lookup and validation, writing output products, wrapper,
# project .xpr and early XSA.
lassign $argv script ::bd_result ::follow
set ::bd_queries 0
set ::replay [expr {[info exists ::env(FAKE_VIVADO_REPLAY)] && $::env(FAKE_VIVADO_REPLAY) eq "1"}]

set ::proj_name ""
set ::proj_dir ""
set ::project_files {}
set ::bd_files {}
set ::catalog {}
set ::current_bd ""
array set ::props {ip_repo_paths {}}
array set ::bd_invalid {}

proc record {args} { puts stdout [list CALL {*}$args]; return "" }

rename source _real_source
rename file _real_file

proc _is_inside {parent child} {
    if {$parent eq ""} { return 0 }
    set p [string trimright [_real_file normalize $parent] /]
    set c [_real_file normalize $child]
    return [expr {$c eq $p || [string first "$p/" $c] == 0}]
}

proc _write_text {path content} {
    _real_file mkdir [_real_file dirname $path]
    set fh [open $path w]
    puts -nonewline $fh $content
    close $fh
}

proc _read_binary {path} {
    set fh [open $path r]
    fconfigure $fh -translation binary
    set data [read $fh]
    close $fh
    return $data
}

proc _extract_vlnv {path} {
    set data [_read_binary $path]
    if {[regexp {VLNV=([A-Za-z0-9_.-]+:[A-Za-z0-9_.-]+:[A-Za-z0-9_.-]+:[A-Za-z0-9_.-]+)} $data -> vlnv]} {
        return $vlnv
    }
    if {[regexp {<(?:spirit|ipxact):vendor>([^<]+)</(?:spirit|ipxact):vendor>} $data -> v]
        && [regexp {<(?:spirit|ipxact):library>([^<]+)</(?:spirit|ipxact):library>} $data -> l]
        && [regexp {<(?:spirit|ipxact):name>([^<]+)</(?:spirit|ipxact):name>} $data -> n]
        && [regexp {<(?:spirit|ipxact):version>([^<]+)</(?:spirit|ipxact):version>} $data -> ver]} {
        return "$v:$l:$n:$ver"
    }
    return ""
}

proc _scan_ip_repo {dir} {
    set found {}
    foreach entry [lsort [glob -nocomplain -directory $dir *]] {
        if {[_real_file isdirectory $entry]} {
            lappend found {*}[_scan_ip_repo $entry]
        } elseif {[_real_file tail $entry] eq "component.xml"} {
            set vlnv [_extract_vlnv $entry]
            if {$vlnv ne ""} {
                lappend found $vlnv
            }
        }
    }
    return $found
}

proc _catalog_has {vlnv} {
    if {[string match "xilinx.com:*" $vlnv]} { return 1 }
    return [expr {$vlnv in $::catalog}]
}

foreach cmd {set_param update_compile_order close_project open_project
             reset_runs launch_runs wait_on_runs open_run write_checkpoint
             open_checkpoint opt_design place_design phys_opt_design route_design
             write_bitstream current_fileset current_project} {
    proc $cmd args "record $cmd {*}\$args"
}

# Report commands record themselves and write their -file, as the real ones do.
foreach cmd {report_timing_summary report_utilization report_drc} {
    proc $cmd args "
        record $cmd {*}\$args
        set i \[lsearch -exact \$args -file\]
        if {\$i >= 0 && ![info exists ::env(FAKE_SKIP_$cmd)]} { _write_text \[lindex \$args \[expr {\$i + 1}\]\] report }
        return {}
    "
}

proc create_project {args} {
    record create_project {*}$args
    if {!$::replay} { return "" }
    set pos {}
    set i 0
    while {$i < [llength $args]} {
        set a [lindex $args $i]
        if {$a eq "-force"} {
            incr i
        } elseif {$a eq "-part"} {
            incr i 2
        } else {
            lappend pos $a
            incr i
        }
    }
    array unset ::ip_files
    array set ::ip_files {}
    set ::proj_name [lindex $pos 0]
    set ::proj_dir [lindex $pos 1]
    set ::project_files {}
    set ::bd_files {}
    set ::catalog {}
    set ::current_bd ""
    array unset ::bd_invalid
    array set ::bd_invalid {}
    set ::props(ip_repo_paths) {}
    _write_text [_real_file join $::proj_dir "$::proj_name.xpr"] "project=$::proj_name\n"
    return ""
}

proc set_property {args} {
    record set_property {*}$args
    if {!$::replay} { return "" }
    if {[lindex $args 0] eq "-dict"} {
        set pairs [lindex $args 1]
        set obj [lindex $args 2]
        foreach {k v} $pairs {
            set ::props($k) $v
            if {$k eq "CONFIG.INVALID" && $obj ne ""} {
                set ::bd_invalid($obj) $v
            }
        }
        return ""
    }
    if {[llength $args] >= 3} {
        set name [lindex $args 0]
        set val [lindex $args 1]
        set obj [lindex $args 2]
        set ::props($name) $val
        if {$name eq "CONFIG.INVALID" && $obj ne ""} {
            set ::bd_invalid($obj) $val
        }
    }
    return ""
}

proc update_ip_catalog {args} {
    record update_ip_catalog {*}$args
    if {!$::replay} { return "" }
    set ::catalog {}
    foreach repo $::props(ip_repo_paths) {
        if {[_real_file isdirectory $repo]} {
            lappend ::catalog {*}[_scan_ip_repo $repo]
        }
    }
    return ""
}

proc get_ipdefs {args} {
    record get_ipdefs {*}$args
    if {!$::replay} { return {} }
    set vlnv ""
    set pat "*"
    set i 0
    while {$i < [llength $args]} {
        set a [lindex $args $i]
        if {$a eq "-all"} {
            incr i
        } elseif {$a eq "-vlnv"} {
            set vlnv [lindex $args [expr {$i + 1}]]
            incr i 2
        } else {
            set pat $a
            incr i
        }
    }
    if {$vlnv ne ""} {
        return [expr {[_catalog_has $vlnv] ? [list $vlnv] : {}}]
    }
    if {[string match "xilinx.com:*" $pat]} {
        return [list $pat]
    }
    set matches {}
    foreach c $::catalog {
        if {[string match $pat $c]} {
            lappend matches $c
        }
    }
    return $matches
}

proc create_ip {args} {
    record create_ip {*}$args
    set name [lindex $args [expr {[lsearch -exact $args -module_name] + 1}]]
    if {[info exists ::ip_files($name)]} { error "Duplicate IP module $name" }
    set path [_real_file join $::proj_dir "$::proj_name.srcs" sources_1 ip $name "$name.xci"]
    set dir [lsearch -exact $args -dir]
    if {$dir >= 0} {
        set path [_real_file join [lindex $args [expr {$dir + 1}]] $name "$name.xci"]
    }
    _write_text $path "create_ip $args"
    set ::ip_files($name) $path
    lappend ::project_files $path
}

proc get_ips {name} {
    if {$name eq "-quiet"} { return [array names ::ip_files] }
    if {[info exists ::ip_files($name)]} { return $name }
    return {}
}

proc import_ip {args} {
    record import_ip {*}$args
    set files [lindex $args end]
    if {!$::replay} {
        set out {}
        foreach src $files {
            set tail [_real_file tail $src]
            set stem [_real_file rootname $tail]
            set ext [string tolower [_real_file extension $tail]]
            if {$ext eq ".xcix"} {
                lappend out "/imported/sources_1/ip/$tail"
            } else {
                lappend out "/imported/sources_1/ip/$stem/$tail"
            }
        }
        return $out
    }
    set imported {}
    foreach src $files {
        if {![_real_file isfile $src]} {
            error "ERROR: \[IP_Flow 19-3389\] IP file not found: $src"
        }
        set vlnv [_extract_vlnv $src]
        if {$vlnv ne "" && ![_catalog_has $vlnv]} {
            error "ERROR: \[IP_Flow 19-3389\] IP core '$vlnv' not found in IP catalog"
        }
        set tail [_real_file tail $src]
        set stem [_real_file rootname $tail]
        set ext [string tolower [_real_file extension $tail]]
        if {$ext eq ".xcix"} {
            set dst [_real_file join $::proj_dir "$::proj_name.srcs" sources_1 ip $tail]
        } else {
            set dst [_real_file join $::proj_dir "$::proj_name.srcs" sources_1 ip $stem $tail]
        }
        if {[_real_file exists $dst]} {
            error "ERROR: \[filemgmt 20-354\] Local copy of IP already exists: $dst"
        }
        if {$ext eq ".xcix"} {
            # Vivado 2026.2 (2J native evidence): importing a core container takes
            # a lock in a .Xil folder beside the file being imported, removes the
            # lock and leaves the empty folder behind. A plain .xci shows neither.
            set xil [_real_file join [_real_file dirname $src] .Xil]
            set lock [_real_file join $xil ".$tail.lock"]
            if {[catch {_real_file mkdir $xil; _write_text $lock "locked\n"} why]} {
                error "ERROR: \[IP_Flow 19-3378\] Failed to lock core container $src: $why"
            }
            _real_file delete $lock
        }
        _real_file mkdir [_real_file dirname $dst]
        _real_file copy $src $dst
        _real_file attributes $dst -permissions 0644
        # The project records where each IP was imported from, as the real .xpr does.
        set fh [open [_real_file join $::proj_dir "$::proj_name.xpr"] a]
        puts $fh "ImportPath=[_real_file normalize $src]"
        close $fh
        lappend ::project_files $dst
        set ::ip_files($stem) $dst
        lappend imported $dst
    }
    return $imported
}

proc add_files {args} {
    record add_files {*}$args
    if {!$::replay} { return "" }
    set items [lindex $args end]
    foreach f $items {
        lappend ::project_files $f
    }
    return $items
}

proc create_bd_design {name} {
    record create_bd_design $name
    if {!$::replay} { return "/gen/$name.bd" }
    set bd [_real_file join $::proj_dir "$::proj_name.srcs" sources_1 bd $name "$name.bd"]
    _write_text $bd "bd=$name\n"
    lappend ::bd_files $bd
    lappend ::project_files $bd
    set ::current_bd $bd
    return $bd
}

proc current_bd_design {} {
    return $::current_bd
}

proc create_bd_cell {args} {
    record create_bd_cell {*}$args
    if {!$::replay} { return "/[lindex $args end]" }
    set vlnv ""
    for {set i 0} {$i < [llength $args]} {incr i} {
        if {[lindex $args $i] eq "-vlnv"} {
            set vlnv [lindex $args [expr {$i + 1}]]
            break
        }
    }
    if {$vlnv ne "" && ![_catalog_has $vlnv]} {
        set searched [expr {[llength $::props(ip_repo_paths)] ? [join $::props(ip_repo_paths) {, }] : "none"}]
        error "ERROR: \[BD 5-216\] VLNV <$vlnv> is not found in IP catalog (searched IP repositories: $searched)"
    }
    return "/[lindex $args end]"
}

proc open_bd_design {bd} {
    record open_bd_design $bd
    if {!$::replay} { return "" }
    if {![_real_file isfile $bd]} {
        error "ERROR: \[BD 41-50\] Block design not found: $bd"
    }
    set ::current_bd $bd
    return $bd
}

proc validate_bd_design {args} {
    record validate_bd_design {*}$args
    if {!$::replay} { return "" }
    if {([info exists ::env(FAKE_VIVADO_FAIL_VALIDATE)] && $::env(FAKE_VIVADO_FAIL_VALIDATE) eq "1")
        || ([info exists ::bd_invalid($::current_bd)] && $::bd_invalid($::current_bd))} {
        error "ERROR: \[BD 41-237\] Block design validation failed for $::current_bd"
    }
    return ""
}

proc save_bd_design {args} {
    record save_bd_design {*}$args
    if {!$::replay} { return "" }
    if {$::current_bd ne ""} {
        set fh [open $::current_bd a]
        puts $fh "saved=1"
        close $fh
    }
    return ""
}

proc generate_target {target objs} {
    record generate_target $target $objs
    if {!$::replay} { return "" }
    set targets [expr {$objs in $::project_files ? [list $objs] : $objs}]
    foreach obj $targets {
        if {![_real_file isfile $obj]} {
            error "ERROR: \[Vivado 12-172\] File or Directory '$obj' does not exist"
        }
        set tail [_real_file tail $obj]
        set stem [_real_file rootname $tail]
        set ext [string tolower [_real_file extension $tail]]
        set in_proj [_is_inside $::proj_dir $obj]
        if {$ext eq ".xci"} {
            set content [_read_binary $obj]
            if {$in_proj} {
                set out [_real_file join $::proj_dir "$::proj_name.gen" sources_1 ip $stem "${stem}_sim_netlist.v"]
            } else {
                # Mirrors Vivado polluting consumer sources if an un-imported .xci is used.
                set out [_real_file join [_real_file dirname $obj] "${stem}_sim_netlist.v"]
            }
            _write_text $out "// generated from $obj\n// source: $content\n"
        } elseif {$ext eq ".xcix"} {
            # Mirrors Vivado updating an .xcix container in place when generating targets.
            set fh [open $obj a]
            puts $fh "GENERATED_TARGET=$target"
            close $fh
            if {$in_proj} {
                set out [_real_file join $::proj_dir "$::proj_name.gen" sources_1 ip $stem "${stem}_stub.v"]
            } else {
                set out [_real_file join [_real_file dirname $obj] "${stem}_stub.v"]
            }
            _write_text $out "// generated stub for $obj\n"
        } elseif {$ext eq ".bd"} {
            set out [_real_file join $::proj_dir "$::proj_name.gen" sources_1 bd $stem hdl "${stem}.v"]
            _write_text $out "module $stem (); endmodule\n"
        }
    }
    return ""
}

proc make_wrapper {args} {
    record make_wrapper {*}$args
    if {!$::replay} { return /gen/system_wrapper.v }
    set files [lindex $args end]
    set bd [expr {$files in $::project_files ? $files : [lindex $files 0]}]
    set stem [_real_file rootname [_real_file tail $bd]]
    set wrapper [_real_file join $::proj_dir "$::proj_name.gen" sources_1 bd $stem hdl "${stem}_wrapper.v"]
    _write_text $wrapper "module ${stem}_wrapper (); endmodule\n"
    return [list $wrapper]
}

proc write_hw_platform {args} {
    record write_hw_platform {*}$args
    if {!$::replay} { return "" }
    for {set i 0} {$i < [llength $args]} {incr i} {
        if {[lindex $args $i] eq "-file"} {
            set dst [lindex $args [expr {$i + 1}]]
            _write_text $dst "xsa=$::proj_name\n"
            break
        }
    }
    return ""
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
    if {$name eq "IP_FILE"} { return $::ip_files($obj) }
    if {$::replay && [info exists ::props($name)]} {
        return $::props($name)
    }
    switch -- $name {
        PROGRESS { return 100% } SLACK { return 1.5 } PART { return [fake_env FAKE_DCP_PART x] }
        default { return x }
    }
}
proc report_route_status args {
    record report_route_status {*}$args
    set f [lsearch -exact $args -file]
    if {$f >= 0 && ![info exists ::env(FAKE_SKIP_report_route_status)]} { _write_text [lindex $args [expr {$f + 1}]] report }
    set i [lsearch -exact $args -boolean_check]
    if {$i < 0} { return "" }
    switch -- [lindex $args [expr {$i + 1}]] {
        PLACED_FULLY { return [fake_env FAKE_DCP_PLACED 0] }
        ROUTED_FULLY { return [fake_env FAKE_DCP_ROUTED 0] }
    }
    return 0
}

# In default mode, the first *.bd query (before the BD script) sees none; later
# ones see one. In replay mode, return the real project file list.
proc get_files args {
    if {!$::replay} {
        if {"*.bd" in $args} {
            incr ::bd_queries
            return [expr {$::bd_queries > 1 ? [list /gen/system.bd] : {}}]
        }
        return [lindex $args end]
    }
    if {"*.bd" in $args} {
        return $::bd_files
    }
    set arg [lindex $args end]
    if {$arg in $::project_files} {
        return [list $arg]
    }
    set found {}
    foreach item $arg {
        if {$item in $::project_files} {
            lappend found $item
        }
    }
    return $found
}

proc source {args} {
    set path [lindex $args end]
    if {$::replay} {
        record source {*}$args
        return [uplevel 1 [list _real_source $path]]
    }
    if {$::follow ne "" && [string first $::follow $path] == 0} {
        record source {*}$args
        return [uplevel 1 [list _real_source $path]]
    }
    record source $path
    return $::bd_result
}

proc file {sub args} {
    if {$sub eq "mkdir"} {
        record file mkdir {*}$args
        if {$::replay} {
            uplevel 1 [list ::_real_file mkdir {*}$args]
        }
        return
    }
    if {$sub in {delete copy}} {
        record file $sub {*}$args
    }
    uplevel 1 [list ::_real_file $sub {*}$args]
}

if {[catch {_real_source $script} msg]} {
    puts stdout [list ERROR $msg]
    exit 1
}
