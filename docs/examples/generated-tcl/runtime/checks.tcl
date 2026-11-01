# Reference helper candidate: assertions only; no build/reset policy.
namespace eval ::dutchman {}

proc ::dutchman::require_one {objects description} {
    if {[llength $objects] != 1} {
        error "Expected one $description; found [llength $objects]"
    }
    return [lindex $objects 0]
}

proc ::dutchman::require_file {path} {
    if {![file isfile $path] || [file size $path] == 0} {
        error "Required nonempty file is missing: $path"
    }
}

proc ::dutchman::require_empty_directory {path} {
    if {![file isdirectory $path]} {
        error "Attempt directory does not exist: $path"
    }
    foreach entry [glob -nocomplain -directory $path -tails -- * .*] {
        if {$entry ni {. ..}} {
            error "Attempt directory must be empty: $path"
        }
    }
}

proc ::dutchman::require_project {name part} {
    set project [current_project]
    if {[get_property NAME $project] ne $name} {
        error "Opened project does not match requested project $name"
    }
    if {[get_property PART $project] ne $part} {
        error "Opened project does not target requested part $part"
    }
}

proc ::dutchman::require_current_run {run} {
    if {[get_property NEEDS_REFRESH $run]} {
        error "Run [get_property NAME $run] is stale; replan its prerequisites"
    }
}

proc ::dutchman::require_run_finished {run step} {
    require_current_run $run
    set expected "$step Complete!"
    set actual [get_property STATUS $run]
    if {$actual ne $expected} {
        error "Expected [get_property NAME $run] at '$expected'; got '$actual'"
    }
}
