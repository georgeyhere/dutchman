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
| `vivado` | string | no | Optional release metadata. The shell selects the executable. |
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
| `rtl` | list of files, globs or `.f` filelists | `.v .sv .vh .svh .vhd .vhdl` and `.f` filelists |
| `constraints` | list of files or globs | `.xdc .tcl`, added in the order listed |
| `ip` | list of files or globs | `.tcl` scripts and `.xci .xcix` customizations, processed in order |
| `block_designs` | list | Each item is a path, or `{ script = "…", format = "exported" \| "authored" }` |

At least one of `rtl`, `ip` or `block_designs` is needed. Globs expand relative
to the manifest's folder, so glob metacharacters such as `[...]` in the project
directory path do not interfere with pattern matching.

### Filelists (`.f`)

Any HDL list (`[sources] rtl`, `[sim.*] rtl`, `[sim.*] testbench`) may point
to `.f` filelists. Dutchman expands `.f` files in Python before generating tool
recipes so Vivado and simulators receive the exact same ordered file list:

- Paths inside a `.f` file resolve relative to that `.f` file's own folder.
- `#` and `//` comments, blank lines, globs and nested `.f` files (`-f`, `-F`
  or bare `*.f`, with cycle detection) are supported.
- `+incdir+<dir>` lines add include directories for Vivado (`include_dirs`)
  and Verilator (`-I`).

### Standalone IP

```toml
[sources]
top = "top"
rtl = ["rtl/*.sv"]
ip = ["ip/clock.tcl", "ip/fifo.xci", "ip/other.xcix"]
```

Dutchman copies `.xci` and `.xcix` files into the workspace before
`import_ip`. Each `.tcl` file is a trusted consumer script sourced at global
scope in the open project. Create exactly one IP with a unique module name
and configure it there. For example, `ip/clock.tcl` might contain the following.

```tcl
create_ip -name clk_wiz -vendor xilinx.com -library ip -module_name clock_0
set_property CONFIG.PRIM_IN_FREQ 125.000 [get_ips clock_0]
```

Use the default project IP location. Omit `-dir` and leave output generation
to Dutchman. The template checks the new IP and its path after the script
returns. Scripts can execute arbitrary Tcl, so review them before building.
Instantiate `clock_0` directly from RTL. An IP script needs no block design.

After changing a customization, include the project stage in the next build
with `make build START=project`. A later start reuses existing inputs.

### Block designs

Block design `format`:

- `"exported"` (default): a script written by `write_bd_tcl`. A nonzero
  integer result stops the build.
- `"authored"`: a hand-written script. Its result is ignored.

Either way, the script must create at least one block design.

## `[build]`

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `jobs` | integer ≥ 1 | 4 | `launch_runs -jobs`, and `general.maxThreads` clamped to 1–8 |
| `hw_session` | `"single"` or `"per_stage"` | `"single"` | Legacy compatibility setting. Both values use one session. |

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

## `[platform]` and `[apps.*]`

```toml
[platform]
cpu = "ps7_cortexa9_0"    # required
os = "standalone"         # default

[platform.bsp]
standalone_stdout = "ps7_uart_1"

[apps.hello]
sources = ["sw/hello/*.c"]   # required: .c .h .cpp .cc .hpp .s .S
include = ["sw/include"]
```

All apps share the standalone domain and BSP. Paths resolve from the
manifest folder. Include directories become Vitis user include directories.
Custom `cflags` are unsupported. Remove any persistent `[platform] xsa` entry
and use `make build FLOW=sw XSA=<file>` for an external handoff.

## `[sim.*]`

Declare one or more testbench sets under `[sim.<name>]` for `make test`:

```toml
[sim.led_ctrl]
simulator = "verilator"        # "verilator" or "xsim"
top = "tb_led_ctrl"            # required testbench top module
rtl = ["rtl/common/common.f", "rtl/led_ctrl/led_ctrl.f"]  # optional; defaults to [sources] rtl
testbench = ["sim/axil_bfm.svh", "sim/tb_led_ctrl.sv"]    # required; never synthesized
include = ["sim"]              # optional extra include directories
tests = ["reset", "magic", "scratch", "leds", "slverr"]   # optional; omit for single-run benches
timeout_s = 30                 # optional per-test wall-clock timeout (default 60)

[sim.led_ctrl.regressions]
smoke = ["reset", "magic", "leds"]
```

- When `tests` is declared, Dutchman compiles once per set and runs each
  selected case with `+TEST=<case>` and `+SEED=<seed>`, expecting
  `DUTCHMAN: PASS <case>` in stdout.
- When `tests` is omitted, the bench runs once and must emit `DUTCHMAN: PASS`.
- Passing `WAVES=1` enables simulator waveform support: Verilator compiles
  with `--trace-fst --trace-structs` and writes `waves.fst` via `+WAVES=<path>`;
  Vivado XSim elaborates with `-debug typical`, logs signals via
  `log_wave -recursive *`, and writes a native Vivado `waves.wdb` database.

## Tool locations

Put the selected tools (`vivado`, `vitis`, `verilator`, and/or `xsim`) on
`PATH` before building or running simulations. See {doc}`getting-started` for
setup and migration.
