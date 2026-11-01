set sample_root [lindex $argv 0]
set result_dir [lindex $argv 1]
set payload_file [lindex $argv 2]
source [file join $sample_root runtime checks.tcl]
source [file join $sample_root runtime observations.tcl]

proc assert_error {body} {
    if {![catch {uplevel 1 $body}]} {
        error "Expected error from: $body"
    }
}

foreach path [glob -directory $sample_root *.tcl runtime/*.tcl] {
    set stream [open $path r]
    set contents [read $stream]
    close $stream
    if {![info complete $contents]} {
        error "Incomplete Tcl script: $path"
    }
}

set objects [dict create \
    project [dict create NAME tpg_vdma PART xc7z020clg400-1] \
    impl_1 [dict create NAME impl_1 STATUS {place_design Complete!} NEEDS_REFRESH 0 DIRECTORY {/tmp/path with spaces}]]
proc current_project {} {return project}
proc version {args} {return 2025.2}
proc get_property {key object} {return [dict get $::objects $object $key]}

dutchman::require_project tpg_vdma xc7z020clg400-1
assert_error {dutchman::require_project other xc7z020clg400-1}
assert_error {dutchman::require_project tpg_vdma xc7z010clg400-1}
assert_error {dutchman::require_one {} run}
assert_error {dutchman::require_one {a b} run}
dutchman::require_run_finished impl_1 place_design
dict set objects impl_1 STATUS {route_design ERROR}
assert_error {dutchman::require_run_finished impl_1 place_design}
dict set objects impl_1 STATUS {place_design Complete!}
dict set objects impl_1 NEEDS_REFRESH 1
assert_error {dutchman::require_run_finished impl_1 place_design}
dict set objects impl_1 NEEDS_REFRESH 0

dutchman::require_empty_directory $result_dir
set stream [open $payload_file r]
fconfigure $stream -encoding utf-8 -translation lf
set payload [read $stream]
close $stream
set observation [dutchman::observe_run impl_1]
dict set observation payload $payload
set output_file [file join $result_dir observed.json]
dutchman::write_observation $output_file place $observation
dutchman::require_file $output_file
assert_error {dutchman::require_empty_directory $result_dir}
assert_error {dutchman::write_observation $output_file place $observation}

puts "Reference syntax, assertion and observation tests passed."
