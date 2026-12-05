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

Tool install paths are machine-specific, so they never go in `dutchman.toml`.
Put them in an untracked `.dutchman.local.toml` beside the Makefile:

```toml
[tools]
install_root = "/tools/Xilinx"

# Optional: an explicit executable for one version
[tools.vivado]
"2026.2" = "/opt/other/Vivado/bin/vivado"
```

Or use environment variables, which win over the file:

| Variable | Meaning |
| --- | --- |
| `DUTCHMAN_XILINX_ROOT` | Install root for every version |
| `DUTCHMAN_VIVADO_2026_2` | Explicit `vivado` executable for 2026.2 |
| `DUTCHMAN_VITIS_2026_2` | Explicit `vitis` executable for 2026.2 |

The lookup order is described in {ref}`finding-the-executable`.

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
