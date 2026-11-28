# Hand-prepared Dutchman reference; executable Phase 1 templates live in src/dutchman/vivado/.
# Operation: synth; project: tpg_vdma; profile: dev; Vivado: 2025.2.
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

    # The planner chose synthesis; there is no implicit reset or hidden target dispatch.
    launch_runs synth_1 -jobs 8
    wait_on_runs synth_1
    dutchman::require_run_finished $synthesis "synth_design"

    open_run synth_1
    report_utilization -file [file join $attempt_dir "utilization.rpt"]
    report_timing_summary -file [file join $attempt_dir "timing.rpt"]
    set observed [dutchman::observe_run $synthesis]
    close_project
    dutchman::write_observation $observation_file "synth" $observed
} on error {message options} {
    puts stderr "Dutchman synth failed: $message"
    puts stderr [dict get $options -errorinfo]
    exit 1
}
exit 0
