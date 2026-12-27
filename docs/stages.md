# Stages and generated scripts

A build is a fixed sequence of stages. Each stage is one generated Tcl script
that writes its output to disk. Run on its own (`make place`), a stage starts
a fresh Vivado and reads the previous stage's output from disk, but only when
that predecessor's recorded result is current; otherwise the command is
blocked before anything is written. `make hw` runs the stage scripts in one
Vivado session instead, keeping the design open between them (see [One session for make hw](#one-session-for-make-hw)).

## The stage sequence

```{mermaid}
flowchart TB
    toml[("dutchman.toml<br/>+ sources")] --> project
    project -->|"project/&lt;name&gt;.xpr"| synth
    project -.->|"xsa/early.xsa<br/>(block designs only)"| fw["firmware<br/>(Phase 4)"]
    synth -->|"synth/synth.dcp"| opt
    opt -->|"opt/opt.dcp"| place
    place -->|"place.dcp"| phys_opt
    phys_opt -->|"phys_opt.dcp"| route
    place -.->|"place.dcp<br/>when phys_opt is off"| route
    route -->|"route.dcp"| bitstream
    bitstream --> bit[("&lt;top&gt;.bit<br/>&lt;name&gt;.xsa")]

```

| Stage | Make target | Reads | Writes |
| --- | --- | --- | --- |
| `project` | `make project` | the config and sources | `project/<name>.xpr`, plus `xsa/early.xsa` when there are block designs |
| `synth` | `make synth` | the `.xpr` | `synth/synth.dcp` |
| `opt` | `make opt` | `synth.dcp` | `opt/opt.dcp` |
| `place` | `make place` | `opt.dcp` | `place/place.dcp` |
| `phys_opt` | `make phys_opt` | `place.dcp` | `phys_opt/phys_opt.dcp` (only when `[phys_opt] enabled = true`) |
| `route` | `make route` | `phys_opt.dcp`, or `place.dcp` when phys_opt is off | `route/route.dcp` |
| `bitstream` | `make bit` | `route.dcp` | `bit/<top>.bit`, plus `bit/<name>.xsa` when there are block designs |

Each checkpoint stage also writes timing and utilization reports beside its
checkpoint (`<stage>_timing.rpt`, `<stage>_utilization.rpt`). Route adds
`route_route_status.rpt` and `route_drc.rpt`. A stage fails if a required
report is missing.

## Timing, slack and DRC

Dutchman reports timing and sets no threshold on it.

- **Slack.** After a route run Dutchman parses WNS and WHS from
  `route/route_timing.rpt`, prints them with the report paths, and records
  them in the stage's evidence. If they cannot be read they show as
  `unavailable`.
- **No timing gate.** The bitstream stage does not read slack. Negative slack
  alone permits `write_bitstream`, and the consumer decides whether to release
  the result. The old `[quality] require_timing_met` option is gone and is
  refused with migration guidance.
- **DRC.** Route writes `route_drc.rpt` with `report_drc`. Dutchman does not
  evaluate it. Vivado's native `write_bitstream` runs its own DRCs, and a fatal
  one is a Vivado error that fails the bitstream stage and the command. There
  is no Dutchman waiver for it.
- **Failed hooks and missing reports** fail the stage that produced them.

(build-folder)=
## The build folder

Each build root keeps **one active result per stage** per project. A second
set of results (for example another placement directive) needs a second build
root, `DUTCHMAN_BUILD_DIR=<dir>`. `ATTEMPT=` and attempt folders no longer
exist.

```text
build/<project>/
  .dutchman-workspace, .lock                    ownership marker and writer lock
  scripts/<stage>.tcl                           standalone stage scripts (make generate)
  scripts/dcp/<stage>.tcl                       a stage run from an explicit DCP=
  scripts/<run-id>/hw.tcl, <stage>.tcl          run-specific drivers, one run each
  logs/<run-id>/hw.log, <stage>.log             logs of that run's sessions
  evidence/<stage>/result/                      result records, per-run logs, reports
  project/<project>.xpr                         the Vivado project
  xsa/early.xsa                                 metadata-only XSA (block designs)
  synth/synth.dcp, synth_timing.rpt …
  opt/opt.dcp, opt_timing.rpt …
  place/place.dcp, phys_opt/phys_opt.dcp, route/route.dcp
                                                reports alongside each checkpoint
  bit/<top>.bit, bit/<project>.xsa              bitstream and bit-inclusive XSA
```

Every `make hw` or stage run creates its own `<run-id>` (a timestamp and a
random suffix), so drivers and logs from different runs never overwrite each
other.

### Guarded workspaces and cleanup

Dutchman writes only into a `build/<project>/` folder that holds its marker
file for that project and location. An unmarked folder with content is never
adopted, and a symlink escape or overlap with your sources is refused before
anything is written. Phase 1 folders are not adopted: start with a fresh
build root.

`make clean` removes the Dutchman-owned contents of the selected projects'
workspaces in the selected build root and keeps the marker and lock. It
removes nothing outside them, so a second build root is untouched. Run
`make clean DRYRUN=1` to list the removals first. It refuses an unowned
folder.

### Starting a stage from an explicit checkpoint

`DCP=<file>` feeds one of `opt`, `place`, `phys_opt`, `route` or `bit` of one
project from a checkpoint you supply, using the generated
`scripts/dcp/<stage>.tcl`. Relative paths resolve from the caller's folder
(make's working folder, or the `-C` folder). Before any write, Python checks
that the file is a regular file outside the project's workspace and records
its content hash. Offline metadata may reject a wrong part or state early.
The script then checks natively, after `open_checkpoint`, that the part
matches `[device] part` and that the design is at least unplaced (opt, place),
placed (phys_opt, route) or routed (bit). A mismatch fails instead of being
guessed. The input is treated as read-only external provenance and does not
certify local upstream stages.

## Anatomy of a generated script

Every script starts with the same header. This is the blinky place script from
the example, with the paths shortened:

```tcl
# Dutchman stage: place
# Project: blinky  (/work/examples/zybo_demo/blinky/dutchman.toml)
# Place from the opt checkpoint.
# Generator: dutchman.vivado.place.stage_place
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source /work/examples/zybo_demo/build/blinky/scripts/place.tcl

################################################################################
# Setup
# Generator: dutchman.vivado.script.Script.__init__
################################################################################
set_param general.maxThreads 4

################################################################################
# Input: opt checkpoint
# Generator: dutchman.vivado.script.open_input
################################################################################
# In a chained make hw, the previous stage left this design open.
if {![info exists dutchman_chain]} {
    open_checkpoint /work/examples/zybo_demo/build/blinky/opt/opt.dcp
}

################################################################################
# Hook point place.pre
# Generator: dutchman.vivado.script.Script.hooks
################################################################################
source /work/examples/zybo_demo/blinky/timing/report_before_place.tcl

################################################################################
# Main command: place_design
# Generator: dutchman.vivado.place.stage_place
################################################################################
place_design -directive ExtraNetDelay_high

################################################################################
# Hook point place.post: no hooks declared
# Generator: dutchman.vivado.script.Script.hooks
################################################################################

################################################################################
# Products
# Generator: dutchman.vivado.place.stage_place
################################################################################
file mkdir /work/examples/zybo_demo/build/blinky/place
write_checkpoint -force /work/examples/zybo_demo/build/blinky/place/place.dcp

################################################################################
# Reports
# Generator: dutchman.vivado.script.Script.reports
################################################################################
report_timing_summary -file /work/examples/zybo_demo/build/blinky/place/place_timing.rpt
report_utilization -file /work/examples/zybo_demo/build/blinky/place/place_utilization.rpt
foreach rpt [list /work/examples/zybo_demo/build/blinky/place/place_timing.rpt /work/examples/zybo_demo/build/blinky/place/place_utilization.rpt] {
    if {![file exists $rpt]} {
        error "Required report was not written: $rpt"
    }
}
puts "DUTCHMAN: place finished"
```

The parts:

- **Header.** Which stage, which project and config, what the stage does, and
  how to rerun it by hand.
- **`set_param general.maxThreads`.** From `[build] jobs`, clamped by the
  script to the supported Linux range of 1 to 8.
- **Input.** `open_checkpoint` for checkpoint stages, `open_project` for
  synth, `create_project` for project. Except at project and opt, the open is
  skipped when `dutchman_chain` is set, because in a `make hw` session the
  previous stage left the design open.
- **Hook points.** `<stage>.pre` before the main command and `<stage>.post`
  after it. Each hook file is `source`d in the order declared, inside the same
  Vivado process, so it sees the open design. A comment marks hook points that
  have no hooks, so you can see where they would go.
- **The command.** `place_design -directive …`, or the bare command when no
  directive is set.
- **Output.** `write_checkpoint`, then reports, a check that every required
  report exists, then a `DUTCHMAN: … finished` marker.

## What each stage does

### project

Sets `board.repoPaths` (board repos must be set before a project is created),
creates the project for the part and optional `board_part`, sets
`ip_repo_paths` and runs `update_ip_catalog -rebuild` when IP repositories are
configured, clears stale workspace IP folders (`<name>.srcs/sources_1/ip`,
`<name>.gen/sources_1/ip` and `ip_staging`), then:

1. runs `project.pre` hooks;
2. adds RTL and constraints as Tcl lists (constraints in the order declared),
   and stages a copy of each declared standalone `.xci`/`.xcix` under
   `project/ip_staging/` before running `import_ip` so Vivado's locks and
   generated files never touch the consumer's directories;
3. sources each block design script, then finds the `.bd` files it created,
   validates, saves and generates each one, and adds a top-level wrapper made
   by `make_wrapper`. An exported script that returns a nonzero integer stops
   the build. A script that creates no block design is an error;
4. generates output products for imported standalone IP inside the workspace;
5. sets the top module and runs `update_compile_order -fileset sources_1`,
   then runs `project.post` hooks;
6. for block designs, writes `xsa/early.xsa` with
   `write_hw_platform -fixed`. This metadata-only XSA lets firmware build
   before synthesis finishes;
7. closes the project, unless it runs in a `make hw` session, where synth
   uses the open project.

### synth

Opens the `.xpr`, refreshes compile order with
`update_compile_order -fileset sources_1` (so in-place RTL edits are picked up),
sets the `STEPS.SYNTH_DESIGN.ARGS.*` properties from `[synth]`, runs
`synth.pre` hooks, then `reset_runs`, `launch_runs -jobs N` and `wait_on_runs`
on `synth_1`. It checks the run reached 100%, then `open_run synth_1` before
`synth.post` hooks and `write_checkpoint`, then closes the project, even in a
`make hw` session.

The `open_run` matters. The project run's own checkpoint leaves IP as black
boxes; the checkpoint written after `open_run` has them linked. This was found
in the Phase 0 spikes.

### opt, place, phys_opt, route

The same template for all four: open the input checkpoint, pre hooks, the
command with an optional `-directive`, post hooks, write the checkpoint and
reports. opt always opens `synth.dcp`; place, phys_opt and route skip the open
in a `make hw` session.

### bitstream

Opens `route.dcp` (or a `DCP=` routed checkpoint) and runs `bitstream.pre`
hooks. It then runs `write_bitstream`, and for block design projects the final
XSA with `-include_bit`, then `bitstream.post` hooks. It reads no slack and
applies no Dutchman DRC rule. Negative slack alone does not stop it, and a
fatal DRC raised natively by `write_bitstream` fails the stage (see
[Timing, slack and DRC](#timing-slack-and-drc)).

## The contract between stages

The runner treats each stage as a function from input files to output files:

- Before a stage runs, its declared outputs are deleted.
- After it runs, it succeeded only if Vivado exited 0, the stage's own
  `DUTCHMAN: <run-id> <stage> complete` marker is in this run's log, **and**
  every declared product exists. A hand replay prints no such marker, so it
  cannot pass for a run.
- Each stage's result is recorded atomically under `evidence/`, with its
  inputs, outputs and metrics, separately for stages that shared a process.
- A single stage run (`make route`) is blocked, before anything is written,
  unless the predecessor's latest record is a current success (or `DCP=`
  supplies the input). The message names the earlier stage to run.
- A `make hw` session is one driver whose declared outputs are every selected
  stage's outputs, so the same rule covers the whole run.

So the files in `build/` mean what they say. A missing, corrupt, failed or
mismatched record never qualifies a file for reuse. Phase 2 compares no
source content or settings, and `make hw` always reruns every enabled stage;
skipping unchanged stages is Phase 3.

## One session for make hw

`make hw` writes a run-specific driver, `scripts/<run-id>/hw.tcl`, and runs it
in one batch Vivado, logging to `logs/<run-id>/hw.log`. The driver sets
`dutchman_chain` and sources each enabled standalone stage script in order,
printing a marker before and after each:

```tcl
set dutchman_chain 1
puts "DUTCHMAN: <run-id> project starting"
source -notrace /work/examples/zybo_demo/build/blinky/scripts/project.tcl
puts "DUTCHMAN: <run-id> project complete"
puts "DUTCHMAN: <run-id> synth starting"
source -notrace /work/examples/zybo_demo/build/blinky/scripts/synth.tcl
puts "DUTCHMAN: <run-id> synth complete"
...
```

Each stage still writes its checkpoint and reports, so any stage can be rerun
on its own afterwards. What the session saves is the Vivado start-up and the
reopen of the design between stages: the project stays open from project to
synth, and the design stays open from opt through bitstream.

opt is the one stage that always reopens its input. synth works inside the
Vivado project, and in project mode `write_hw_platform -include_bit` looks for
the bitstream of the project's own `impl_1` run and fails. Closing the project
after synth and opening `synth.dcp` at opt means opt onward run outside the
project, exactly as single-stage runs do.

On a failure, Dutchman names the stage that was running from this run's
markers, and lists the stages verified before it. A per-stage run (with
`hw_session = "per_stage"`, or a single-stage target) uses
`scripts/<run-id>/<stage>.tcl` and `logs/<run-id>/<stage>.log`.

Measured with a clean `make hw` of the example projects on Vivado 2026.2
(Phase 1 baseline, before the Phase 2 evidence and report changes):

| Project | One process per stage | One session |
| --- | --- | --- |
| blinky | 250 s | 127 s |
| ps_gpio | 330 s | 234 s |

Both modes produced the same timing results. A large design can hold a lot
of memory through a long session; set `[build] hw_session = "per_stage"` to
run each stage in its own process instead.
