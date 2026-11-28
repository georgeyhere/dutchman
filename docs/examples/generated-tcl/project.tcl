# Hand-prepared Dutchman reference; executable Phase 1 templates live in src/dutchman/vivado/.
# Operation: project; project: tpg_vdma; profile: dev; Vivado: 2025.2.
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

    # Create only. Python has already selected a fresh owned project directory.
    if {[file exists $project_dir]} {
        error "Project directory already exists; use the planned reuse/rebuild operation"
    }
    set_param board.repoPaths [list [file join $source_root "digilent/vivado-boards"]]
    create_project "tpg_vdma" $project_dir -part "xc7z020clg400-1"
    set_property BOARD_PART "digilentinc.com:zybo-z7-20:part0:1.2" [current_project]
    set_property TARGET_LANGUAGE "Verilog" [current_project]
    set_property ip_repo_paths [list [file join $source_root "digilent/vivado-library"]] [current_project]
    update_ip_catalog

    # Resolved source group: manifest filesets.rtl. No Tcl globbing or config parsing.
    set rtl_files [list \
        [file join $source_root "rtl/stream_bridge.sv"] \
        [file join $source_root "rtl/pixel_counter.sv"]]
    add_files -norecurse $rtl_files
    set_property FILE_TYPE "SystemVerilog" [get_files $rtl_files]
    set_property LIBRARY "xil_defaultlib" [get_files $rtl_files]

    # Recreate the explicitly declared exported block design.
    set ::origin_dir_loc [file join $project_dir "bd"]
    set bd_script [file join $source_root "prj/tpg_vdma/bd/tpg_vdma_bd.tcl"]
    dutchman::require_file $bd_script
    cd $project_dir
    set bd_result [source $bd_script]
    if {$bd_result ne "" && $bd_result ne "0"} {
        error "Exported block-design script reported failure: $bd_script"
    }
    unset ::origin_dir_loc

    set bd_file [dutchman::require_one [get_files -quiet "*/tpg_vdma_bd.bd"] "tpg_vdma block design"]
    open_bd_design $bd_file
    validate_bd_design
    save_bd_design
    generate_target all $bd_file
    make_wrapper -top -add $bd_file

    # Constraints and run settings remain visible native Vivado commands.
    set pin_constraints [file join $source_root "prj/tpg_vdma/constr/tpg_vdma_pin.xdc"]
    add_files -fileset constrs_1 -norecurse $pin_constraints
    set_property PROCESSING_ORDER "EARLY" [get_files $pin_constraints]
    set_property top "tpg_vdma_bd_wrapper" [get_filesets sources_1]
    update_compile_order -fileset sources_1

    set synthesis [dutchman::require_one [get_runs synth_1] "synthesis run"]
    set implementation [dutchman::require_one [get_runs impl_1] "implementation run"]
    set_property STEPS.SYNTH_DESIGN.ARGS.RETIMING false $synthesis
    set_property STEPS.PHYS_OPT_DESIGN.IS_ENABLED true $implementation
    set_property STEPS.PLACE_DESIGN.ARGS.DIRECTIVE "Default" $implementation

    set observed [dict create project_file $project_file part [get_property PART [current_project]]]
    close_project
    dutchman::require_file $project_file
    dutchman::write_observation $observation_file "project" $observed
} on error {message options} {
    puts stderr "Dutchman project failed: $message"
    puts stderr [dict get $options -errorinfo]
    exit 1
}
exit 0
