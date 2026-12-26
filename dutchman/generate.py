"""Stage script generation: one plain Tcl file per stage.

Each stage has one template function below. The scripts show the Vivado
commands directly; there is no library of shared procs. Every config value
goes through tcl.quote(), and the same config always gives the same text.

A stage given an explicit checkpoint (DCP=) gets its own script under
scripts/dcp/: it always opens that checkpoint, then runs the adapter's native
part and physical-state check before any change to the design.
"""

import os
from dataclasses import dataclass
from typing import Tuple

from .adapters import adapter_for
from .layout import HW, STAGES
from .tcl import quote, tcl_list

# A single-session run driver sets this variable before it sources the stage
# scripts (see generate_driver). A stage then
# keeps its design open for the next stage, and opens its input only when no
# earlier stage in the same session left it open.
CHAIN_VAR = "dutchman_chain"
CHAIN_OPEN = f"if {{![info exists {CHAIN_VAR}]}} {{"


# Reports each stage must write beside its checkpoint. A missing one fails the
# stage that produces it. Dutchman only requires the reports to exist; it sets
# no thresholds on what they say.
_REPORT_KINDS = {
    "synth": ("timing", "utilization"),
    "opt": ("timing", "utilization"),
    "place": ("timing", "utilization"),
    "phys_opt": ("timing", "utilization"),
    "route": ("timing", "utilization", "route_status", "drc"),
}
_REPORT_COMMANDS = {"timing": "report_timing_summary", "utilization": "report_utilization",
                    "route_status": "report_route_status", "drc": "report_drc"}


def required_products(layout, stage):
    """Every file a successful `stage` must leave, as ordered (kind, path) pairs.

    One source of truth for the stage scripts, their declared outputs and the
    chained hw script. The early XSA (project stage) and the bit-inclusive
    final XSA (bitstream stage) are separate products in separate folders.
    """
    p = layout.project
    if stage == "project":
        found = [("project", layout.xpr)]
        if p.block_designs:
            found.append(("early_xsa", layout.early_xsa))
        return tuple(found)
    if stage == "bitstream":
        found = [("bitstream", layout.bitstream)]
        if p.block_designs:
            found.append(("final_xsa", layout.final_xsa))
        return tuple(found)
    return ((("checkpoint", layout.checkpoint(stage)),)
            + tuple((f"report:{k}", layout.report(stage, k)) for k in _REPORT_KINDS[stage]))


def _outputs(layout, stage):
    return tuple(path for _, path in required_products(layout, stage))


@dataclass(frozen=True)
class StageScript:
    stage: str
    path: str
    text: str
    inputs: Tuple[str, ...]    # checkpoints or projects this stage reads
    outputs: Tuple[str, ...]   # files that must exist after success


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


class _Script:
    def __init__(self, layout, stage, summary, generator, external=False):
        p = layout.project
        self.layout = layout
        stage_text = _check_comment_text(stage, "stage")
        project_name = _check_comment_text(p.name, "project name")
        config_path = _check_comment_text(p.config_path, "config path")
        summary_text = _check_comment_text(summary, "script summary")
        generator_text = _check_comment_text(generator, "generator")
        script_path = _check_comment_text(layout.script(stage, external), "script path")
        self.lines = [
            f"# Dutchman stage: {stage_text}" + (" (from an explicit DCP= checkpoint)" if external else ""),
            f"# Project: {project_name}  ({config_path})",
            f"# {summary_text}",
            f"# Generator: {generator_text}",
            "#",
            "# Generated from the project config; edit dutchman.toml, not this file.",
            "# Rerun by hand from any folder:",
            f"#   vivado -mode batch -notrace -source {quote(script_path)}",
            "",
        ]
        self.section("Setup", "dutchman.generate._Script.__init__")
        self.add(f"set_param general.maxThreads {adapter_for(p.vivado_version).max_threads(p.jobs)}")

    def add(self, *lines):
        self.lines.extend(lines)

    def blank(self):
        self.lines.append("")

    def section(self, label: str, source: str) -> None:
        self.add(*_section_banner(label, source))

    def hooks(self, point, files):
        if not files:
            self.section(f"Hook point {point}: no hooks declared", "dutchman.generate._Script.hooks")
            return
        self.section(f"Hook point {point}", "dutchman.generate._Script.hooks")
        for f in files:
            self.add(f"source {quote(f)}")

    def reports(self, stage):
        """Write the stage's required reports, then fail unless each one exists."""
        self.section("Reports", "dutchman.generate._Script.reports")
        paths = [self.layout.report(stage, k) for k in _REPORT_KINDS[stage]]
        for kind, path in zip(_REPORT_KINDS[stage], paths):
            self.add(f"{_REPORT_COMMANDS[kind]} -file {quote(path)}")
        self.add(f"foreach rpt {tcl_list(paths)} {{",
                 "    if {![file exists $rpt]} {",
                 '        error "Required report was not written: $rpt"',
                 "    }",
                 "}")

    def text(self):
        return "\n".join(self.lines).rstrip("\n") + "\n"


def _open_input(script, command, note, label="Input"):
    """Open a stage's input, unless the previous stage of a single session left it open."""
    script.section(label, "dutchman.generate._open_input")
    script.add(f"# {note}", CHAIN_OPEN, f"    {command}", "}")


def _close_for_next(script, what):
    """Close at the end of a stage, unless a single session hands the design on."""
    script.section("Close / session handoff", "dutchman.generate._close_for_next")
    script.add(f"# A chained make hw (hw.tcl) keeps the {what} open for the next stage.",
               CHAIN_OPEN, "    close_project", "}")


def _open_explicit(script, checkpoint):
    """Open a DCP= checkpoint (never a chained design) and check it natively."""
    adapter = adapter_for(script.layout.project.vivado_version)
    script.section("Input: explicit checkpoint", "dutchman.generate._open_explicit")
    script.add("# Explicit input checkpoint, read-only. It does not certify local upstream stages.",
               f"open_checkpoint {quote(checkpoint.path)}")
    script.add(*adapter.checkpoint_guard(checkpoint.part, checkpoint.min_state))


def _mkdir(script, *paths):
    for p in sorted(set(paths)):
        script.add(f"file mkdir {quote(p)}")


def _board_repos(script, project):
    if project.board_repos:
        script.add("# Board repositories must be set before a project is created or opened.",
                   f"set_param board.repoPaths {tcl_list(project.board_repos)}")


def stage_project(layout):
    p = layout.project
    adapter = adapter_for(p.vivado_version)
    s = _Script(
        layout,
        "project",
        "Create the Vivado project, add sources, build block designs, write the early XSA.",
        "dutchman.generate.stage_project",
    )
    _board_repos(s, p)
    s.add(f"create_project -force {quote(p.name)} {quote(layout.project_dir)} -part {quote(p.part)}")
    if p.board_part:
        s.add(f"set_property board_part {quote(p.board_part)} [current_project]")
    if p.ip_repos:
        s.add("# Packaged IP repositories (immutable dependencies)",
              f"set ip_repos {tcl_list(p.ip_repos)}",
              "set_property ip_repo_paths $ip_repos [current_project]",
              adapter.ip_catalog_refresh_command())
    if p.ip:
        s.add(*adapter.standalone_ip_cleanup_lines(layout.project_dir, p.name))
    s.blank()
    s.hooks("project.pre", p.project_hooks.pre)
    s.blank()
    if p.rtl or p.ip or p.constraints or p.block_designs:
        s.section("Input sources", "dutchman.generate.stage_project")
    if p.rtl:
        s.add("# HDL sources", f"add_files -norecurse -fileset sources_1 {tcl_list(p.rtl)}")
    if p.ip:
        s.add(*adapter.standalone_ip_import_lines(
            p.ip, p.ip_repos, adapter.standalone_ip_staging_dir(layout.project_dir, p.name)))
    if p.constraints:
        s.add("# Constraints, in the order declared",
              f"add_files -norecurse -fileset constrs_1 {tcl_list(p.constraints)}")
    for bd in p.block_designs:
        s.blank()
        s.add(f"# Block design script ({bd.format})",
              "set bds_before [get_files -quiet -all *.bd]")
        if p.ip_repos:
            s.add(f"if {{[catch {{source {quote(bd.script)}}} bd_result]}} {{",
                  '    error "Block design script failed (searched IP repositories: [join $ip_repos {, }]): $bd_result"',
                  "}")
        else:
            s.add(f"set bd_result [source {quote(bd.script)}]")
        if bd.format == "exported":
            repo_note = " (searched IP repositories: [join $ip_repos {, }])" if p.ip_repos else ""
            s.add("# Exported BD scripts signal failure by returning a nonzero integer.",
                  "if {[string is integer -strict $bd_result] && $bd_result != 0} {",
                  f"    error \"Block design script returned $bd_result{repo_note}: {_tcl_msg(bd.script)}\"",
                  "}")
        s.add("set new_bds {}",
              "foreach f [get_files -quiet -all *.bd] {",
              "    if {$f ni $bds_before} { lappend new_bds $f }",
              "}",
              "if {[llength $new_bds] == 0} {",
              f"    error \"Block design script created no block design: {_tcl_msg(bd.script)}\"",
              "}",
              "foreach bd $new_bds {",
              "    open_bd_design $bd",
              "    validate_bd_design",
              "    save_bd_design",
              "    generate_target all [get_files $bd]",
              "    add_files -norecurse -fileset sources_1 [make_wrapper -top -files [get_files $bd]]",
              "}")
    if p.ip:
        s.blank()
        s.add(*adapter.standalone_ip_generate_lines())
    s.blank()
    s.section("Main command: set top and compile order", "dutchman.generate.stage_project")
    s.add(f"set_property top {quote(p.top)} [current_fileset]",
          adapter.refresh_compile_order_command())
    s.blank()
    s.hooks("project.post", p.project_hooks.post)
    if p.block_designs:
        s.blank()
        s.section("Products", "dutchman.generate.stage_project")
        s.add("# Early metadata-only XSA: lets firmware build before synthesis.")
        _mkdir(s, os.path.dirname(layout.early_xsa))
        s.add(f"write_hw_platform -fixed -force -file {quote(layout.early_xsa)}")
    s.blank()
    _close_for_next(s, "project")
    s.add('puts "DUTCHMAN: project finished"')
    return s, (p.config_path,), _outputs(layout, "project")


def stage_synth(layout):
    p = layout.project
    adapter = adapter_for(p.vivado_version)
    step = p.step("synth")
    s = _Script(
        layout,
        "synth",
        "Synthesise as a project run, then save a linked checkpoint for opt.",
        "dutchman.generate.stage_synth",
    )
    _board_repos(s, p)
    s.blank()
    _open_input(s, f"open_project {quote(layout.xpr)}",
                "In a chained make hw, the project stage left the project open.",
                label="Input: project")
    s.blank()
    s.section("Setup: synthesis run", "dutchman.generate.stage_synth")
    s.add("# Files may have changed since the project stage; refresh before synthesis.",
          adapter.refresh_compile_order_command())
    s.add("set run [get_runs synth_1]")
    for prop, value in step.args:
        s.add(f"set_property {quote('STEPS.SYNTH_DESIGN.ARGS.' + prop)} {quote(value)} $run")
    s.blank()
    s.hooks("synth.pre", step.hooks.pre)
    s.blank()
    s.section("Main command: synth_1", "dutchman.generate.stage_synth")
    s.add("reset_runs synth_1",
          f"launch_runs synth_1 -jobs {p.jobs}",
          "# wait_on_runs raises an error if any run fails.",
          "wait_on_runs synth_1",
          'if {[get_property PROGRESS $run] ne "100%"} {',
          '    error "synth_1 did not complete ([get_property STATUS $run]); see [get_property DIRECTORY $run]/runme.log"',
          "}",
          "# The run's own checkpoint leaves IP as black boxes; open_run links them.",
          "open_run synth_1")
    s.blank()
    s.hooks("synth.post", step.hooks.post)
    s.blank()
    s.section("Products", "dutchman.generate.stage_synth")
    _mkdir(s, layout.stage_dir("synth"))
    s.add(f"write_checkpoint -force {quote(layout.checkpoint('synth'))}")
    s.blank()
    s.reports("synth")
    s.blank()
    s.section("Close / session handoff", "dutchman.generate.stage_synth")
    s.add("# Always close, even in a chained make hw: opt reopens the checkpoint so",
          "# every later stage works on a checkpoint design outside the project, as",
          "# a single-stage run does. (In project mode write_hw_platform -include_bit",
          "# looks for the bitstream of the project's impl_1 run and fails.)",
          "close_project")
    s.add('puts "DUTCHMAN: synth finished"')
    return s, (layout.xpr,), _outputs(layout, "synth")


_STEP_COMMAND = {"opt": "opt_design", "place": "place_design",
                 "phys_opt": "phys_opt_design", "route": "route_design"}
_STEP_SUMMARY = {"opt": "Optimise the netlist from the synthesis checkpoint.",
                 "place": "Place from the opt checkpoint.",
                 "phys_opt": "Physical optimisation from the placed checkpoint.",
                 "route": "Route from the placed (or phys_opt) checkpoint."}


def stage_checkpoint_step(layout, stage, checkpoint=None):
    p = layout.project
    step = p.step(stage)
    predecessor = layout.predecessor(stage)
    src = layout.checkpoint(predecessor)
    s = _Script(
        layout,
        stage,
        _STEP_SUMMARY[stage],
        "dutchman.generate.stage_checkpoint_step",
        external=checkpoint is not None,
    )
    s.blank()
    if checkpoint is not None:
        src = checkpoint.path
        _open_explicit(s, checkpoint)
    elif stage == "opt":
        s.section("Input: synth checkpoint", "dutchman.generate.stage_checkpoint_step")
        s.add("# opt always opens the synth checkpoint; synth closes its project.",
              f"open_checkpoint {quote(src)}")
    else:
        _open_input(s, f"open_checkpoint {quote(src)}",
                    "In a chained make hw, the previous stage left this design open.",
                    label=f"Input: {predecessor} checkpoint")
    s.blank()
    s.hooks(f"{stage}.pre", step.hooks.pre)
    s.blank()
    cmd = _STEP_COMMAND[stage]
    s.section(f"Main command: {cmd}", "dutchman.generate.stage_checkpoint_step")
    s.add(f"{cmd} -directive {quote(step.directive)}" if step.directive else cmd)
    s.blank()
    s.hooks(f"{stage}.post", step.hooks.post)
    s.blank()
    s.section("Products", "dutchman.generate.stage_checkpoint_step")
    _mkdir(s, layout.stage_dir(stage))
    s.add(f"write_checkpoint -force {quote(layout.checkpoint(stage))}")
    s.blank()
    s.reports(stage)
    s.add(f'puts "DUTCHMAN: {stage} finished"')
    return s, (src,), _outputs(layout, stage)


def stage_bitstream(layout, checkpoint=None):
    p = layout.project
    hooks = p.bitstream_hooks
    s = _Script(
        layout,
        "bitstream",
        "Write the bitstream and final XSA from the routed checkpoint.",
        "dutchman.generate.stage_bitstream",
        external=checkpoint is not None,
    )
    src = layout.checkpoint("route")
    s.blank()
    if checkpoint is not None:
        src = checkpoint.path
        _open_explicit(s, checkpoint)
    else:
        _open_input(s, f"open_checkpoint {quote(src)}",
                    "In a chained make hw, route left the routed design open.",
                    label="Input: route checkpoint")
    s.blank()
    s.hooks("bitstream.pre", hooks.pre)
    s.blank()
    s.section("Main command and products", "dutchman.generate.stage_bitstream")
    s.add("# Negative slack alone does not block bitstream generation; Vivado",
          "# enforces fatal DRCs during write_bitstream.")
    s.blank()
    s.add(f"write_bitstream -force {quote(layout.bitstream)}")
    if p.block_designs:
        s.add("# The XSA carries its own copy of the bitstream (written again by this command).",
              f"write_hw_platform -fixed -include_bit -force -file {quote(layout.final_xsa)}")
    s.blank()
    s.hooks("bitstream.post", hooks.post)
    s.add('puts "DUTCHMAN: bitstream finished"')
    return s, (src,), _outputs(layout, "bitstream")


def _tcl_msg(text):
    """Text safe to embed inside a double-quoted Tcl string."""
    out = []
    for ch in str(text):
        out.append("\\" + ch if ch in '\\"$[]' else ch)
    return "".join(out)


def stages_for(project):
    """Stages this project runs, in order (phys_opt only when enabled)."""
    return [st for st in STAGES if st != "phys_opt" or project.step("phys_opt").enabled]


def generate(layout, stage, checkpoint=None):
    """One stage's script. checkpoint: a validated dutchman.checkpoint.CheckpointInput
    that replaces the stage's local predecessor (opt through bitstream only)."""
    if checkpoint is not None and (stage in ("project", "synth") or checkpoint.stage != stage):
        raise ValueError(f"an explicit checkpoint cannot feed stage {stage}")
    if stage == "project":
        s, ins, outs = stage_project(layout)
    elif stage == "synth":
        s, ins, outs = stage_synth(layout)
    elif stage == "bitstream":
        s, ins, outs = stage_bitstream(layout, checkpoint)
    else:
        s, ins, outs = stage_checkpoint_step(layout, stage, checkpoint)
    return StageScript(stage, layout.script(stage, checkpoint is not None), s.text(),
                       tuple(ins), tuple(outs))


def marker(run_id, stage, event):
    """The completion-evidence line a run driver prints: event is starting or complete.

    Only the driver prints these, so a hand replay of a standalone stage script
    (which prints its own "DUTCHMAN: <stage> finished") can never pass for one.
    """
    return f"DUTCHMAN: {run_id} {stage} {event}"


def generate_driver(layout, run_id, stage_scripts, chain):
    """A run-specific driver, scripts/<run-id>/<name>.tcl, generated for one session.

    chain (single session): every given stage in one Vivado process, handing
    the open design from stage to stage; the name is hw. Otherwise exactly one
    stage, named after it. The driver sources the standalone stage scripts
    unchanged and prints a marker before and after each one: `source` returns
    only when the stage script ran to its end, so a complete marker records
    that the stage's own Tcl finished in this run. Python still checks every
    product before it accepts the stage.
    """
    p = layout.project
    if not chain and len(stage_scripts) != 1:
        raise ValueError("a per-stage driver runs exactly one stage")
    name = HW if chain else stage_scripts[0].stage
    path = layout.driver(run_id, name)
    run_id_text = _check_comment_text(run_id, "run id")
    name_text = _check_comment_text(name, "stage")
    project_name = _check_comment_text(p.name, "project name")
    config_path = _check_comment_text(p.config_path, "config path")
    lines = [
        f"# Dutchman run {run_id_text}: " + ("every selected stage in one Vivado session"
                                             if chain else f"the {name_text} stage in a fresh process"),
        f"# Project: {project_name}  ({config_path})",
        "# Generator: dutchman.generate.generate_driver",
        "# Generated for this run only; Dutchman reads its markers from this run's log.",
        "# To replay a stage by hand, source its standalone script instead (a replay",
        "# is diagnostic and never records a result).",
        "",
    ]
    if chain:
        lines += _section_banner("Setup", "dutchman.generate.generate_driver")
        lines += ["# Stages keep their design open for the next stage, except that opt",
                  "# opens the synth checkpoint (see synth.tcl).",
                  f"set {CHAIN_VAR} 1",
                  ""]
    lines += _section_banner("Main command: source stage scripts", "dutchman.generate.generate_driver")
    for sc in stage_scripts:
        lines += [f"puts {quote(marker(run_id, sc.stage, 'starting'))}",
                  f"source -notrace {quote(sc.path)}",
                  f"puts {quote(marker(run_id, sc.stage, 'complete'))}"]
    outputs = tuple(o for sc in stage_scripts for o in sc.outputs)
    return StageScript(name, path, "\n".join(lines) + "\n", stage_scripts[0].inputs, outputs)


def generate_all(layout):
    """Every standalone stage script. Run drivers are written only when a run starts."""
    return [generate(layout, st) for st in stages_for(layout.project)]


def write_scripts(scripts):
    """Write scripts, touching only files whose text changed. Returns paths written."""
    written = []
    for sc in scripts:
        os.makedirs(os.path.dirname(sc.path), exist_ok=True)
        try:
            with open(sc.path, encoding="utf-8") as f:
                if f.read() == sc.text:
                    continue
        except FileNotFoundError:
            pass
        tmp = sc.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(sc.text)
        os.replace(tmp, sc.path)
        written.append(sc.path)
    return written
