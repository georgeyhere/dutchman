# Architecture

This page explains how Dutchman is put together: the rules it is built on, the
modules and what each one owns, and how a `make` command travels through them.
{doc}`modules` goes into each module in more detail, and {doc}`stages` covers
the build stages and the scripts they generate.

## The design rules

A handful of rules shape every module. Knowing them makes the code easy to
predict.

Python decides, Tcl does
: Python owns config parsing and validation, project discovery, stage
  selection, script generation and running the tools. Vivado only ever sees a
  finished Tcl script. There is no Tcl logic that reads the config.

One plain script per stage
: Each stage is one readable Tcl file with the Vivado commands written out.
  There is no shared library of Tcl procs to learn, so you can open
  `build/<project>/scripts/route.tcl` and see exactly what will happen.

Every stage leaves its result on disk
: Every stage writes its project or design checkpoint (`.dcp`), and every
  stage script opens its input from disk when run on its own, so a stage can
  be rerun alone, by Dutchman or by hand, in a fresh `vivado -mode batch`.
  `make hw` saves time by running the stage scripts in one Vivado session
  through a generated `hw.tcl`, which keeps the design open from one stage to
  the next (see the walk-through below). `[build] hw_session = "per_stage"`
  runs one process per stage instead.

Config values reach Tcl only through `dutchman/shared/tcl.py`
: A path with spaces, brackets or `$` signs can never change what a script
  does, because every value is turned into a Tcl word by one quoting function.

Tool installations match the project pin
: Vendor metadata verifies the sourced tool version before it runs. A pinned
  release outside the qualified set can run with a warning. See {doc}`tool-versions`.

Validate inputs before any tool starts
: Dutchman reports problems such as unknown keys, wrong types and missing
  required files before it starts the tool.

Design logic stays in the consumer
: Dutchman holds generic build logic. Your repository holds RTL, constraints,
  block design scripts and hooks. Machine paths and generated workspaces stay
  out of version control.

## Module map

The entry points sit beside the `dutchman/` package. The command line and
build coordination live at the package root. The `shared/` directory holds
project configuration, build directory management and result storage.
Vivado logic lives under `vivado/`.

| File | Owns |
| --- | --- |
| `dutchman.mk`, `dutchman.py` | Consumer targets and the Python entry point |
| `dutchman/cli.py` | Routes commands to listing, checking, preview or execution |
| `dutchman/arguments.py` | Parses a `BuildCommand` with the selected projects, build root, selectors and preview mode |
| `dutchman/shared/projects.py` | Discovers manifests and selects projects for `PROJECT=` |
| `dutchman/shared/config.py`, `shared/sources.py`, `shared/toml.py` | Validates the schema, resolves declared paths and reads TOML |
| `dutchman/build.py` | Checks all selected projects, previews the command and coordinates locked writes |
| `dutchman/shared/build_directory.py` | Verifies the ownership marker, locks the project directory and guards cleanup |
| `dutchman/shared/results.py` | Stores per-stage result records and retained run evidence |
| `dutchman/vivado/installation.py` | Checks the installation against the project pin and warns for unqualified versions |
| `dutchman/vivado/build.py` | Checks stage inputs and runs Vivado sessions |
| `dutchman/vivado/paths.py` | Names the Vivado inputs and outputs within a build directory |
| `dutchman/vivado/dcp.py`, `result_checks.py` | Checks explicit checkpoints and whether recorded stages are current |
| `dutchman/vivado/generate.py` | Calls stage templates, generates session drivers and writes scripts |
| `dutchman/vivado/project.py`, `synth.py`, `opt.py`, `place.py`, `phys_opt.py`, `route.py`, `bitstream.py` | Each renders one standalone stage script |
| `dutchman/vivado/script.py`, `ip.py` | Common Vivado script sections and standalone IP handling |
| `dutchman/shared/tcl.py`, `shared/files.py` | Quote Tcl values and publish generated text files atomically |
| `dutchman/shared/git.py`, `shared/process.py` | Record the consumer revision and format shell replay commands |
| `dutchman/vivado/reports.py` | Parses timing reports |
| `dutchman/vivado/console.py` | Shows Vivado's output and stage progress in the terminal |
| `dutchman/vivado/run.py` | Launches Vivado sessions and verifies each stage's markers and products |
| `dutchman/shared/errors.py` | Defines user-facing errors |

### Tool placeholders

The following packages reserve names for possible integrations. They contain
only docstrings and do not enable commands or require tool installations.
See {doc}`roadmap` for scheduled work and {doc}`adding-a-tool` for how a new
backend integrates.

- `icarus/`, `xsim/`, `verilator/` and `ghdl/` cover simulation and related checks.
- `yosys/` covers synthesis, `nextpnr/` placement and routing, and `icestorm/`
  iCE40 bitstream packing.
- `vitis/` covers embedded software builds.

## How the modules depend on each other

The main dependencies follow the command from Make through validation and
execution.

```{mermaid}
flowchart TD
    make["dutchman.mk"] --> entry["dutchman.py"]
    entry --> cli["cli.py"]
    cli --> arguments["arguments.py"]
    arguments --> projects["shared/projects.py"]
    projects --> config["shared/config.py"]
    config --> sources["shared/sources.py"]
    config --> toml["shared/toml.py"]
    cli --> build["build.py"]
    build --> directory["shared/build_directory.py"]
    build --> vivado["vivado/build.py"]
    vivado --> checks["vivado/dcp.py and result_checks.py"]
    vivado --> generate["vivado/generate.py"]
    vivado --> run["vivado/run.py"]
    generate --> stages["Vivado stage templates"]
    stages --> tcl["shared/tcl.py"]
    generate --> files["shared/files.py"]
    vivado --> installation["vivado/installation.py"]
    run --> reports["vivado/reports.py"]
    run --> console["vivado/console.py"]
    run --> results["shared/results.py"]
    checks --> results
```

## The data model

Configuration is parsed once into immutable dataclasses, defined in
`dutchman/shared/config.py`. Everything downstream reads these and never touches the
TOML again.

```{mermaid}
classDiagram
    class Project {
        name
        config_path
        root
        vivado_version
        vitis_version
        part
        board_part
        board_repos
        ip_repos
        top
        rtl
        constraints
        ip
        block_designs
        jobs
        project_hooks
        steps
        bitstream_hooks
        hw_session
        platform
        apps
        step(name)
    }
    class Step {
        directive
        hooks
        enabled
        args
    }
    class Hooks {
        pre
        post
    }
    class BlockDesign {
        script
        format
    }
    class Platform {
        cpu
        os
        xsa
        bsp
    }
    class App {
        name
        sources
        include
        cflags
    }
    Project "1" --> "5" Step : steps[synth, opt, place, phys_opt, route]
    Project --> Hooks : project_hooks, bitstream_hooks
    Step --> Hooks
    Project --> "*" BlockDesign
    Project --> "0..1" Platform
    Project --> "*" App
```

Configuration loading resolves and validates the paths needed for the
selected command. It expands and sorts source globs before passing their
paths to the stage templates.

`Platform` and `App` are parsed and validated today, but nothing consumes them
yet. They are there for the firmware flow in Phase 4.

The build path carries the command, checked inputs, scripts and session results.

`BuildCommand` (`arguments.py`)
: The parsed command, selected projects, build root and selectors.

`VivadoInputs` (`vivado/build.py`)
: The Vivado executable, generated scripts and any local upstream run ID.

`VivadoPaths` (`vivado/paths.py`)
: Built from a build root and a `Project`. Answers every "where does this
  go?" question: scripts, run-specific drivers and logs, checkpoints,
  reports, the `.xpr`, the bitstream and XSAs. There is one folder per stage
  and no attempt dimension.

`StageScript` (`vivado/script.py`)
: One generated script: its stage name, path, full text, the inputs it reads
  and the outputs it must produce.

`SessionResult` (`vivado/run.py`)
: The exit status, log, driver, exact arguments and verified stage outcomes.
  `ok` requires exit status 0 and a successful outcome for every stage.

## Walk-through: what `make hw` does

Here is one complete run of `make -C examples/zybo_demo hw PROJECT=blinky`,
traced through the code. Append `DRYRUN=1` to preview the stages and exit
before acquiring a lock.

```{mermaid}
sequenceDiagram
    autonumber
    participant Make as dutchman.mk
    participant CLI as cli.py
    participant Args as arguments.py / shared/projects.py
    participant Build as build.py
    participant Directory as shared/build_directory.py
    participant Hardware as vivado/build.py
    participant Run as vivado/run.py
    participant V as vivado -mode batch

    Make->>CLI: dutchman.py hw --root … --search … --project blinky --caller-dir …
    CLI->>Args: parse_command(...)
    Args-->>CLI: BuildCommand (selected projects, build root) or every problem at once
    CLI->>Build: build(command, out, environ)
    Build->>Hardware: check_inputs() for each selected project
    Hardware-->>Build: executable, Tcl scripts and upstream run ID
    Build->>Directory: workspace_writer() takes the lock
    Build->>Hardware: run_stages()
    Hardware->>Hardware: recheck inputs under the lock
    Hardware->>Run: begin_run() and run_vivado_session()
    Run->>V: vivado -mode batch -source hw.tcl
    loop inside Vivado: project, synth, opt, place, phys_opt, route, bitstream
        V->>V: source the stage script, write its checkpoint
    end
    V-->>Run: exit status, hw.log
    Run->>Run: verify markers and products per stage, record evidence
    Run-->>Hardware: session result with stage outcomes
    Hardware-->>Build: build status
    Build-->>CLI: exit status
```

Step by step:

1. **Make to Python.** `dutchman.mk` turns the target and variables into one
   command line: `dutchman.py hw --root <consumer> --caller-dir <make's
   folder> --search blinky --search ps_gpio --project blinky
   --default-project blinky`, plus `--build-dir`, `--selector DCP=…` and
   `--dry-run` when set. `ATTEMPT` is always passed on when set so it can be
   rejected. The root is absolute, so `make -C` and `make -f` from any folder
   behave the same.
2. **Parse the command.** `arguments.parse_command()` rejects obsolete
   selectors, resolves relative `DCP=`, `XSA=` and `DUTCHMAN_BUILD_DIR`
   from `--caller-dir`, runs discovery (`projects.find_configs()` skips
   `build/`, VCS folders, Vivado workspaces and the Dutchman checkout), reads
   manifest identities, selects projects with `PROJECT=`, and validates their
   inputs for the selected command.
3. **Check inputs.** `build.build()` inspects the workspace for each project.
   `vivado.build.check_inputs()` verifies the installation, generates the
   selected scripts in memory and checks their inputs and result records.
   A standalone stage needs a current predecessor when it consumes a local
   result. An eligible stage can use a validated `DCP=` instead.
4. **Preview.** With `--dry-run`, Dutchman shows the stages, inputs, outputs
   and any problems, then exits without writing or locking.
5. **Handle errors.** Any failed check prevents execution across all projects.
6. **Lock.** `build_directory.workspace_writer()` takes an exclusive lock and
   verifies or creates the ownership marker. `vivado.build.run_stages()`
   verifies that the executable, scripts and upstream run still match.
   It checks any external checkpoint again just before writing.
7. **Generate and run.** Stage scripts are regenerated, and `begin_run()`
   creates this run's `scripts/<run-id>/` and `logs/<run-id>/`. `hw.tcl`
   there sources the standalone stage scripts in order and prints a marker
   around each. `vivado.run.run_vivado_session()` prepares every selected stage
   before launching Vivado. In stage order it records the new run as running
   and removes that stage's declared old outputs. If Vivado stops early, even
   stages it never reached have lost their prior declared outputs and get
   failed records. After Vivado exits, the runner checks the exit status,
   ordered log markers, predecessor verification and required products.
   Evidence is persisted per stage. `hw.tcl`
   sets `dutchman_chain`, so each stage script skips reopening the design.
   The exception is opt, which always opens `synth.dcp`: synth closes its
   project so that opt onward run outside the project, as single-stage runs
   do.
8. **Report.** On success Dutchman prints the verified stages and the route
   WNS/WHS with the report paths. On failure it prints the failed stage, the
   stages verified before it, the log, script, driver and a replay command.
   Negative slack alone is not a failure.

With `[build] hw_session = "per_stage"`, step 7 is a loop instead: each stage
runs from its own driver in its own fresh Vivado, logs to its own file, and
the first failure stops the run. Later stages keep their prior files and
records, whose freshness still depends on their predecessors. On the
zybo_demo projects the single session
was 29 to 49% faster (Phase 1 baseline).

`make tcl` (alias `generate`) writes changed standalone scripts under the
same lock without launching Vivado. `make list` discovers projects and
reports manifest diagnostics. `make check` validates inputs for its goal
without writing files. `make clean` checks the list of owned files again under
the lock and refuses if the list has changed.

## What is deliberately not here yet

Phase 2 added guarded commands, verified per-stage results and reporting.
These are designed but not built:

- **Skipping unchanged stages.** `make hw` reruns every enabled stage each
  time. Content and producer tracking and re-entry are Phase 3.
- **Status.** `make status` is Phase 3.
- **Firmware.** `[platform]` and `[apps.*]` are validated, but `make sw` and
  Vitis runs are Phase 4.
- **Simulation.** `make sim` and `make test` are reserved, with no backend
  qualified.
- **Gating on warnings or timing.** Dutchman reports slack and keeps the DRC
  report but applies no threshold. The PS7 DDR DQS critical warnings in the
  example are not gated.

See {doc}`usage-model` for the proposed target interface and {doc}`roadmap` for
phase status.
