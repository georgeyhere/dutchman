# Dutchman

A headless, modular build flow for Xilinx FPGA and SoC projects. Python reads
a `dutchman.toml`, validates it and writes one plain Tcl script per stage.
A single-stage target runs its stage in a fresh batch Vivado; `make hw` runs
every stage in one Vivado session. Linux only. Vivado 2026.2 qualified.

Phase 2 supports hardware builds. Incremental reuse, status and firmware are future work.

Full documentation, including the architecture, adapters, the example and
how to add a tool version, is in [`docs/`](docs/index.md) and builds with
Sphinx for Read the Docs (`pip install -r docs/requirements.txt && sphinx-build
docs docs/_build/html`).

## Use it from a project

```make
# Makefile in the consumer repo, with Dutchman as a submodule at ./dutchman.
# These lines work through make -C and make -f, also from paths with spaces.
dutchman_sp := $(subst ,, )
dutchman_mf := $(patsubst |%,%,$(subst $(dutchman_sp),|,$(MAKEFILE_LIST)))
DUTCHMAN_ROOT := $(subst |,$(dutchman_sp),$(patsubst %/,%,$(dir $(abspath \
    $(if $(filter /%,$(dutchman_mf)),,$(subst $(dutchman_sp),|,$(CURDIR))/)$(dutchman_mf)))))
DUTCHMAN_PROJECTS := prj/*
include $(subst $(dutchman_sp),\ ,$(DUTCHMAN_ROOT))/dutchman/dutchman.mk
```

Copy the template into your consumer root once. Edit the quoted path to
point at the vendor settings script for the release in `dutchman.toml`.

```sh
cp dutchman/setup.env.example setup.env
# Edit setup.env, then source it in each new shell.
source ./setup.env
make check GOAL=hw
```

Keep `setup.env` out of Git. Dutchman reads `XILINX_VIVADO` and
`XILINX_VITIS` from the shell. It never executes your setup file.

| Target | Does |
| --- | --- |
| `make list` | Lists the projects found under `DUTCHMAN_PROJECTS`, and any malformed manifests |
| `make check` | Validates `GOAL` (default `all`; also `hw`, `sw` or a stage), tool locations and the workspace; starts nothing |
| `make tcl` | Writes the stage scripts without running any tool (`make generate` is an alias) |
| `make project`, `synth`, `opt`, `place`, `phys_opt`, `route`, `bit` | Runs that one stage from the previous stage's output |
| `make hw` | Runs every stage in order, in one Vivado session (see below) |
| `make clean` | Removes the Dutchman-owned output of the selected projects |

`PROJECT=<name>` or `PROJECT=all` picks projects (one project needs no name;
`DUTCHMAN_DEFAULT_PROJECT` sets a default). `DUTCHMAN_BUILD_DIR=<dir>` picks
the build root. Relative `DUTCHMAN_BUILD_DIR`, `DCP=` and `XSA=` paths
resolve from make's working folder: the folder you ran make in, or the `-C`
folder with `make -C` (the rule make itself uses for `-f`). Dutchman never
uses an inherited `PWD`, which can be stale; set `DUTCHMAN_CALLER_DIR=<dir>`
to choose another folder, or give absolute paths. Append `DRYRUN=1` to any writer to see its ops
without writing, locking or launching anything; a blocked preview exits
nonzero. Dutchman writes only into build folders it owns and refuses
unmarked output, symlink escapes, overlap with sources and a second writer
of the same project.

Each project keeps one active result per stage under `build/<project>/`
(`synth/`, `opt/`, `place/`, `phys_opt/`, `route/`, `bit/`). `ATTEMPT=` and
`[attempts]` tables are obsolete and refused: use a separate build root to
keep a second set of results. `DCP=<file>` replaces one stage's input for one
project (`opt`, `place`, `phys_opt`, `route` or `bit`). The checkpoint must lie
outside that project's workspace in the selected build root, match
`[device] part` and be at least unplaced (opt, place), placed (phys_opt,
route) or routed (bit). Dutchman reads its metadata to reject mismatches
early, and the generated `scripts/dcp/<stage>.tcl` checks part and state
natively before changing the design. `phys_opt` needs `[phys_opt] enabled =
true`. A stage run from an explicit checkpoint does not certify local upstream
stages. `XSA=` is parsed and path-checked for the later `sw` target.

`make hw` runs a generated `scripts/hw.tcl`, which sources each
stage script in turn in one batch Vivado. Each stage still writes its
checkpoint and reports, but the design stays open from one stage to the next
instead of being closed and reopened, and Vivado starts once. The whole run
logs to `logs/hw.log`. For a design large enough that holding one
session through every stage costs too much memory, set

```toml
[build]
hw_session = "per_stage"   # default "single"
```

and `make hw` runs each stage in its own fresh Vivado instead, logging each
stage separately. Single-stage targets such as `make place` or
`make route` always use a fresh process and open their input
checkpoint.

When a stage fails, Dutchman prints its log and the exact command to rerun the
script by hand (for a failed `make hw` session, also the stage that was
running). Every script also starts with that command in a comment.

## Config

See `examples/zybo_demo/*/dutchman.toml`. Tables: `[tools]`, `[device]`,
`[repositories]`, `[sources]`, `[build]`, `[project]`, `[synth]`, `[opt]`,
`[place]`, `[phys_opt]`, `[route]`, `[bitstream]`, `[platform]`,
`[apps.*]`. Each step table takes `directive` and `hooks.pre` / `hooks.post`
(Tcl files sourced at that point). Paths are relative to the `dutchman.toml`.
Unknown keys, missing files and wrong types are all reported before any tool
starts.

## Example

`examples/zybo_demo` is laid out like a consumer repo, with two Zybo Z7-20
demos that share `common/constr/zybo_leds.xdc`:

| Demo | What it builds |
| --- | --- |
| `blinky` | RTL only: an LED counter on the 125 MHz clock, with a place hook and phys_opt |
| `ps_gpio` | Block design: Zynq PS7 with UART1 and an AXI GPIO driving the LEDs, plus early and final XSA |

`ps_gpio` needs the
[Digilent board files](https://github.com/Digilent/vivado-boards) at
`examples/zybo_demo/deps/vivado-boards` (clone or symlink; it is git-ignored).
The scripts each demo generates are checked in under
`examples/zybo_demo/reference-tcl/` for reading.

```sh
make -C examples/zybo_demo list
make -C examples/zybo_demo hw PROJECT=blinky
```

## Tests

```sh
python3 -m unittest discover -s tests -t tests
```

They need no Xilinx tools (Python 3.11+, or 3.10 with `tomli`; `tclsh` makes
the quoting and script checks run against real Tcl).

## Layout

`dutchman/config.py` config schema · `discovery.py` projects and selection ·
`local.py` machine settings · `adapters/` one module per tool version ·
`tcl.py` the quoting function · `layout.py` build folder · `generate.py` one
template function per stage · `runner.py` tool process, log and lock ·
`cli.py` the entry point behind `dutchman.mk`.
