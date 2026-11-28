namespace eval ::dutchman {}

proc ::dutchman::require_one {objects description} {
    if {[llength $objects] != 1} { error "Expected exactly one $description, got: $objects" }
    return [lindex $objects 0]
}

proc ::dutchman::require_file {path} {
    if {![file isfile $path] || [file size $path] == 0} { error "Missing/empty required file: $path" }
}

proc ::dutchman::require_empty_directory {path} {
    if {![file isdirectory $path]} { error "Missing attempt results directory: $path" }
    foreach entry [glob -nocomplain -tails -directory $path * .*] {
        if {$entry ni {. ..}} { error "Attempt results must be empty: $path" }
    }
}

proc ::dutchman::require_project {name part} {
    if {[get_property NAME [current_project]] ne $name || [get_property PART [current_project]] ne $part} {
        error "Native project name/part differs from the declared request"
    }
}

proc ::dutchman::require_property {object key expected} {
    require_one $object "object for property $key"
    if {[lsearch -nocase -exact [list_property $object] $key] < 0} { error "Unsupported required property: $key" }
    set actual [get_property $key $object]
    if {[string is boolean -strict $actual] && [string is boolean -strict $expected]} {
        if {!!$actual == !!$expected} { return }
    }
    if {$actual ne $expected} { error "Required property $key did not take effect: expected $expected, got $actual" }
}

proc ::dutchman::require_unstarted_runs {} {
    foreach run [get_runs] {
        if {[get_property STATUS $run] ne "Not started"} { error "Phase 1 must not launch hardware runs: $run" }
    }
}

proc ::dutchman::project_observation {bd_file attempt_dir} {
    # Native file objects must not outlive close_project. Copy their NAME values.
    set bd_path [format "%s%s" [get_property NAME $bd_file] ""]
    require_file $bd_path
    set project_file [file join [get_property DIRECTORY [current_project]] "[get_property NAME [current_project]].xpr"]
    set wrappers [get_files -all -quiet -filter {NAME =~ "*_wrapper.v" || NAME =~ "*_wrapper.vhd"}]
    if {[llength $wrappers] == 0} { error "Native wrapper is missing" }
    set wrapper_paths {}
    foreach wrapper $wrappers {
        set path [format "%s%s" [get_property NAME $wrapper] ""]
        require_file $path
        lappend wrapper_paths $path
    }
    set inventory [dict create project [get_property NAME [current_project]] part [get_property PART [current_project]] \
        board_part [get_property BOARD_PART [current_project]] top [get_property TOP [get_filesets sources_1]]]
    foreach run [get_runs] {
        dict set inventory "run:[get_property NAME $run]:STATUS" [get_property STATUS $run]
    }
    foreach fileset {sources_1 constrs_1} {
        set index 0
        foreach file [get_files -of_objects [get_filesets $fileset]] {
            set path [format "%s%s" [get_property NAME $file] ""]
            set bd_directory "[file dirname $bd_path]/"
            if {[string first $bd_directory $path] == 0} {
                set path "<bd>/[string range $path [string length $bd_directory] end]"
            }
            dict set inventory "file:${fileset}:${index}:path" $path
            foreach property {FILE_TYPE LIBRARY USED_IN PROCESSING_ORDER} {
                if {[lsearch -exact [list_property $file] $property] >= 0} {
                    dict set inventory "file:${fileset}:${index}:$property" [get_property $property $file]
                }
            }
            incr index
        }
    }
    foreach cell [lsort [get_bd_cells -hierarchical]] {
        dict set inventory "cell:${cell}:VLNV" [get_property VLNV $cell]
        foreach property [lsort [list_property $cell CONFIG.*]] {
            dict set inventory "cell:${cell}:$property" [get_property $property $cell]
        }
    }
    foreach port [lsort [get_bd_ports]] {
        dict set inventory "port:${port}:DIR" [get_property DIR $port]
    }
    foreach net [lsort [get_bd_nets]] {
        dict set inventory "net:$net" [json_array [lsort [concat [get_bd_pins -quiet -of_objects $net] [get_bd_ports -quiet -of_objects $net]]]]
    }
    foreach net [lsort [get_bd_intf_nets]] {
        dict set inventory "interface:$net" [json_array [lsort [concat [get_bd_intf_pins -quiet -of_objects $net] [get_bd_intf_ports -quiet -of_objects $net]]]]
    }
    foreach segment [lsort [get_bd_addr_segs -quiet]] {
        foreach property {OFFSET RANGE} {
            dict set inventory "address:${segment}:$property" [get_property $property $segment]
        }
    }
    set inventory_file [file join $attempt_dir inventory.json]
    write_observation $inventory_file inventory $inventory
    return [dict create project_file $project_file project [get_property NAME [current_project]] \
        part [get_property PART [current_project]] tool_version [version -short] \
        bd_file $bd_path wrappers [json_array $wrapper_paths] inventory $inventory_file]
}
