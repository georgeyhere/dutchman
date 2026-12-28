# Getting started

## What you need

- Linux. The runner uses `flock` for its per-project lock.
- Python 3.11 or newer, or Python 3.10 with the `tomli` package. Dutchman has
  no other Python dependencies.
- GNU Make, since `dutchman.mk` is the interface you call.
- For execution, a shell that can run `vivado` by name. Generation and previews
  work without Vivado. See {doc}`tool-versions`.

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
make clean DUTCHMAN_BUILD_DIR=trial
make build DUTCHMAN_BUILD_DIR=trial STOP=place
make build DUTCHMAN_BUILD_DIR=other START=route STOP=bit DCP=/data/place.dcp
```

Clean removes the recipe and local results for the selected project in that root.
Run clean and build separately so they cannot race under parallel Make.
A later start requires a current local predecessor or a compatible external
checkpoint for the first stage. Synthesis needs a local project. A build uses one Vivado session for the entire selected range.
Inspect `build/<project>/scripts/build.tcl` to see the exact commands.
The old `hw` and single-stage commands remain
available for compatibility and leave the saved selection alone.

## Make targets

| Target | Does |
| --- | --- |
| `make list` | Lists the projects found under `DUTCHMAN_PROJECTS`, and any malformed manifests |
| `make generate` | Saves a recipe and writes one build.tcl without Vivado |
| `make build` | Generates and runs a new recipe or repeats the saved one |
| `make help` | Lists the targets, the flags each one accepts and example commands |
| `make clean` | Removes the Dutchman-owned output of the selected projects. Needs no tools |

`sw`, `all`, `status` and `test` are planned for later phases and are not Make
targets in `dutchman.mk` yet (so they will not override your own Makefile
recipes).

The following variables are available on the command line.

| Variable | Meaning |
| --- | --- |
| `PROJECT=<name>` or `PROJECT=all` | Which projects to act on. With one project, no name is needed. |
| `DUTCHMAN_DEFAULT_PROJECT=<name>` | Project used when `PROJECT` is empty and there are several |
| `DUTCHMAN_BUILD_DIR=<dir>` | Build root (default `<consumer root>/build`). Use a second root to keep a second set of results |
| `START`, `STOP` | First and last stage, inclusive |
| `DCP=<file>` | Start one stage (`opt`, `place`, `phys_opt`, `route` or `bit`) of one project from an explicit checkpoint. See {doc}`stages` |
| `XSA=<file>` | Hardware platform for the later `sw` target. Parsed and path-checked now; `sw` is not built yet |
| `DRYRUN=1` | Preview the command. Python resolves and validates it, shows the stages or file changes and writes, locks and launches nothing. A blocked preview exits nonzero |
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
