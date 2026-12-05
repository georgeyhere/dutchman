# Stages and generated scripts

A build is a fixed sequence of stages. Each stage is one generated Tcl script
that writes its output to disk. Run on its own (`make place`), a stage starts
a fresh Vivado and reads the previous stage's output from disk. `make hw` runs
the stage scripts in one Vivado session instead, keeping the design open
between them (see [One session for make hw](#one-session-for-make-hw)).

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

    subgraph shared["shared per project"]
        project
        synth
        opt
    end
    subgraph attempt["per attempt: attempts/&lt;attempt&gt;/"]
        place
        phys_opt
        route
        bitstream
    end
```

| Stage | Make target | Reads | Writes |
| --- | --- | --- | --- |
| `project` | `make project` | the config and sources | `project/<name>.xpr`, plus `xsa/early.xsa` when there are block designs |
| `synth` | `make synth` | the `.xpr` | `synth/synth.dcp` |
| `opt` | `make opt` | `synth.dcp` | `opt/opt.dcp` |
| `place` | `make place` | `opt.dcp` | `attempts/<a>/place.dcp` |
| `phys_opt` | `make phys_opt` | `place.dcp` | `attempts/<a>/phys_opt.dcp` (only when `[phys_opt] enabled = true`) |
| `route` | `make route` | `phys_opt.dcp`, or `place.dcp` when phys_opt is off | `attempts/<a>/route.dcp` |
| `bitstream` | `make bit` | `route.dcp` | `attempts/<a>/<top>.bit`, plus `<name>.xsa` when there are block designs |

Each checkpoint stage also writes timing and utilization reports beside its
checkpoint. Route adds route status and DRC reports.

(build-folder)=
## The build folder

```text
build/<project>/
  .lock                                         per-project flock
  scripts/project.tcl, synth.tcl, opt.tcl       shared stage scripts
  scripts/<attempt>/place.tcl … bitstream.tcl   per-attempt stage scripts
  logs/<stage>.log, logs/<stage>.log.stdout
  logs/<attempt>/<stage>.log …
  project/<project>.xpr                         the Vivado project
  xsa/early.xsa                                 metadata-only XSA (block designs)
  synth/synth.dcp, synth_timing.rpt …
  opt/opt.dcp, opt_timing.rpt …
  attempts/<attempt>/place.dcp, phys_opt.dcp, route.dcp,
                     <stage>_<report>.rpt, <top>.bit, <project>.xsa
```

The default attempt is called `default`. `make place ATTEMPT=explore` writes
`attempts/explore/` and `scripts/explore/` beside it, starting from the same
shared `opt.dcp`.

## Anatomy of a generated script

Every script starts with the same header. This is the blinky place script from
the example, with the paths shortened:

```tcl
# Dutchman stage: place (attempt default)
# Project: blinky  (/work/examples/zybo_demo/blinky/dutchman.toml)
# Place from the opt checkpoint.
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source /work/examples/zybo_demo/build/blinky/scripts/default/place.tcl

set_param general.maxThreads 4
# In a chained make hw, the previous stage left this design open.
if {![info exists dutchman_chain]} {
    open_checkpoint /work/examples/zybo_demo/build/blinky/opt/opt.dcp
}

# Hook point place.pre
source /work/examples/zybo_demo/blinky/timing/report_before_place.tcl

place_design -directive ExtraNetDelay_high

# Hook point place.post: no hooks declared

file mkdir /work/examples/zybo_demo/build/blinky/attempts/default
write_checkpoint -force /work/examples/zybo_demo/build/blinky/attempts/default/place.dcp
report_timing_summary -file /work/examples/zybo_demo/build/blinky/attempts/default/place_timing.rpt
report_utilization -file /work/examples/zybo_demo/build/blinky/attempts/default/place_utilization.rpt
puts "DUTCHMAN: place finished"
```

The parts:

- **Header.** Which stage, which project and config, what the stage does, and
  how to rerun it by hand.
- **`set_param general.maxThreads`.** From `[build] jobs`, clamped by the
  adapter to what Vivado accepts.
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
- **Output.** `write_checkpoint`, then reports, then a `DUTCHMAN: … finished`
  marker.

## What each stage does

### project

Sets `board.repoPaths` (board repos must be set before a project is created),
creates the project for the part and optional `board_part`, sets the IP repo
paths, then:

1. runs `project.pre` hooks;
2. adds RTL, IP and constraints as one Tcl list each, constraints in the order
   declared;
3. sources each block design script, then finds the `.bd` files it created,
   validates, saves and generates each one, and adds a top-level wrapper made
   by `make_wrapper`. An exported script that returns a nonzero integer stops
   the build. A script that creates no block design is an error;
4. generates IP output products;
5. sets the top module, runs `project.post` hooks;
6. for block designs, writes `xsa/early.xsa` with
   `write_hw_platform -fixed`. This metadata-only XSA lets firmware build
   before synthesis finishes;
7. closes the project, unless it runs in a `make hw` session, where synth
   uses the open project.

### synth

Opens the `.xpr`, sets the `STEPS.SYNTH_DESIGN.ARGS.*` properties from
`[synth]`, runs `synth.pre` hooks, then `reset_runs`, `launch_runs -jobs N` and
`wait_on_runs` on `synth_1`. It checks the run reached 100%, then
`open_run synth_1` before `synth.post` hooks and `write_checkpoint`, then
closes the project, even in a `make hw` session.

The `open_run` matters. The project run's own checkpoint leaves IP as black
boxes; the checkpoint written after `open_run` has them linked. This was found
in the Phase 0 spikes.

### opt, place, phys_opt, route

The same template for all four: open the input checkpoint, pre hooks, the
command with an optional `-directive`, post hooks, write the checkpoint and
reports. opt always opens `synth.dcp`; place, phys_opt and route skip the open
in a `make hw` session.

### bitstream

Opens `route.dcp` and runs `bitstream.pre` hooks. Then, unless
`[quality] require_timing_met = false`, it applies the timing gate: it reads
the worst setup and hold slack, and stops with an error if either is negative
or if there are no constrained paths at all. Then `write_bitstream`, and for
block design projects the final XSA with `-include_bit`. Then
`bitstream.post` hooks.

## The contract between stages

The runner treats each stage as a function from input files to output files:

- Before a stage runs, its declared outputs are deleted.
- After it runs, it succeeded only if Vivado exited 0 **and** every declared
  output exists.
- A single stage run (`make route`) first checks that its inputs exist.
- A `make hw` session is one script whose declared outputs are every stage's
  outputs, so the same rule covers the whole run.

So the files in `build/` always mean what they say. If `route.dcp` is there,
the last route run succeeded. This contract is also what Phase 3's stage
skipping will build on.

## One session for make hw

`make hw` writes `scripts/<attempt>/hw.tcl` and runs it in one batch Vivado,
logging to `logs/<attempt>/hw.log`. The script sets `dutchman_chain` and
sources each enabled stage script in order:

```tcl
set dutchman_chain 1
puts "DUTCHMAN: project starting"
source -notrace /work/examples/zybo_demo/build/blinky/scripts/project.tcl
puts "DUTCHMAN: synth starting"
source -notrace /work/examples/zybo_demo/build/blinky/scripts/synth.tcl
...
puts "DUTCHMAN: hw finished"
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

On a failure, Dutchman names the stage that was running, from the
`DUTCHMAN: <stage> starting` and `finished` lines in the log.

Measured with a clean `make hw` of the example projects on Vivado 2026.2:

| Project | One process per stage | One session |
| --- | --- | --- |
| blinky | 250 s | 127 s |
| ps_gpio | 330 s | 234 s |

Both modes produced the same timing results. A large design can hold a lot
of memory through a long session; set `[build] hw_session = "per_stage"` to
run each stage in its own process instead.
