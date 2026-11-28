# Hand-prepared Dutchman reference; executable Phase 1 templates live in src/dutchman/vivado/.
# Operation: place; project: tpg_vdma; profile: dev; Vivado: 2025.2.
# Input paths are illustrative. Runtime helpers are shipped beside this script.
set script_dir [file dirname [file normalize [info script]]]

try {
    source [file join $script_dir "runtime/checks.tcl"]
    source [file join $script_dir "runtime/observations.tcl"]

    if {[llength $argv] != 1} {
        error "Usage: vivado -mode batch -source SCRIPT -tclargs EXISTING_EMPTY_ATTEMPT_DIR"
    }
    set attempt_dir [file normalize [lindex $argv 0]]
    dutchman::require_empty_directory $attempt_dir
    set observation_file [file join $attempt_dir "observed.json"]

    set source_root "/work/video"
    set build_root "/work/video/build/tpg-dev"
    set project_dir [file join $build_root "work/vivado"]
    set project_file [file join $project_dir "tpg_vdma.xpr"]

    dutchman::require_file $project_file
    open_project $project_file
    dutchman::require_project "tpg_vdma" "xc7z020clg400-1"

    set synthesis [dutchman::require_one [get_runs synth_1] "synthesis run"]
    set implementation [dutchman::require_one [get_runs impl_1] "implementation run"]
    dutchman::require_run_finished $synthesis "synth_design"

    # Manifest: hardware.runs.impl_1. Applied during project/configuration operations.
    # This operation changes no run properties and never resets an earlier result.
    launch_runs impl_1 -to_step place_design -jobs 8
    wait_on_runs impl_1
    dutchman::require_run_finished $implementation "place_design"

    open_run impl_1
    report_utilization -file [file join $attempt_dir "utilization.rpt"]
    report_timing_summary -file [file join $attempt_dir "timing.rpt"]
    set observed [dutchman::observe_run $implementation]
    close_project
    dutchman::write_observation $observation_file "place" $observed
} on error {message options} {
    puts stderr "Dutchman place failed: $message"
    puts stderr [dict get $options -errorinfo]
    exit 1
}
exit 0
