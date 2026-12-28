"""Vivado operations. Each returns lines for the single batch Tcl script."""

import os
from ..shared.tcl import quote, quote_message, tcl_list
from ..shared.config import BlockDesign, Project
from .paths import REPORT_KINDS, VivadoPaths


def set_threads(jobs: int) -> list[str]:
    return [f"set_param general.maxThreads {quote(max(1, min(8, jobs)))}"]


def set_board_repos(repos: tuple[str, ...]) -> list[str]:
    return [f"set_param board.repoPaths {tcl_list(repos)}"]


def create_project(project: Project, directory: str) -> list[str]:
    return [
        f"create_project -force {quote(project.name)} {quote(directory)} -part {quote(project.part)}"
    ]


def open_project(path: str) -> list[str]:
    return [f"open_project {quote(path)}"]


def close_project() -> list[str]:
    return ["close_project"]


def set_board_part(part: str) -> list[str]:
    return [f"set_property board_part {quote(part)} [current_project]"]


def set_ip_repos(repos: tuple[str, ...]) -> list[str]:
    return [
        f"set ip_repos {tcl_list(repos)}",
        "set_property ip_repo_paths $ip_repos [current_project]",
        "update_ip_catalog -rebuild",
    ]


def add_files(files: tuple[str, ...], fileset: str) -> list[str]:
    return [f"add_files -norecurse -fileset {fileset} {tcl_list(files)}"]


def set_top(top: str) -> list[str]:
    return [f"set_property top {quote(top)} [current_fileset]"]


def update_compile_order() -> list[str]:
    return ["update_compile_order -fileset sources_1"]


def source_tcl(files: tuple[str, ...]) -> list[str]:
    return [f"source {quote(path)}" for path in files]


def project_ip_dirs(project_dir: str, project_name: str) -> tuple[str, ...]:
    """Workspace folders holding imported standalone IP copies and products."""
    # Vivado 2020.2+ splits imported IP sources (.srcs) from generated output
    # products (.gen); clear both so changed consumer IPs re-import cleanly.
    return (
        os.path.join(project_dir, f"{project_name}.srcs", "sources_1", "ip"),
        os.path.join(project_dir, f"{project_name}.gen", "sources_1", "ip"),
    )


def standalone_ip_staging_dir(project_dir: str) -> str:
    """Workspace folder holding staged copies of declared standalone IP files.

    import_ip reads the staged copy, never the consumer file: Vivado 2026.2
    takes a lock in a .Xil folder beside the file it imports (and leaves
    the folder behind), so importing in place would change the consumer's
    directory. The staged copy, its lock folder and the path the project
    records as the import source all stay inside the workspace.
    """
    return os.path.join(project_dir, "ip_staging")


def clear_ip(import_dirs: tuple[str, ...], staging_dir: str) -> list[str]:
    """Tcl lines that clear stale workspace IP folders before project.pre.

    Runs before hooks so changed consumer files re-import cleanly and prior
    workspace GUI edits are discarded without deleting IP added by a
    project.pre hook. The staging folder goes too, so every build stages
    fresh copies from the consumer sources.
    """
    lines = [
        "# Clear prior workspace IP copies and staged sources before hooks or",
        "# standalone IP import so changed consumer files re-import cleanly.",
    ]
    for folder in (*import_dirs, staging_dir):
        lines.append(f"file delete -force {quote(folder)}")
    return lines


def import_ip(ip_files: tuple[str, ...], ip_repos: tuple[str, ...], staging_dir: str) -> list[str]:
    """Tcl lines that isolate standalone .xci/.xcix files in the build workspace.

    Copies each declared file into its own numbered folder under
    staging_dir (consumer to workspace, never the reverse), then imports
    the staged copy, after project.pre and before generating output
    products, so neither Vivado's import lock nor any output can land
    beside the consumer file. Leaves imported workspace paths in
    `imported_ips`.
    """
    repo_note = (
        "searched IP repositories: [join $ip_repos {, }]"
        if ip_repos
        else "no IP repositories configured"
    )
    return [
        "# Standalone IP customisations: stage a copy of each consumer file inside",
        "# the build workspace and import that copy, so Vivado's import lock (.Xil)",
        "# and output products never touch the consumer's folders.",
        f"set ip_staging {quote(staging_dir)}",
        "set imported_ips {}",
        "set ip_index 0",
        f"foreach ip_src {tcl_list(ip_files)} {{",
        "    incr ip_index",
        "    set ip_stage [file join $ip_staging $ip_index]",
        "    file mkdir $ip_stage",
        "    set ip_copy [file join $ip_stage [file tail $ip_src]]",
        "    file copy -force $ip_src $ip_copy",
        "    if {[catch {import_ip -srcset sources_1 [list $ip_copy]} ip_imported]} {",
        f'        error "Failed to import standalone IP $ip_src ({repo_note}): $ip_imported"',
        "    }",
        "    if {[llength $ip_imported] == 0} {",
        '        error "Failed to import standalone IP into the build workspace: $ip_src"',
        "    }",
        "    lappend imported_ips {*}$ip_imported",
        "}",
    ]


def generate_ip() -> list[str]:
    """Tcl lines that generate output products for imported standalone IP."""
    return [
        "# Generate output products for imported standalone IP inside the build workspace.",
        "foreach ip_file $imported_ips {",
        "    set ip_obj [get_files [list $ip_file]]",
        "    if {[llength $ip_obj] == 0} {",
        '        error "Imported standalone IP not found in project: $ip_file"',
        "    }",
        "    generate_target all $ip_obj",
        "}",
    ]


def create_block_design(bd: BlockDesign, ip_repos: tuple[str, ...]) -> list[str]:
    lines = []
    lines.extend(
        (f"# Block design script ({bd.format})", "set bds_before [get_files -quiet -all *.bd]")
    )
    if ip_repos:
        lines.extend(
            (
                f"if {{[catch {{source {quote(bd.script)}}} bd_result]}} {{",
                '    error "Block design script failed (searched IP repositories: [join $ip_repos {, }]): $bd_result"',
                "}",
            )
        )
    else:
        lines.append(f"set bd_result [source {quote(bd.script)}]")
    if bd.format == "exported":
        repo_note = " (searched IP repositories: [join $ip_repos {, }])" if ip_repos else ""
        lines.extend(
            (
                "# Exported BD scripts signal failure by returning a nonzero integer.",
                "if {[string is integer -strict $bd_result] && $bd_result != 0} {",
                f'    error "Block design script returned $bd_result{repo_note}: {quote_message(bd.script)}"',
                "}",
            )
        )
    lines.extend(
        (
            "set new_bds {}",
            "foreach f [get_files -quiet -all *.bd] {",
            "    if {$f ni $bds_before} { lappend new_bds $f }",
            "}",
            "if {[llength $new_bds] == 0} {",
            f'    error "Block design script created no block design: {quote_message(bd.script)}"',
            "}",
            "foreach bd $new_bds {",
            "    open_bd_design $bd",
            "    validate_bd_design",
            "    save_bd_design",
            "    generate_target all [get_files $bd]",
            "    add_files -norecurse -fileset sources_1 [make_wrapper -top -files [get_files $bd]]",
            "}",
        )
    )

    return lines


def open_dcp(path: str) -> list[str]:
    return [f"open_checkpoint {quote(path)}"]


def checkpoint_guard(part: str, min_state: str) -> list[str]:
    """Render the native part and physical-state checks for an open checkpoint."""
    lines = [
        "# Vivado can open a checkpoint",
        "# for another part without complaint, so the part is compared here.",
        f"set dcp_expected_part {quote(part)}",
        "set dcp_part [get_property PART [current_design]]",
        "if {![string equal -nocase $dcp_part $dcp_expected_part]} {",
        '    error "DCP= checkpoint is for part $dcp_part, not the \\[device\\] part '
        '$dcp_expected_part"',
        "}",
    ]
    if min_state in ("placed", "routed"):
        lines += [
            "# Check PLACED_FULLY first: ROUTED_FULLY alone can read 1 on an unplaced design.",
            "set dcp_placed [report_route_status -boolean_check PLACED_FULLY]",
            "if {!$dcp_placed} {",
            f'    error "DCP= checkpoint is not fully placed; this stage needs a '
            f'{min_state} checkpoint"',
            "}",
        ]
    if min_state == "routed":
        lines += [
            "set dcp_routed [report_route_status -boolean_check ROUTED_FULLY]",
            "if {!$dcp_routed} {",
            '    error "DCP= checkpoint is not fully routed; this stage needs a routed checkpoint"',
            "}",
        ]
    return lines


def configure_synth(args: tuple[tuple[str, object], ...]) -> list[str]:
    lines = ["set run [get_runs synth_1]"]
    for prop, value in args:
        lines.append(f"set_property {quote('STEPS.SYNTH_DESIGN.ARGS.' + prop)} {quote(value)} $run")
    return lines


def run_synth(jobs: int) -> list[str]:
    return [
        "reset_runs synth_1",
        f"launch_runs synth_1 -jobs {jobs}",
        "wait_on_runs synth_1",
        'if {[get_property PROGRESS $run] ne "100%"} {',
        '    error "synth_1 did not complete ([get_property STATUS $run]); see [get_property DIRECTORY $run]/runme.log"',
        "}",
        "# Open the linked design so the checkpoint includes IP.",
        "open_run synth_1",
    ]


def _directive(value: str | None) -> str:
    return f" -directive {quote(value)}" if value else ""


def run_opt(directive: str | None = None) -> list[str]:
    return ["opt_design" + _directive(directive)]


def run_place(directive: str | None = None) -> list[str]:
    return ["place_design" + _directive(directive)]


def run_phys_opt(directive: str | None = None) -> list[str]:
    return ["phys_opt_design" + _directive(directive)]


def run_route(directive: str | None = None) -> list[str]:
    return ["route_design" + _directive(directive)]


def write_dcp(path: str) -> list[str]:
    return [f"write_checkpoint -force {quote(path)}"]


def write_bitstream(path: str) -> list[str]:
    return [f"write_bitstream -force {quote(path)}"]


def write_xsa(path: str, include_bit: bool = False) -> list[str]:
    flag = " -include_bit" if include_bit else ""
    return [
        f"file mkdir {quote(os.path.dirname(path))}",
        f"write_hw_platform -fixed{flag} -force -file {quote(path)}",
    ]


_REPORT_COMMANDS = {
    "timing": "report_timing_summary",
    "utilization": "report_utilization",
    "route_status": "report_route_status",
    "drc": "report_drc",
}


def write_reports(paths: VivadoPaths, stage: str) -> list[str]:
    reports = [paths.report(stage, kind) for kind in REPORT_KINDS[stage]]
    lines = [
        f"{_REPORT_COMMANDS[kind]} -file {quote(path)}"
        for kind, path in zip(REPORT_KINDS[stage], reports)
    ]
    return lines + [
        f"foreach rpt {tcl_list(reports)} {{",
        "    if {![file exists $rpt]} {",
        '        error "Required report was not written: $rpt"',
        "    }",
        "}",
    ]
