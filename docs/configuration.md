# Configuration reference

Each project has one `dutchman.toml`. Paths in it are relative to the folder
that holds it, and may use globs (`rtl/**/*.sv`) where a list of files is
expected. Every problem in every config is reported together before any tool
starts: unknown keys (with a "did you mean" hint), wrong types, missing files,
patterns that match nothing, and unsupported extensions.

The schema lives in `dutchman/shared/config.py`. If this page and the code ever
disagree, the code is right.

## Top level

| Key | Type | Required | Meaning |
| --- | --- | --- | --- |
| `name` | string | yes | Project name. Starts with a letter; letters, digits, `_` and `-`. Must be unique in the consumer repo. Names the build folder and `.xpr`. |
| `description` | string | no | Shown nowhere yet; for people reading the config |

## `[tools]`

| Key | Type | Required | Meaning |
| --- | --- | --- | --- |
| `vivado` | string | yes | Vivado version, such as `"2026.2"`. The sourced installation must match. Unqualified versions generate a warning. |
| `vitis` | string | no | Vitis version, for the firmware flow |

## `[device]`

| Key | Type | Required | Meaning |
| --- | --- | --- | --- |
| `part` | string | yes | FPGA part, such as `"xc7z020clg400-1"` |
| `board_part` | string | no | Board part, such as `"digilentinc.com:zybo-z7-20:part0:1.2"` |

## `[repositories]`

| Key | Type | Meaning |
| --- | --- | --- |
| `boards` | list of folders | Board file repositories, set as `board.repoPaths` |
| `ip` | list of folders | IP repositories, set as `ip_repo_paths` |

Each folder must exist.

## `[sources]`

| Key | Type | Meaning |
| --- | --- | --- |
| `top` | string, required | Top module name |
| `rtl` | list of files or globs | `.v .sv .vh .svh .vhd .vhdl` |
| `constraints` | list of files or globs | `.xdc .tcl`, added in the order listed |
| `ip` | list of files or globs | `.xci .xcix` (copied into the build workspace before `import_ip`; consumer files stay read-only) |
| `block_designs` | list | Each item is a path, or `{ script = "…", format = "exported" \| "authored" }` |

At least one of `rtl`, `ip` or `block_designs` is needed. Globs expand relative
to the manifest's folder, so glob metacharacters such as `[...]` in the project
directory path do not interfere with pattern matching.

Block design `format`:

- `"exported"` (default): a script written by `write_bd_tcl`. A nonzero
  integer result stops the build.
- `"authored"`: a hand-written script. Its result is ignored.

Either way, the script must create at least one block design.

## `[build]`

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `jobs` | integer ≥ 1 | 4 | `launch_runs -jobs`, and `general.maxThreads` clamped to 1–8 |
| `hw_session` | `"single"` or `"per_stage"` | `"single"` | How `make hw` runs the stages: in one Vivado session through a run-specific `hw.tcl` driver, or each in its own fresh Vivado. Single-stage targets always use a fresh process. See {doc}`stages`. |

## Step tables and hooks

`[project]`, `[synth]`, `[opt]`, `[place]`, `[phys_opt]`, `[route]` and
`[bitstream]` each take hooks:

```toml
[place]
hooks.pre = ["timing/before_place.tcl"]
hooks.post = ["timing/after_place.tcl", "timing/more.tcl"]
```

Hooks are `.tcl` files `source`d at that point in the stage script, in the
order listed, inside the same Vivado session.

| Table | Other keys |
| --- | --- |
| `[project]` | none |
| `[synth]` | Any of the synthesis options below |
| `[opt]`, `[place]`, `[route]` | `directive` |
| `[phys_opt]` | `directive`, `enabled` (default `false`) |
| `[bitstream]` | none |

`enabled` is only allowed on `[phys_opt]`. The other steps always run.

### Synthesis options

Each `[synth]` key maps to the run property
`STEPS.SYNTH_DESIGN.ARGS.<NAME>` on `synth_1`. Values may be strings, integers
or booleans.

`directive`, `flatten_hierarchy`, `gated_clock_conversion`, `bufg`,
`fanout_limit`, `retiming`, `fsm_extraction`, `keep_equivalent_registers`,
`resource_sharing`, `control_set_opt_threshold`, `no_lc`, `no_srlextract`,
`shreg_min_size`, `max_bram`, `max_uram`, `max_dsp`,
`max_bram_cascade_height`, `max_uram_cascade_height`, `cascade_dsp`,
`assert`, `more_options` (becomes `MORE OPTIONS`).

## Timing and DRC policy

There is no timing or DRC setting. Dutchman reports the route stage's worst
setup and hold slack (WNS and WHS) and keeps the timing, route status and DRC
reports. Negative slack alone does not stop `write_bitstream`. Vivado's own
fatal DRCs still do, and their error fails the bitstream stage. There is no
Dutchman waiver. See {doc}`stages`.

Obsolete keys are refused with migration guidance rather than ignored:
`[quality]` (including `require_timing_met`), `[attempts]` and `attempt`
or `attempts` under `[build]`.

## `[platform]` and `[apps.*]` (validated, used from Phase 4)

```toml
[platform]
cpu = "ps7_cortexa9_0"    # required
os = "standalone"         # default

[platform.bsp]
standalone_stdout = "ps7_uart_1"

[apps.hello]
sources = ["sw/hello/*.c"]   # required: .c .h .cpp .cc .hpp .s .S
include = ["sw/include"]
cflags = ["-O2"]
```

`[apps.*]` need a `[platform]` table. To point firmware at an external hardware
handoff instead of the local early XSA, prefer the one-call `make sw XSA=<file>`
override (Phase 4) rather than a persistent `[platform] xsa` entry.

## Tool locations

Keep version pins in `[tools]`. Source your local `setup.env` before
building. See {doc}`getting-started` for setup and migration.
