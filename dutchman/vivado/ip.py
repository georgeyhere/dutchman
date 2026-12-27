"""Vivado Tcl for importing and generating workspace copies of standalone IP."""

import os

from ..shared.tcl import quote, tcl_list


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


def standalone_ip_cleanup_lines(import_dirs: tuple[str, ...], staging_dir: str) -> list[str]:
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


def standalone_ip_import_lines(
    ip_files: tuple[str, ...], ip_repos: tuple[str, ...], staging_dir: str
) -> list[str]:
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


def standalone_ip_generate_lines() -> list[str]:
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
