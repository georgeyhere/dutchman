# Dutchman

A headless, modular build flow for Xilinx FPGA and SoC projects. Python reads
a `dutchman.toml`, validates it and writes one plain Tcl script per stage.
A single-stage target runs its stage in a fresh batch Vivado; `make hw` runs
every stage in one Vivado session. Linux only. Vivado 2026.2 qualified.

Status: Phase 1 (foundation). Stage scripts generate and run one at a time,
or chained by `make hw`. Skipping unchanged stages, named-attempt
status, firmware and the later modules come in Phases 2 to 4.

Full documentation, including the architecture, adapters, the example and
how to add a tool version, is in [`docs/`](docs/index.md) and builds with
Sphinx for Read the Docs (`pip install -r docs/requirements.txt && sphinx-build
docs docs/_build/html`).

## Use it from a project

```make
# Makefile in the consumer repo, with Dutchman as a submodule at ./dutchman
HERE := $(dir $(abspath $(lastword $(MAKEFILE_LIST))))
DUTCHMAN_PROJECTS := prj/*
include $(HERE)dutchman/dutchman.mk
```

Tell Dutchman where the tools are, in an untracked `.dutchman.local.toml`
beside the Makefile (or set `DUTCHMAN_XILINX_ROOT`):

```toml
[tools]
install_root = "/tools/Xilinx"
```

| Target | Does |
| --- | --- |
| `make list` | Lists the projects found under `DUTCHMAN_PROJECTS` |
| `make generate` | Writes the stage scripts without running any tool |
| `make project`, `synth`, `opt`, `place`, `phys_opt`, `route`, `bit` | Runs that one stage from the previous stage's output |
| `make hw` | Runs every stage in order, in one Vivado session (see below) |
| `make clean` | Empties the project's build folder |

`PROJECT=<name>` or `PROJECT=all` picks projects (one project needs no name;
`DUTCHMAN_DEFAULT_PROJECT` sets a default). `ATTEMPT=<name>` keeps place,
phys_opt, route and bitstream outputs for that attempt beside the others.

`make hw` runs a generated `scripts/<attempt>/hw.tcl`, which sources each
stage script in turn in one batch Vivado. Each stage still writes its
checkpoint and reports, but the design stays open from one stage to the next
instead of being closed and reopened, and Vivado starts once. The whole run
logs to `logs/<attempt>/hw.log`. For a design large enough that holding one
session through every stage costs too much memory, set

```toml
[build]
hw_session = "per_stage"   # default "single"
```

and `make hw` runs each stage in its own fresh Vivado instead, logging each
stage separately. Single-stage targets such as `make place` or
`make route ATTEMPT=x` always use a fresh process and open their input
checkpoint.

When a stage fails, Dutchman prints its log and the exact command to rerun the
script by hand (for a failed `make hw` session, also the stage that was
running). Every script also starts with that command in a comment.

## Config

See `examples/zybo_demo/*/dutchman.toml`. Tables: `[tools]`, `[device]`,
`[repositories]`, `[sources]`, `[build]`, `[project]`, `[synth]`, `[opt]`,
`[place]`, `[phys_opt]`, `[route]`, `[bitstream]`, `[quality]`, `[platform]`,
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
