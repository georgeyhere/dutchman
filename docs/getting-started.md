# Getting started

## What you need

- Linux. The runner uses `flock` for its per-project lock.
- Python 3.11 or newer, or Python 3.10 with the `tomli` package. Dutchman has
  no other Python dependencies.
- GNU Make, since `dutchman.mk` is the interface you call.
- A sourced Vivado installation matching the project pin for hardware builds
  and previews. Vivado 2026.2 is qualified. Other versions produce a warning.
  See {doc}`tool-versions`.
  A hardware preview validates the installation without launching Vivado.
  Generating scripts, listing projects and running the tests need no Xilinx
  tools.

## Add Dutchman to a repository

Dutchman is meant to live inside your own repository, usually as a git
submodule at `./dutchman`. Your repository keeps the design: RTL, constraints,
block design scripts and one `dutchman.toml` per project. Dutchman keeps the
generic build logic.

For builds from the consumer root or via `make -C <consumer>`, use this
`Makefile`.

```make
include dutchman/dutchman.mk
DUTCHMAN_PROJECTS := prj/*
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
DUTCHMAN_PROJECTS := prj/*
```

`DUTCHMAN_PROJECTS` is a space-separated list of folders or globs that are
searched for `dutchman.toml` files. It defaults to `.`. `DUTCHMAN_ROOT`, the
consumer root, defaults to the folder of that Makefile. A Makefile that is
itself included by another one sets `DUTCHMAN_ROOT` and includes
`dutchman.mk` by a path its includer can resolve. The shipped example uses
the second form.

`MAKEFILE_LIST` joins entries with spaces, so `dutchman.mk` finds its own
entry and the top-level Makefile by testing which text names an existing file.
If an unrelated file makes that ambiguous, for example one whose name spans
two entries, Make stops with a `dutchman.mk:` error naming the candidates.
Set `DUTCHMAN_ROOT` to the consumer root, or include `dutchman.mk` by a path
that names only one of them. Native Make runs from space-containing paths are not yet qualified
on Vivado (see {doc}`roadmap`).

## Tell Dutchman where the tools are

Create `setup.env` in your consumer root once, with the vendor settings
script for the release in `dutchman.toml`:

```sh
cat > setup.env <<'EOF'
source "/path/to/Xilinx/2026.2/Vivado/settings64.sh"
EOF
# Source it in each new shell.
source ./setup.env
make check GOAL=hw
```

Keep `setup.env` out of Git. Dutchman reads `XILINX_VIVADO` and
`XILINX_VITIS` from the shell. It never executes your setup file.

For the Dutchman checkout itself, create `setup.env` at its root the same way.
The shipped example can then be checked from that directory with
`make -C examples/zybo_demo check GOAL=hw PROJECT=blinky`.

When migrating, replace `.dutchman.local.toml` and Dutchman-specific tool
path overrides with the sourced setup. Old files are ignored and left
untouched. The vendor roots must be absolute. An unsourced shell can still
list projects, generate Tcl and run the tool-free suite.

## First build

Once `setup.env` is sourced in your consumer root, run through the flow step
by step:

```sh
make list                        # discover projects without Xilinx tools
make check GOAL=hw               # verify manifest, inputs, workspace and Vivado
make hw DRYRUN=1                 # preview planned steps without writing
make hw                          # run every enabled stage in one Vivado session
make route                       # rerun routing alone from the placed checkpoint
```

While a stage runs, Vivado's output appears in the terminal as it is written.
Dutchman adds a line when each stage starts and finishes, with the time it
took. If Vivado prints nothing for 30 seconds, a line says which stage is still
running and for how long. The same output is kept in the run's log folder.

## Make targets

| Target | Does |
| --- | --- |
| `make list` | Lists the projects found under `DUTCHMAN_PROJECTS`, and any malformed manifests |
| `make check` | Validates the `GOAL` (default `all`; also `hw`, `sw` or a stage), configuration, tool locations and the workspace. Starts no process |
| `make tcl` | Writes the standalone stage scripts without running any tool. `make generate` is an alias |
| `make project`, `synth`, `opt`, `place`, `phys_opt`, `route`, `bit` | Runs that one stage in a fresh Vivado from the previous stage's recorded result, or from `DCP=` |
| `make hw` | Runs every enabled stage in order, in one Vivado session (`[build] hw_session = "per_stage"` for one process per stage) |
| `make clean` | Removes the Dutchman-owned output of the selected projects. Needs no tools |

`sw`, `all` and `status` are reserved. They print which phase brings them and
exit. `make sim` and `make test` are not Make targets yet.

Variables you can pass on the command line:

| Variable | Meaning |
| --- | --- |
| `PROJECT=<name>` or `PROJECT=all` | Which projects to act on. With one project, no name is needed. |
| `DUTCHMAN_DEFAULT_PROJECT=<name>` | Project used when `PROJECT` is empty and there are several |
| `DUTCHMAN_BUILD_DIR=<dir>` | Build root (default `<consumer root>/build`). Use a second root to keep a second set of results |
| `DCP=<file>` | Start one stage (`opt`, `place`, `phys_opt`, `route` or `bit`) of one project from an explicit checkpoint. See {doc}`stages` |
| `XSA=<file>` | Hardware platform for the later `sw` target. Parsed and path-checked now; `sw` is not built yet |
| `GOAL=<goal>` | What `make check` validates |
| `DRYRUN=1` | Preview the command. Python resolves and validates it, shows the stages or file changesned steps and writes, locks and launches nothing. A blocked preview exits nonzero |
| `DUTCHMAN_CALLER_DIR=<dir>` | Folder that relative `DCP=`, `XSA=` and `DUTCHMAN_BUILD_DIR` resolve from (default: make's working folder) |
| `DUTCHMAN_PYTHON=<python>` | Python to use (default: the first of `python3.12`, `python3.11`, `python3`) |

`ATTEMPT=` is obsolete. It is refused, even when empty or set in the
environment, with migration guidance: each build root keeps one active result
per stage, so use `DUTCHMAN_BUILD_DIR=build/<name>` for a second set.

Relative `DCP=`, `XSA=` and `DUTCHMAN_BUILD_DIR` paths resolve from make's
working folder: where you ran make, or the `-C` folder with `make -C`. Dutchman
never uses an inherited `PWD`. Absolute paths always work.

Dutchman writes only into build folders it owns. It refuses an unmarked folder
that has content, symlink escapes, overlap with your sources, and a second
writer of the same project.

## When a stage fails

Dutchman prints the failed stage, what was verified before it, the log, the
generated script and driver, and a replay command:

```text
dutchman: blinky: hw FAILED at route (<reason>)
  verified before the failure: project, synth, opt, place, phys_opt
  stage:  route
  log:    /work/build/blinky/logs/<run-id>/hw.log
  script: /work/build/blinky/scripts/route.tcl
  driver: /work/build/blinky/scripts/<run-id>/hw.tcl
  replay: cd … && /tools/Xilinx/2026.2/Vivado/bin/vivado -mode batch ...
  (a replay is diagnostic; rerun the make target to record a result)
```

Each invocation gets its own `<run-id>`, so logs and drivers from different
runs are never overwritten. A single-stage run names its log
`logs/<run-id>/<stage>.log`. A replay never records a result.

When the route stage ran, the failure output and the success summary also
print the route WNS and WHS and the paths of the timing, route status and DRC
reports. Every generated script starts with a comment holding its rerun
command.

## Run the tests

```sh
python3 -m unittest discover -s tests -t tests
```

The tests need no Xilinx tools. With `tclsh` installed, the quoting and script
checks also run against real Tcl (see {ref}`testing-without-vivado`).
