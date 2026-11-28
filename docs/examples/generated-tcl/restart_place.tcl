# Hand-prepared Dutchman reference; executable Phase 1 templates live in src/dutchman/vivado/.
# Operation: restart_place; project: tpg_vdma; profile: dev; Vivado: 2025.2.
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
    dutchman::require_current_run $implementation

    # Explicitly requested by RESTART=place; never emitted for an ordinary place target.
    reset_runs impl_1 -from_step place_design
    set observed [dutchman::observe_run $implementation]
    close_project
    dutchman::write_observation $observation_file "restart_place" $observed
} on error {message options} {
    puts stderr "Dutchman restart_place failed: $message"
    puts stderr [dict get $options -errorinfo]
    exit 1
}
exit 0
