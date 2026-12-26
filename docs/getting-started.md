# Getting started

## What you need

- Linux. The runner uses `flock` for its per-project lock.
- Python 3.11 or newer, or Python 3.10 with the `tomli` package. Dutchman has
  no other Python dependencies.
- GNU Make, since `dutchman.mk` is the interface you call.
- Vivado 2026.2 to actually build. Generating scripts, listing projects and
  running the tests need no Xilinx tools.

## Add Dutchman to a repository

Dutchman is meant to live inside your own repository, usually as a git
submodule at `./dutchman`. Your repository keeps the design: RTL, constraints,
block design scripts and one `dutchman.toml` per project. Dutchman keeps the
generic build logic.

A minimal consumer `Makefile`:

```make
HERE := $(dir $(abspath $(lastword $(MAKEFILE_LIST))))
DUTCHMAN_PROJECTS := prj/*
include $(HERE)dutchman/dutchman.mk
```

`HERE` makes the include work with `make -f <path>` or `make -C <dir>` from any
folder. `DUTCHMAN_PROJECTS` is a space-separated list of folders or globs that
are searched for `dutchman.toml` files. It defaults to `.`.

## Tell Dutchman where the tools are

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

For the Dutchman checkout itself, copy `setup.env.example` from its root.
The shipped example can then be checked from that directory with
`make -C examples/zybo_demo check GOAL=hw PROJECT=blinky`.

When migrating, replace `.dutchman.local.toml` and Dutchman-specific tool
path overrides with the sourced setup. Old files are ignored and left
untouched. The vendor roots must be absolute. An unsourced shell can still
list projects, generate Tcl and run the tool-free suite.
## Make targets

| Target | Does |
| --- | --- |
| `make list` | Lists the projects found under `DUTCHMAN_PROJECTS` |
| `make generate` | Writes the stage scripts without running any tool |
| `make project`, `synth`, `opt`, `place`, `phys_opt`, `route`, `bit` | Runs that one stage from the previous stage's output |
| `make hw` | Runs every stage in order, in one Vivado session (`[build] hw_session = "per_stage"` for one process per stage) |
| `make clean` | Empties the project's build folder |

`sw`, `all` and `status` are reserved. They print which phase brings them and
exit.

Variables you can pass on the command line:

| Variable | Meaning |
| --- | --- |
| `PROJECT=<name>` or `PROJECT=all` | Which projects to act on. With one project, no name is needed. |
| `DUTCHMAN_DEFAULT_PROJECT=<name>` | Project used when `PROJECT` is empty and there are several |
| `ATTEMPT=<name>` | Keep place, phys_opt, route and bitstream outputs under that attempt name (default `default`) |
| `DUTCHMAN_BUILD_DIR=<dir>` | Build folder (default `<consumer root>/build`) |
| `DUTCHMAN_PYTHON=<python>` | Python to use (default: the first of `python3.12`, `python3.11`, `python3`) |

## When a stage fails

Dutchman prints the stage's log path and the exact command to rerun the script
by hand:

```text
dutchman: blinky: route FAILED (exit status 1)
  log:    /work/build/blinky/logs/default/route.log
  rerun:  cd /work/build/blinky/logs/default && /tools/Xilinx/2026.2/Vivado/bin/vivado -mode batch ...
```

A failed `make hw` session logs to `logs/<attempt>/hw.log` and also prints
`stage:` with the stage that was running.

Every generated script also starts with a comment that holds a rerun command,
so you can open the script, read exactly what Vivado was asked to do, and run
it yourself.

## Run the tests

```sh
python3 -m unittest discover -s tests -t tests
```

The tests need no Xilinx tools. With `tclsh` installed, the quoting and script
checks also run against real Tcl (see {ref}`testing-without-vivado`).
