"""Generate Tcl to create and populate a Vivado project."""

import os

from ..shared.tcl import quote, quote_message, tcl_list
from .ip import (
    project_ip_dirs,
    standalone_ip_cleanup_lines,
    standalone_ip_generate_lines,
    standalone_ip_import_lines,
    standalone_ip_staging_dir,
)
from .paths import VivadoPaths
from .script import CHAIN_OPEN, Script, StageScript, board_repos


def stage_project(paths: VivadoPaths) -> StageScript:
    """Render the project stage with its expected products."""
    project = paths.project
    source = f"{__name__}.stage_project"
    script = Script(
        paths,
        "project",
        "Create the Vivado project, add sources, build block designs, write the early XSA.",
        source,
    )
    board_repos(script, project)
    script.add(
        f"create_project -force {quote(project.name)} {quote(paths.project_dir)} -part {quote(project.part)}"
    )
    if project.board_part:
        script.add(f"set_property board_part {quote(project.board_part)} [current_project]")
    if project.ip_repos:
        script.add(
            "# Packaged IP repositories (immutable dependencies)",
            f"set ip_repos {tcl_list(project.ip_repos)}",
            "set_property ip_repo_paths $ip_repos [current_project]",
            "update_ip_catalog -rebuild",
        )
    ip_staging = standalone_ip_staging_dir(paths.project_dir)
    ip_dirs = project_ip_dirs(paths.project_dir, project.name)
    script.add(*standalone_ip_cleanup_lines(ip_dirs, ip_staging))
    script.blank()
    script.hooks("project.pre", project.project_hooks.pre)
    script.blank()
    if project.rtl or project.ip or project.constraints or project.block_designs:
        script.section("Input sources", source)
    if project.rtl:
        script.add(
            "# HDL sources", f"add_files -norecurse -fileset sources_1 {tcl_list(project.rtl)}"
        )
    if project.ip:
        script.add(*standalone_ip_import_lines(project.ip, project.ip_repos, ip_staging))
    if project.constraints:
        script.add(
            "# Constraints, in the order declared",
            f"add_files -norecurse -fileset constrs_1 {tcl_list(project.constraints)}",
        )
    for bd in project.block_designs:
        script.blank()
        script.add(
            f"# Block design script ({bd.format})", "set bds_before [get_files -quiet -all *.bd]"
        )
        if project.ip_repos:
            script.add(
                f"if {{[catch {{source {quote(bd.script)}}} bd_result]}} {{",
                '    error "Block design script failed (searched IP repositories: [join $ip_repos {, }]): $bd_result"',
                "}",
            )
        else:
            script.add(f"set bd_result [source {quote(bd.script)}]")
        if bd.format == "exported":
            repo_note = (
                " (searched IP repositories: [join $ip_repos {, }])" if project.ip_repos else ""
            )
            script.add(
                "# Exported BD scripts signal failure by returning a nonzero integer.",
                "if {[string is integer -strict $bd_result] && $bd_result != 0} {",
                f'    error "Block design script returned $bd_result{repo_note}: {quote_message(bd.script)}"',
                "}",
            )
        script.add(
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
    if project.ip:
        script.blank()
        script.add(*standalone_ip_generate_lines())
    script.blank()
    script.section("Main command: set top and compile order", source)
    script.add(
        f"set_property top {quote(project.top)} [current_fileset]",
        "update_compile_order -fileset sources_1",
    )
    script.blank()
    script.hooks("project.post", project.project_hooks.post)
    if project.block_designs:
        script.blank()
        script.section("Products", source)
        script.add("# Early metadata-only XSA: lets firmware build before synthesis.")
        script.add(f"file mkdir {quote(os.path.dirname(paths.early_xsa))}")
        script.add(f"write_hw_platform -fixed -force -file {quote(paths.early_xsa)}")
    script.blank()
    script.section("Close / session handoff", source)
    script.add(
        "# A chained make hw (hw.tcl) keeps the project open for the next stage.",
        CHAIN_OPEN,
        "    close_project",
        "}",
    )
    script.add('puts "DUTCHMAN: project finished"')
    return script.finish(project.config_path)
