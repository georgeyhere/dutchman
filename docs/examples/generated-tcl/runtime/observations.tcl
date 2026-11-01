# Reference helper candidate: flat observations, never build-success receipts.
namespace eval ::dutchman {}

proc ::dutchman::json_string {value} {
    set escaped [string map [list \\ \\\\ \" \\\" \n \\n \r \\r \t \\t] $value]
    set result ""
    foreach char [split $escaped ""] {
        scan $char %c code
        if {$code < 32} {
            append result [format {\u%04x} $code]
        } else {
            append result $char
        }
    }
    return "\"$result\""
}

proc ::dutchman::observe_run {run} {
    return [dict create \
        project [get_property NAME [current_project]] \
        part [get_property PART [current_project]] \
        tool_version [version -short] \
        run [get_property NAME $run] \
        status [get_property STATUS $run] \
        needs_refresh [get_property NEEDS_REFRESH $run] \
        run_directory [get_property DIRECTORY $run]]
}

proc ::dutchman::write_observation {path operation values} {
    set temporary "$path.tmp"
    set stream [open $temporary {WRONLY CREAT EXCL}]
    fconfigure $stream -encoding utf-8 -translation lf
    try {
        puts $stream "\{"
        puts $stream {  "protocol": 1,}
        puts $stream "  \"operation\": [json_string $operation],"
        puts $stream "  \"values\": \{"
        set keys [lsort [dict keys $values]]
        set index 0
        foreach key $keys {
            set suffix [expr {[incr index] < [llength $keys] ? "," : ""}]
            puts $stream "    [json_string $key]: [json_string [dict get $values $key]]$suffix"
        }
        puts $stream "  \}"
        puts $stream "\}"
    } finally {
        close $stream
    }
    file rename $temporary $path
}
