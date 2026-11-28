# Narrow flat JSON protocol. The host alone decides success and publishes products.
namespace eval ::dutchman {}

proc ::dutchman::json_string {value} {
    set escaped [string map [list \\ \\\\ \" \\\" \n \\n \r \\r \t \\t] $value]
    set result ""
    foreach char [split $escaped ""] {
        scan $char %c code
        if {$code < 32} { append result [format {\u%04x} $code] } else { append result $char }
    }
    return "\"$result\""
}

proc ::dutchman::json_array {values} {
    set encoded {}
    foreach value $values { lappend encoded [json_string $value] }
    return "\[[join $encoded ,]\]"
}

proc ::dutchman::write_observation {path operation values} {
    set temporary "$path.tmp"
    set stream [open $temporary {WRONLY CREAT EXCL}]
    fconfigure $stream -encoding utf-8 -translation lf
    try {
        puts $stream "\{\"protocol\":1,\"operation\":[json_string $operation],\"values\":\{"
        set keys [lsort [dict keys $values]]
        set index 0
        foreach key $keys {
            set suffix [expr {[incr index] < [llength $keys] ? "," : ""}]
            puts $stream "[json_string $key]:[json_string [dict get $values $key]]$suffix"
        }
        puts $stream "\}\}"
    } finally {
        close $stream
    }
    file rename $temporary $path
}
