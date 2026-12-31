# Getting started

## What you need

- Linux. The runner uses `flock` for its per-project lock.
- Python 3.11 or newer, or Python 3.10 with the `tomli` package. Dutchman has
  no other Python dependencies.
- GNU Make, since `dutchman.mk` is the interface you call.
- For execution, put `vivado` on `PATH` for hardware and `vitis` for firmware.
  Generation and previews work without vendor tools. See {doc}`tool-versions`.

## Add Dutchman to a repository

Dutchman is meant to live inside your own repository, usually as a git
submodule at `./dutchman`. Your repository keeps the design: RTL, constraints,
block design scripts and one `dutchman.toml` per project. Dutchman keeps the
generic build logic.

For builds from the consumer root or via `make -C <consumer>`, use this
`Makefile`.

```make
include dutchman/dutchman.mk
PROJECTS := prj/*
```

If you also invoke `make -f <consumer>/Makefile` from another directory,
use the following form instead. Make resolves a plain relative include
from the caller's directory. This include reads the Makefile's own path
from `MAKEFILE_LIST` with spaces protected, so it works through
`make -C <dir>` or `make -f <path>` from any folder, including a path that
contains spaces or apostrophes. Make it the first line of your top-level
Makefile, before any other `include`. Paths containing `|` are not supported:
the line uses `|` to carry spaces, and such a path can resolve to the wrong
folder without an error.

```make
include $(subst |,\ ,$(dir $(patsubst |%,%,$(subst $() ,|,$(MAKEFILE_LIST)))))dutchman/dutchman.mk
PROJECTS := prj/*
```

`PROJECTS` is a space-separated list of folders or globs that are
searched for `dutchman.toml` files. It defaults to `.`. `ROOT`, the
consumer root, defaults to the folder of that Makefile. A Makefile that is
itself included by another one sets `ROOT` and includes
`dutchman.mk` by a path its includer can resolve. The shipped example uses
the second form.

`MAKEFILE_LIST` joins entries with spaces, so `dutchman.mk` finds its own
entry and the top-level Makefile by testing which text names an existing file.
If an unrelated file makes that ambiguous, for example one whose name spans
two entries, Make stops with a `dutchman.mk:` error naming the candidates.
Set `ROOT` to the consumer root, or include `dutchman.mk` by a path
that names only one of them. Native Make runs from space-containing paths are not yet qualified
on Vivado (see {doc}`roadmap`).

## Set up the consumer shell

Choose your Vivado release and source its settings before launching a build.
For example, keep this in a local, untracked `setup.env`.

```sh
source "/path/to/Vivado/settings64.sh"
```

Dutchman inherits your environment and invokes `vivado` through `PATH`.
It does not read your setup file, search installations or check tool versions.

## First build

Once `setup.env` is sourced in your consumer root, run through the flow step
by step:

```sh
make list                        # discover projects without Xilinx tools
make build DRYRUN=1                 # verify manifest, inputs, workspace and stage selection without writing
make build                       # run the saved range or all enabled stages
make build START=route STOP=route  # rerun routing alone
```

Vivado's output appears in the terminal as it is written. The same output is
kept in the run's log folder.

## Build recipes

```sh
make generate STOP=synth
make build
make build START=opt STOP=route
make build START=bit
```

Bounds are inclusive in the order `project synth opt place phys_opt route bit`.
Disabled stages are skipped and cannot be selected as endpoints. A new recipe
defaults to `project` through `bit`. Supplying either bound replaces the whole
recipe. Use `make build START=project` to return to a full build.

Each workspace saves the bounds and optional absolute checkpoint path in
`scripts/recipe.json`. A plain build repeats that selection using current
configuration and regenerated Tcl. It runs every selected stage again.
Repeat any nondefault project and build root on both commands. A preview
with `DRYRUN=1` leaves the recipe untouched.

```sh
make clean BUILD_DIR=trial
make build BUILD_DIR=trial STOP=place
make build BUILD_DIR=other START=route STOP=bit DCP=/data/place.dcp
```

Clean removes the recipe and local results for the selected project in that root.
Run clean and build separately so they cannot race under parallel Make.
A later start requires a current local predecessor or a compatible external
checkpoint for the first stage. Synthesis needs a local project. A build uses one Vivado session for the entire selected range.
Inspect `build/<project>/scripts/build.tcl` to see the exact commands.
The old `hw` and single-stage commands remain
available for compatibility and leave the saved selection alone.

## Standalone firmware

Put `vitis` on `PATH` for software execution. Configure the processor, BSP
and applications in {doc}`configuration`. For a block design, build through
project creation to hand the early XSA to Vitis.

```sh
make build FLOW=all STOP=project
make generate FLOW=sw APP=hello
make build
make clean FLOW=sw APP=hello
```

`FLOW=all` runs hardware first and stops on failure. Projects without apps
skip Vitis. `FLOW=sw` runs only Vitis. A plain build reuses the saved flow
and selection. `FLOW=hw` explicitly selects hardware again.

`BUILD_DIR` controls the root of the entire build including
`<project>/vitis/`. Use `make build FLOW=sw XSA=/data/design.xsa` to supply
a handoff from outside this project's workspace. With `make generate` the
override applies to the next plain build. Subsequent builds return to
`xsa/early.xsa`. A change in the handoff or shared platform settings replaces
the Vitis workspace, including previously built apps. Keep original sources
outside it. Use a fresh build root for older unmanaged Vitis workspaces.

`make clean FLOW=sw` removes the Vitis workspace, script, log and software
results. `APP=` limits cleanup to one application. `make clean FLOW=hw`
removes hardware outputs including the early XSA. `make clean FLOW=sim`
removes simulation outputs. Unqualified clean removes all three.

## Simulation

Configure `[sim.<name>]` sets in `dutchman.toml` (see {doc}`configuration`)
and put `verilator` or Vivado's `xvlog`/`xelab`/`xsim` on `PATH`:

```sh
make test DRYRUN=1
make test
make test SIM=led_ctrl REGRESSION=smoke
make test SIM=led_ctrl TEST=scratch SEED=42 WAVES=1
make test SIM=led_ctrl SIMULATOR=xsim
make generate FLOW=sim SIM=led_ctrl
```

`make test` writes a standalone per-simulator recipe (`build/<project>/scripts/sim_verilator.py`
and/or `scripts/sim_xsim.py`), compiles once per set, runs every selected testcase
with timeout and verdict checking, and prints a copy-pasteable replay command on failure.

## Make targets

| Target | Does |
| --- | --- |
| `make list` | Lists discovered projects and malformed manifests |
| `make generate` | Saves the selection and writes the requested scripts without launching tools |
| `make build` | Generates and runs a new recipe or repeats the saved one |
| `make test` | Generates per-simulator `scripts/sim_<tool>.py` and runs selected simulation sets/cases |
| `make help` | Lists the targets, the flags each one accepts and example commands |
| `make clean` | Removes the Dutchman-owned output of the selected projects. Needs no tools |

The following variables are available on the command line.

| Variable | Meaning |
| --- | --- |
| `PROJECT=<name>` or `PROJECT=all` | Which projects to act on. With one project, no name is needed. |
| `DEFAULT_PROJECT=<name>` | Project used when `PROJECT` is empty and there are several |
| `BUILD_DIR=<dir>` | Build root (default `<consumer root>/build`). Use a second root to keep a second set of results |
| `START`, `STOP` | First and last stage, inclusive |
| `DCP=<file>` | Start one stage (`opt`, `place`, `phys_opt`, `route` or `bit`) of one project from an explicit checkpoint. See {doc}`stages` |
| `FLOW=hw`, `sw`, `sim` or `all` | Select hardware, software, simulation (for `generate`/`clean`) or all |
| `APP=<name>` | Select one app with `FLOW=sw` |
| `XSA=<file>` | External handoff for one project with `FLOW=sw` |
| `SIM=<set>` | Select one `[sim.<set>]` testbench for `make test` |
| `TEST=<case>` | Select one testcase inside a simulation set |
| `REGRESSION=<name>` | Run a named regression list inside `SIM=<set>` |
| `SEED=<int>` | Simulation random seed (default `1`) |
| `SIMULATOR=verilator` or `xsim` | Override the testbench's default simulator |
| `WAVES=1` | Enable waveform dumping during simulation |
| `DRYRUN=1` | Preview the command. Python resolves and validates it, shows the stages or file changes and writes, locks and launches nothing. A blocked preview exits nonzero |
| `CALLER_DIR=<dir>` | Folder that relative `DCP=`, `XSA=` and `BUILD_DIR` resolve from (default: make's working folder) |
| `PYTHON=<python>` | Python to use (default: the first of `python3.12`, `python3.11`, `python3`) |

`ATTEMPT=` is obsolete. It is refused, even when empty or set in the
environment, with migration guidance: each build root keeps one active result
per stage, so use `BUILD_DIR=build/<name>` for a second set.

Relative `DCP=`, `XSA=` and `BUILD_DIR` paths resolve from make's
working folder: where you ran make, or the `-C` folder with `make -C`. Dutchman
never uses an inherited `PWD`. Absolute paths always work.

Dutchman writes only into build folders it owns. It refuses an unmarked folder
that has content, symlink escapes, overlap with your sources, and a second
writer of the same project.

## When a stage fails

Dutchman prints the failing stage, any earlier verified stages and the path
to `logs/vivado.log`. The next invocation replaces the log and console output.
The replay command executes the entire selected
range. It can overwrite products and does not record a successful build.
Use `make build START=route STOP=route` to rerun routing alone.

## Run the tests

```sh
python3 -m unittest discover -s tests -t tests
```

The tests need no Xilinx tools. With `tclsh` installed, the quoting and script
checks also run against real Tcl (see {ref}`testing-without-vivado`).
