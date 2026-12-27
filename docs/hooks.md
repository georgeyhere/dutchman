# Custom Tcl hooks

Hooks let a consumer run design-specific Vivado Tcl at fixed points in any
stage—for example, floorplan pblocks, extra timing exceptions, debug-core
insertion or custom post-route checks—without editing Dutchman itself.

## How hooks work

Every stage table (`[project]`, `[synth]`, `[opt]`, `[place]`, `[phys_opt]`,
`[route]` and `[bitstream]`) accepts `hooks.pre` and `hooks.post`:

```toml
[place]
directive = "ExtraNetDelay_high"
hooks.pre = ["timing/pblocks.tcl"]
hooks.post = ["timing/report_clocks.tcl", "timing/check_placement.tcl"]
```

- Paths are relative to `dutchman.toml`, may use globs, and must end in `.tcl`.
- Dutchman emits one `source <path>` line per file, in the order listed, inside
  the stage's own generated script.
- Hooks run in the same Vivado process as the stage, so they see the live
  project or design already open in memory.
- Any Tcl error raised by a hook stops the stage immediately and marks that
  stage failed.

## What is open at each hook point

| Stage | `hooks.pre` runs when… | `hooks.post` runs when… |
| --- | --- | --- |
| `project` | Project is created, board/IP repos set, stale IP folders cleared; before sources and BDs are added | Top module set and compile order updated; before early XSA export and `close_project` |
| `synth` | Project is open, compile order refreshed and `synth_1` properties set; before `reset_runs` / `launch_runs` | `open_run synth_1` has linked IP; before `write_checkpoint synth.dcp` and reports |
| `opt` | `synth.dcp` is open; before `opt_design` | `opt_design` finished; before `write_checkpoint opt.dcp` and reports |
| `place` | `opt.dcp` is open (or still open in a `make hw` chain); before `place_design` | `place_design` finished; before `write_checkpoint place.dcp` and reports |
| `phys_opt` | `place.dcp` is open (only when `[phys_opt] enabled = true`); before `phys_opt_design` | `phys_opt_design` finished; before `write_checkpoint phys_opt.dcp` and reports |
| `route` | `phys_opt.dcp` (if enabled) or `place.dcp` is open; before `route_design` | `route_design` finished; before `write_checkpoint route.dcp` and reports |
| `bitstream` | `route.dcp` is open; before `write_bitstream` | `write_bitstream` (and final XSA for BDs) finished |

## Example 1: pre-place floorplan and extra constraints

Suppose you want to apply a floorplan XDC only during implementation—without
modifying `[sources] constraints` (which would force re-synthesis).

1. Create `timing/pblocks.tcl` beside a companion `timing/pblocks.xdc` in your
   project folder. Resolve companion files relative to `[info script]` so the
   hook works from any working directory:

   ```tcl
   # prj/controller/timing/pblocks.tcl
   set hook_dir [file dirname [file normalize [info script]]]
   set xdc [file join $hook_dir pblocks.xdc]
   if {![file exists $xdc]} {
       error "Missing floorplan constraints: $xdc"
   }
   read_xdc $xdc
   ```

2. Declare the hook in `dutchman.toml`:

   ```toml
   [place]
   directive = "ExtraNetDelay_high"
   hooks.pre = ["timing/pblocks.tcl"]
   ```

3. Generate scripts without launching Vivado and inspect the generated block:

   ```sh
   make generate PROJECT=controller
   ```

   `build/controller/scripts/place.tcl` now contains:

   ```tcl
   ################################################################################
   # Hook point place.pre
   # Generator: dutchman.vivado.script.Script.hooks
   ################################################################################
   source /work/consumer/prj/controller/timing/pblocks.tcl
   ```

4. Preview and rerun just placement (reusing the existing `opt.dcp`):

   ```sh
   make place PROJECT=controller DRYRUN=1
   make place PROJECT=controller
   ```

## Example 2: post-route custom check that fails loudly

Because Dutchman imposes no timing or DRC thresholds, a consumer that wants a
project-specific release check (for example, failing on unrouted nets or
requiring a minimum slack on one clock) can enforce it in a `route.post` or
`bitstream.pre` hook:

```tcl
# prj/controller/timing/check_clocks.tcl
set wns [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -setup]]
if {$wns eq ""} {
    error "No constrained setup paths found"
}
if {$wns < 0.0} {
    error "Setup timing failed in consumer hook: WNS = $wns ns"
}
```

```toml
[route]
hooks.post = ["timing/check_clocks.tcl"]
```

When the hook calls `error`, Vivado exits nonzero, Dutchman marks `route`
failed, preserves the log, and prints the exact replay command.

## Rules and good practice

- **Never write into consumer source folders.** Write any custom reports into
  the current stage folder (or `file dirname [get_property DIRECTORY ...]`)
  inside `build/<project>/`.
- **Resolve companion files via `[file dirname [info script]]`.** Batch Vivado
  runs with its working directory set to `build/<project>/logs/<run-id>/`, not
  your project folder.
- **Scoped validation applies to hooks.** `make route` validates `[route]`
  hooks without requiring unrelated `[project]` or disabled `[phys_opt]` hooks
  to exist; `make hw` and `make generate` validate every enabled stage's hooks.
- **Keep hooks deterministic.** Avoid relying on shell environment variables or
  files outside the consumer repository.
