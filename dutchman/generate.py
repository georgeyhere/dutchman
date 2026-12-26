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
from .layout import HW, STAGES, Layout
from .tcl import quote, tcl_list

# hw.tcl sets this variable before it sources the stage scripts. A stage then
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


class _Script:
    def __init__(self, layout, stage, summary, external=False):
        p = layout.project
        self.layout = layout
        self.lines = [
            f"# Dutchman stage: {stage}" + (" (from an explicit DCP= checkpoint)" if external else ""),
            f"# Project: {p.name}  ({p.config_path})",
            f"# {summary}",
            "#",
            "# Generated from the project config; edit dutchman.toml, not this file.",
            "# Rerun by hand from any folder:",
            f"#   vivado -mode batch -notrace -source {quote(layout.script(stage, external))}",
            "",
            f"set_param general.maxThreads {adapter_for(p.vivado_version).max_threads(p.jobs)}",
        ]

    def add(self, *lines):
        self.lines.extend(lines)

    def blank(self):
        self.lines.append("")

    def hooks(self, point, files):
        if not files:
            self.add(f"# Hook point {point}: no hooks declared")
            return
        self.add(f"# Hook point {point}")
        for f in files:
            self.add(f"source {quote(f)}")

    def reports(self, stage):
        """Write the stage's required reports, then fail unless each one exists."""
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


def _open_input(script, command, note):
    """Open a stage's input, unless hw.tcl's previous stage left it open."""
    script.add(f"# {note}", CHAIN_OPEN, f"    {command}", "}")


def _close_for_next(script, what):
    """Close at the end of a stage, unless hw.tcl hands the design to the next."""
    script.add(f"# A chained make hw (hw.tcl) keeps the {what} open for the next stage.",
               CHAIN_OPEN, "    close_project", "}")


def _open_explicit(script, checkpoint):
    """Open a DCP= checkpoint (never a chained design) and check it natively."""
    adapter = adapter_for(script.layout.project.vivado_version)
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
    s = _Script(layout, "project", "Create the Vivado project, add sources, build block designs, write the early XSA.")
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
    if p.rtl:
        s.add("# HDL sources", f"add_files -norecurse -fileset sources_1 {tcl_list(p.rtl)}")
    if p.ip:
        s.add(*adapter.standalone_ip_import_lines(p.ip, p.ip_repos))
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
    s.add(f"set_property top {quote(p.top)} [current_fileset]",
          adapter.refresh_compile_order_command())
    s.blank()
    s.hooks("project.post", p.project_hooks.post)
    if p.block_designs:
        s.blank()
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
    s = _Script(layout, "synth", "Synthesise as a project run, then save a linked checkpoint for opt.")
    _board_repos(s, p)
    _open_input(s, f"open_project {quote(layout.xpr)}",
                "In a chained make hw, the project stage left the project open.")
    s.add("# Files may have changed since the project stage; refresh before synthesis.",
          adapter.refresh_compile_order_command())
    s.add("set run [get_runs synth_1]")
    for prop, value in step.args:
        s.add(f"set_property {quote('STEPS.SYNTH_DESIGN.ARGS.' + prop)} {quote(value)} $run")
    s.blank()
    s.hooks("synth.pre", step.hooks.pre)
    s.blank()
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
    _mkdir(s, layout.stage_dir("synth"))
    s.add(f"write_checkpoint -force {quote(layout.checkpoint('synth'))}")
    s.reports("synth")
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
    src = layout.checkpoint(layout.predecessor(stage))
    s = _Script(layout, stage, _STEP_SUMMARY[stage], external=checkpoint is not None)
    if checkpoint is not None:
        src = checkpoint.path
        _open_explicit(s, checkpoint)
    elif stage == "opt":
        s.add("# opt always opens the synth checkpoint; synth closes its project.",
              f"open_checkpoint {quote(src)}")
    else:
        _open_input(s, f"open_checkpoint {quote(src)}",
                    "In a chained make hw, the previous stage left this design open.")
    s.blank()
    s.hooks(f"{stage}.pre", step.hooks.pre)
    s.blank()
    cmd = _STEP_COMMAND[stage]
    s.add(f"{cmd} -directive {quote(step.directive)}" if step.directive else cmd)
    s.blank()
    s.hooks(f"{stage}.post", step.hooks.post)
    s.blank()
    _mkdir(s, layout.stage_dir(stage))
    s.add(f"write_checkpoint -force {quote(layout.checkpoint(stage))}")
    s.reports(stage)
    s.add(f'puts "DUTCHMAN: {stage} finished"')
    return s, (src,), _outputs(layout, stage)


def stage_bitstream(layout, checkpoint=None):
    p = layout.project
    hooks = p.bitstream_hooks
    s = _Script(layout, "bitstream", "Write the bitstream and final XSA from the routed checkpoint.",
                external=checkpoint is not None)
    src = layout.checkpoint("route")
    if checkpoint is not None:
        src = checkpoint.path
        _open_explicit(s, checkpoint)
    else:
        _open_input(s, f"open_checkpoint {quote(src)}",
                    "In a chained make hw, route left the routed design open.")
    s.blank()
    s.hooks("bitstream.pre", hooks.pre)
    s.blank()
    if p.require_timing_met:
        s.add("# Timing gate: [quality] require_timing_met = true",
              "set wns [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -setup]]",
              "set whs [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -hold]]",
              'if {$wns eq "" || $whs eq ""} {',
              '    error "No constrained timing paths; cannot check timing. Add clock constraints or set require_timing_met = false."',
              "}",
              "if {$wns < 0 || $whs < 0} {",
              f'    error "Timing not met: WNS $wns ns, WHS $whs ns. See {_tcl_msg(layout.report("route", "timing"))}"',
              "}")
    else:
        s.add("# Timing gate disabled: [quality] require_timing_met = false")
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


def generate_hw(layout, stage_scripts=None):
    """hw.tcl: every enabled stage in one Vivado session, in order.

    Each stage script still writes its checkpoint and reports; the chain only
    skips closing the design at the end of one stage and reopening it at the
    start of the next. The one reopen left is synth.dcp at opt, so that opt
    and later stages run outside the project, exactly as single-stage runs do.
    Its outputs are all the stage outputs.
    """
    p = layout.project
    stage_scripts = stage_scripts or [generate(layout, st) for st in stages_for(p)]
    lines = [
        "# Dutchman: make hw in one Vivado session",
        f"# Project: {p.name}  ({p.config_path})",
        "# Runs each stage script in order. Each still writes its checkpoint; the",
        "# design stays open between stages instead of being closed and reopened,",
        "# except that opt opens the synth checkpoint (see synth.tcl).",
        "# Set [build] hw_session = \"per_stage\" to run one process per stage.",
        "#",
        "# Generated from the project config; edit dutchman.toml, not this file.",
        "# Rerun by hand from any folder:",
        f"#   vivado -mode batch -notrace -source {quote(layout.script(HW))}",
        "",
        f"set {CHAIN_VAR} 1",
    ]
    for sc in stage_scripts:
        lines += [f'puts "DUTCHMAN: {sc.stage} starting"', f"source -notrace {quote(sc.path)}"]
    lines.append('puts "DUTCHMAN: hw finished"')
    outputs = tuple(o for sc in stage_scripts for o in sc.outputs)
    return StageScript(HW, layout.script(HW), "\n".join(lines) + "\n",
                       stage_scripts[0].inputs, outputs)


def generate_all(layout):
    """Every stage script, plus hw.tcl when make hw runs as one session."""
    scripts = [generate(layout, st) for st in stages_for(layout.project)]
    if layout.project.hw_session == "single":
        scripts.append(generate_hw(layout, scripts))
    return scripts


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
