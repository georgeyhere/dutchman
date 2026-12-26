"""The adapter interface. Keep it small: only what really differs by version."""

import os
from dataclasses import dataclass
from typing import Optional, Tuple

# Physical states of a design checkpoint, least to most complete.
CHECKPOINT_STATES = ("unplaced", "placed", "routed")


@dataclass(frozen=True)
class CheckpointFacts:
    """What could be read from a checkpoint file without starting the tool.

    None means unknown: the native check in the stage script decides. A fact
    is never guessed.
    """
    is_archive: bool
    part: Optional[str] = None
    state: Optional[str] = None          # one of CHECKPOINT_STATES
    design_state: Optional[str] = None   # the raw value the state came from
    notes: Tuple[str, ...] = ()

from ..tcl import quote, tcl_list


class ToolAdapter:
    version = None

    def executable_under(self, tool, install_root):
        """Path of tool's executable below an install root, for this version's layout."""
        raise NotImplementedError

    def vivado_batch_command(self, vivado, script, log):
        """argv that runs one generated Tcl script in a fresh batch Vivado."""
        return [vivado, "-mode", "batch", "-notrace", "-nojournal",
                "-log", log, "-source", script]

    def child_environment(self, environ=None):
        """Environment for tool processes: no DISPLAY, so nothing can open a GUI."""
        env = dict(os.environ if environ is None else environ)
        env.pop("DISPLAY", None)
        return env

    def max_threads(self, jobs):
        """Value for general.maxThreads; Vivado on Linux accepts 1..8."""
        return max(1, min(8, jobs))

    def parse_timing_summary(self, path):
        """Parse WNS/WHS (ns) from a stage timing summary report.

        Returns available finite float metrics (e.g. {"wns": 5.436, "whs": 0.252}),
        or an empty dict when the report is missing, unreadable, or lacks a valid table.
        """
        return {}

    def checkpoint_facts(self, path):
        """Offline CheckpointFacts for a DCP, read without the tool."""
        raise NotImplementedError

    def checkpoint_guard(self, part, min_state):
        """Tcl lines, run right after open_checkpoint of an explicit DCP, that
        stop the stage unless the open design has `part` and at least
        `min_state`. Every value goes through dutchman.tcl."""
        raise NotImplementedError
    def refresh_compile_order_command(self):
        """Vivado Tcl command that recomputes the source compile order."""
        return "update_compile_order -fileset sources_1"

    def ip_catalog_refresh_command(self):
        """Vivado Tcl command that refreshes the IP catalog from ip_repo_paths."""
        return "update_ip_catalog -rebuild"

    def project_ip_dirs(self, project_dir, project_name):
        """Workspace folders holding imported standalone IP copies and products."""
        return (os.path.join(project_dir, f"{project_name}.srcs", "sources_1", "ip"),)

    def standalone_ip_cleanup_lines(self, project_dir, project_name):
        """Tcl lines that clear stale workspace IP folders before project.pre.

        Runs before hooks so changed consumer files re-import cleanly and prior
        workspace GUI edits are discarded without deleting IP added by a
        project.pre hook.
        """
        lines = [
            "# Clear prior workspace IP copies before hooks or standalone IP import",
            "# so changed consumer files re-import cleanly.",
        ]
        for folder in self.project_ip_dirs(project_dir, project_name):
            lines.append(f"file delete -force {quote(folder)}")
        return lines

    def standalone_ip_import_lines(self, ip_files, ip_repos=()):
        """Tcl lines that isolate standalone .xci/.xcix files in the build workspace.

        Imports declared standalone IP files after project.pre and before
        generating output products so consumer sources remain untouched.
        Leaves imported workspace paths in `imported_ips`.
        """
        repo_note = ("searched IP repositories: [join $ip_repos {, }]"
                     if ip_repos else "no IP repositories configured")
        return [
            "# Standalone IP customisations: import into the build workspace before",
            "# generating output products so consumer sources remain untouched.",
            "set imported_ips {}",
            f"foreach ip_src {tcl_list(ip_files)} {{",
            "    if {[catch {import_ip -srcset sources_1 [list $ip_src]} ip_imported]} {",
            f'        error "Failed to import standalone IP $ip_src ({repo_note}): $ip_imported"',
            "    }",
            "    if {[llength $ip_imported] == 0} {",
            '        error "Failed to import standalone IP into the build workspace: $ip_src"',
            "    }",
            "    lappend imported_ips {*}$ip_imported",
            "}",
        ]

    def standalone_ip_generate_lines(self):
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
