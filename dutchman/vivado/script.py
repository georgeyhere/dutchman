"""Shared assembly of readable stage Tcl and its declared inputs and outputs."""

import shlex
from dataclasses import dataclass

from ..shared.config import Project
from ..shared.tcl import quote, tcl_list
from .dcp import CheckpointInput, checkpoint_guard
from .paths import REPORT_KINDS, VivadoPaths, required_products

# A single-session run driver sets this variable before it sources the stage
# scripts (see generate_driver). A stage then
# keeps its design open for the next stage, and opens its input only when no
# earlier stage in the same session left it open.
CHAIN_VAR = "dutchman_chain"
CHAIN_OPEN = f"if {{![info exists {CHAIN_VAR}]}} {{"


# The Vivado report command for each report kind in paths.REPORT_KINDS.
_REPORT_COMMANDS = {
    "timing": "report_timing_summary",
    "utilization": "report_utilization",
    "route_status": "report_route_status",
    "drc": "report_drc",
}


@dataclass(frozen=True)
class StageScript:
    stage: str
    path: str
    text: str
    inputs: tuple[str, ...]  # checkpoints or projects this stage reads
    outputs: tuple[str, ...]  # files that must exist after success


_BANNER_WIDTH = 80


def _check_comment_text(value: str, what: str) -> str:
    """Reject text that would break out of a single Tcl comment line."""
    text = str(value)
    if "\n" in text or "\r" in text or text.endswith("\\"):
        raise ValueError(f"{what} must be a single line without a trailing backslash: {text!r}")
    return text


def _section_banner(label: str, source: str) -> list[str]:
    """Format a full-width comment banner with a stable generator source."""
    label = _check_comment_text(label, "banner label")
    source = _check_comment_text(source, "banner source")
    rule = "#" * _BANNER_WIDTH
    return [rule, f"# {label}", f"# Generator: {source}", rule]


class Script:
    def __init__(
        self, paths: VivadoPaths, stage: str, summary: str, generator: str, external: bool = False
    ) -> None:
        project = paths.project
        self.paths = paths
        self.stage = stage
        self.path = paths.script(stage, external)
        stage_text = _check_comment_text(stage, "stage")
        project_name = _check_comment_text(project.name, "project name")
        config_path = _check_comment_text(project.config_path, "config path")
        summary_text = _check_comment_text(summary, "script summary")
        generator_text = _check_comment_text(generator, "generator")
        script_path = _check_comment_text(self.path, "script path")
        self.lines = [
            f"# Dutchman stage: {stage_text}"
            + (" (from an explicit DCP= checkpoint)" if external else ""),
            f"# Project: {project_name}  ({config_path})",
            f"# {summary_text}",
            f"# Generator: {generator_text}",
            "#",
            "# Generated from the project config; edit dutchman.toml, not this file.",
            "# Rerun by hand from any folder:",
            f"#   vivado -mode batch -notrace -source {shlex.quote(script_path)}",
            "",
        ]
        self.section("Setup", f"{__name__}.Script.__init__")
        # Vivado on Linux accepts 1 through 8 for general.maxThreads.
        max_threads = max(1, min(8, project.jobs))
        self.add(f"set_param general.maxThreads {quote(max_threads)}")

    def add(self, *lines: str) -> None:
        self.lines.extend(lines)

    def blank(self) -> None:
        self.lines.append("")

    def section(self, label: str, source: str) -> None:
        self.add(*_section_banner(label, source))

    def hooks(self, point: str, files: tuple[str, ...]) -> None:
        if not files:
            self.section(f"Hook point {point}: no hooks declared", f"{__name__}.Script.hooks")
            return
        self.section(f"Hook point {point}", f"{__name__}.Script.hooks")
        for f in files:
            self.add(f"source {quote(f)}")

    def reports(self) -> None:
        """Write the stage's required reports, then fail unless each one exists."""
        self.section("Reports", f"{__name__}.Script.reports")
        kinds = REPORT_KINDS[self.stage]
        paths = [self.paths.report(self.stage, kind) for kind in kinds]
        for kind, path in zip(kinds, paths):
            self.add(f"{_REPORT_COMMANDS[kind]} -file {quote(path)}")
        self.add(
            f"foreach rpt {tcl_list(paths)} {{",
            "    if {![file exists $rpt]} {",
            '        error "Required report was not written: $rpt"',
            "    }",
            "}",
        )

    def text(self) -> str:
        return "\n".join(self.lines).rstrip("\n") + "\n"

    def finish(self, *inputs: str) -> StageScript:
        """Return the script and the paths needed to verify its result."""
        outputs = tuple(path for _, path in required_products(self.paths, self.stage))
        return StageScript(self.stage, self.path, self.text(), inputs, outputs)


def open_input(script: Script, command: str, note: str, label: str) -> None:
    """Open a stage's input, unless the previous stage of a single session left it open."""
    script.section(label, f"{__name__}.open_input")
    script.add(f"# {note}", CHAIN_OPEN, f"    {command}", "}")


def open_explicit(script: Script, checkpoint: CheckpointInput) -> None:
    """Open a DCP= checkpoint (never a chained design) and check it natively."""
    script.section("Input: explicit checkpoint", f"{__name__}.open_explicit")
    script.add(
        "# Explicit input checkpoint, read-only. It does not certify local upstream stages.",
        f"open_checkpoint {quote(checkpoint.path)}",
    )
    script.add(*checkpoint_guard(checkpoint.part, checkpoint.min_state))


def board_repos(script: Script, project: Project) -> None:
    if project.board_repos:
        script.add(
            "# Board repositories must be set before a project is created or opened.",
            f"set_param board.repoPaths {tcl_list(project.board_repos)}",
        )
