# Stages and generated Tcl

`make generate` writes a single `scripts/build.tcl` for the selected range.
The script contains all Vivado operations. Its `::dutchman::cfg(stages)`
list controls which ones execute. Use `make build START=place STOP=route`
to run placement through routing.
The first stage opens its input from disk. Subsequent implementation stages
use the open design. The table also lists the legacy single-stage commands.

## The stage sequence

```{mermaid}
flowchart TB
    toml[("dutchman.toml<br/>+ sources")] --> project
    project -->|"project/&lt;name&gt;.xpr"| synth
    project -.->|"xsa/early.xsa<br/>(block designs only)"| fw["firmware<br/>(Vitis)"]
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

- **Slack.** After a route run Dutchman parses WNS, WHS, WPWS and whether
  timing constraints are met from `route/route_timing.rpt` and prints them with
  the report paths. Missing slack values show as `unavailable`, and an
  undetermined status shows as `unknown`.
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
root, `BUILD_DIR=<dir>`. `ATTEMPT=` and attempt folders no longer
exist.

```text
build/<project>/
  .dutchman-workspace, .lock                    ownership marker and writer lock
  scripts/build.tcl                             standalone Vivado recipe
  scripts/recipe.json                           saved bounds and optional DCP path
  logs/vivado.log, logs/vivado.stdout            active batch log and console output
  build.json                                    current stage results
  project/<project>.xpr                         the Vivado project
  xsa/early.xsa                                 metadata-only XSA (block designs)
  synth/synth.dcp, synth_timing.rpt …
  opt/opt.dcp, opt_timing.rpt …
  place/place.dcp, phys_opt/phys_opt.dcp, route/route.dcp
                                                reports alongside each checkpoint
  bit/<top>.bit, bit/<project>.xsa              bitstream and bit-inclusive XSA
```

Each invocation replaces the active logs. Save any logs you need before
running another build. Dutchman keeps no automatic archive.

Existing `evidence/` folders are ignored and remain in place until you clean.
To resume an older build without `build.json`, rebuild from project creation
or supply an external checkpoint in a separate build root.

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

```sh
make build START=route STOP=bit DCP=/data/placed.dcp
```

Supply a readable external checkpoint outside this workspace. Python checks
the path, including aliases to workspace files. It leaves the archive contents
to Vivado. After `open_checkpoint`, the script compares the part with the
project device. Starting at `phys_opt` or `route` also requires a fully placed
design. Starting at `bit` requires both full placement and full routing.
A preview cannot check those properties. External DCP contents are not
fingerprinted, so replacing the file at the saved path changes the next run.

## What each stage does

### project

Sets `board.repoPaths` (board repos must be set before a project is created),
creates the project for the part and optional `board_part`, sets
`ip_repo_paths` and runs `update_ip_catalog -rebuild` when IP repositories are
configured, clears stale workspace IP folders (`<name>.srcs/sources_1/ip`,
`<name>.gen/sources_1/ip` and `ip_staging`), then:

1. runs `project.pre` hooks;
2. adds RTL and processes standalone IP in manifest order. Vivado sources
   each `.tcl` customization and imports staged copies of `.xci` and `.xcix`
   files from `project/ip_staging/`. It then adds constraints in order.
3. sources each block design script, then finds the `.bd` files it created,
   validates, saves and generates each one, and adds a top-level wrapper made
   by `make_wrapper`. An exported script that returns a nonzero integer stops
   the build. A script that creates no block design is an error;
4. generates output products for all declared standalone IP inside the workspace;
5. sets the top module and runs `update_compile_order -fileset sources_1`,
   then runs `project.post` hooks;
6. for block designs, writes `xsa/early.xsa` with
   `write_hw_platform -fixed`. This metadata-only XSA lets firmware build
   before synthesis finishes;
7. keeps the project open for synthesis if selected and closes it otherwise.

### synth

Uses the open project or opens the `.xpr`, refreshes compile order with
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

The script runs pre hooks, the command with an optional `-directive`, post
hooks, checkpoint writing and reports. After synthesis, opt reopens the
linked checkpoint outside project mode. Later stages share the open design.

### bitstream

Uses the open routed design or opens a routed checkpoint and runs `bitstream.pre`
hooks. It then runs `write_bitstream`, and for block design projects the final
XSA with `-include_bit`, then `bitstream.post` hooks. It reads no slack and
applies no Dutchman DRC rule. Negative slack alone does not stop it, and a
fatal DRC raised natively by `write_bitstream` fails the stage (see
[Timing, slack and DRC](#timing-slack-and-drc)).

## The contract between stages

The runner checks local prerequisites before changing the workspace. It
records each selected stage as running, removes its declared products and
launches the batch script once. Each stage must emit ordered start and
completion markers for this run and produce nonempty files. An error
during routing can leave placement verified. The failing stage and all
later selected stages are recorded as failed.

A result is eligible for local reuse when its latest run succeeded, its
upstream links remain current and its required files have the recorded sizes.
Vivado rewrites the project file, so it only needs to be a nonempty regular file.
Same-size replacements are undetected. Source freshness
and automatic reuse are future work.
