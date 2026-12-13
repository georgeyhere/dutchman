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

Config values reach Tcl only through `dutchman/tcl.py`
: A path with spaces, brackets or `$` signs can never change what a script
  does, because every value is turned into a Tcl word by one quoting function.

Everything version-specific lives in an adapter
: Install layouts, command lines and tool quirks that change between Vivado
  releases sit in `dutchman/adapters/`, one module per qualified version. See
  {doc}`adapters`.

Report every problem before any tool starts
: Unknown keys, wrong types, missing files and unqualified tool versions are
  all collected and printed together. A build never gets ten minutes in and
  then fails on a typo.

Design logic stays in the consumer
: Dutchman holds generic build logic. Your repository holds RTL, constraints,
  block design scripts and hooks. Machine paths and generated workspaces stay
  out of version control.

## Module map

All of the code is in the `dutchman/` package, about 1,400 lines of Python
with no third-party dependencies. The entry points sit beside it.

| File | Owns |
| --- | --- |
| `dutchman.mk` | The consumer interface: Make targets and variables, turned into one `dutchman.py` call |
| `dutchman.py` | The single entry point. Puts the package on `sys.path` and calls `cli.main()` |
| `dutchman/cli.py` | Parses the command, wires the other modules together, runs stages in order |
| `dutchman/discovery.py` | Finds `dutchman.toml` files under the search paths and picks the projects for `PROJECT=` |
| `dutchman/config.py` | The config schema. Reads one `dutchman.toml`, validates it, resolves paths, returns a frozen `Project` |
| `dutchman/toml.py` | Loads TOML with `tomllib` (3.11+) or `tomli` (3.10) |
| `dutchman/local.py` | Machine-local settings: tool install root and explicit executables |
| `dutchman/adapters/` | One `ToolAdapter` per qualified Vivado/Vitis version, plus executable lookup |
| `dutchman/layout.py` | Every path inside `build/<project>/` |
| `dutchman/generate.py` | One template function per stage; turns a `Project` and `Layout` into `StageScript`s |
| `dutchman/tcl.py` | `quote()` and `tcl_list()`, the only way values enter Tcl |
| `dutchman/runner.py` | Runs one script in a fresh tool process, keeps the log, checks outputs, holds the project lock |
| `dutchman/errors.py` | `DutchmanError` and `ConfigError`, the user-facing failures |

## How the modules depend on each other

Arrows point from a module to the modules it imports.

```{mermaid}
flowchart TD
    mk["dutchman.mk"] -->|runs| entry["dutchman.py"]
    entry --> cli
    cli --> discovery
    cli --> local
    cli --> adapters
    cli --> generate
    cli --> layout
    cli --> runner
    discovery --> config
    config --> toml
    local --> toml
    local --> config
    generate --> adapters
    generate --> layout
    generate --> tcl
    adapters --> base["adapters/base.py"]
    adapters --> v["adapters/v2026_2.py"]
    v --> base
    config -.-> errors
    runner -.-> errors
    discovery -.-> errors
    adapters -.-> errors
    layout -.-> errors
```

The layering is simple. `config`, `local` and `toml` turn files into plain
data. `layout` and `adapters` answer questions about that data ("where does
the place checkpoint go?", "how do I start Vivado 2026.2?"). `generate` turns
data into text. `runner` turns text into a tool run. `cli` is the only module
that knows the order of all of these.

Nothing below `cli` prints to the terminal except `runner`, which reports each
stage as it starts and fails.

## The data model

Configuration is parsed once into immutable dataclasses, defined in
`dutchman/config.py`. Everything downstream reads these and never touches the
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
        require_timing_met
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

Every path in a `Project` is already absolute and already checked to exist.
Globs such as `rtl/*.sv` have been expanded and sorted. That is what lets
`generate.py` stay a set of simple templates: it never has to resolve,
validate or guess.

`Platform` and `App` are parsed and validated today, but nothing consumes them
yet. They are there for the firmware flow in Phase 4.

Three other objects carry the rest of the state:

`Layout` (`layout.py`)
: Built from a build root, a `Project` and an attempt name. Answers every
  "where does this go?" question: scripts, logs, checkpoints, reports, the
  `.xpr`, the bitstream and XSAs.

`StageScript` (`generate.py`)
: One generated script: its stage name, path, full text, the inputs it reads
  and the outputs it must produce.

`RunResult` (`runner.py`)
: What happened when a script ran: exit status, log, the exact argv, and any
  declared outputs that are missing. `ok` is true only when the exit status is
  0 and nothing is missing.

## Walk-through: what `make hw` does

Here is one complete run of `make -C examples/zybo_demo hw PROJECT=blinky`,
traced through the code.

```{mermaid}
sequenceDiagram
    autonumber
    participant Make as dutchman.mk
    participant CLI as cli.py
    participant Disc as discovery.py / config.py
    participant Ad as adapters
    participant Gen as generate.py
    participant Run as runner.py
    participant V as vivado -mode batch

    Make->>CLI: dutchman.py hw --root … --search blinky --search ps_gpio --project blinky
    CLI->>Disc: load_projects(root, search paths)
    Disc-->>CLI: [Project(blinky), Project(ps_gpio)] or every problem at once
    CLI->>Disc: select(projects, "blinky")
    CLI->>Ad: adapter_for("2026.2")
    CLI->>Ad: resolve_executable("vivado", "2026.2", local settings)
    CLI->>Run: take ProjectLock(build/blinky/.lock)
    CLI->>Gen: generate_all(layout) and write_scripts()
    CLI->>Gen: generate_hw(layout)
    CLI->>Run: run_stage(hw script, layout, vivado, adapter)
    Run->>Run: delete every stage's old outputs
    Run->>V: adapter.vivado_batch_command(..., hw.tcl)
    loop inside Vivado: project, synth, opt, place, phys_opt, route, bitstream
        V->>V: source the stage script, write its checkpoint
    end
    V-->>Run: exit status, hw.log
    Run->>Run: check every stage's declared outputs exist
    Run-->>CLI: RunResult (names the failed stage)
```

Step by step:

1. **Make to Python.** `dutchman.mk` turns the target and variables into one
   command line: `dutchman.py hw --root <consumer> --search blinky --search
   ps_gpio --project blinky --attempt "" --default-project blinky`. The paths
   are absolute, so `make -C` and `make -f` from any folder behave the same.
2. **Discover and validate.** `discovery.find_configs()` walks each search
   path for `dutchman.toml`, skipping `build/`, VCS folders, Vivado
   workspaces and the Dutchman checkout itself. `config.load_project()`
   parses and validates each one. Problems from all configs, and duplicate
   project names, are reported together.
3. **Select.** `discovery.select()` applies `PROJECT=`: a name, `all`, the
   only project, or `DUTCHMAN_DEFAULT_PROJECT`.
4. **Check versions.** `adapters.adapter_for()` runs for every chosen project
   before anything else happens, so an unqualified version fails at once.
5. **Find the tool.** `local.load_local()` reads `.dutchman.local.toml` and
   `adapters.resolve_executable()` finds the `vivado` binary.
6. **Lock.** `runner.ProjectLock` takes an exclusive `flock` on
   `build/blinky/.lock`, so two builds of the same project can't overlap.
7. **Generate.** Every stage script is regenerated and written, plus
   `scripts/<attempt>/hw.tcl`, which sources them in order. Only files whose
   text changed are touched, so their timestamps stay meaningful.
8. **Run the session.** `runner.run_stage()` runs `hw.tcl` as one script:
   it deletes every stage's previous outputs, starts one Vivado with the
   adapter's command line and environment, waits, and checks that every
   stage's declared outputs now exist. `hw.tcl` sets `dutchman_chain`, so
   each stage script skips closing its design at the end and reopening it at
   the start of the next stage. The one exception is opt, which always opens
   `synth.dcp`: synth closes its project so that opt onward run outside the
   project, as single-stage runs do. On failure, Dutchman prints the log, the
   rerun command and the stage that was running, found from the
   `DUTCHMAN: <stage> starting` lines in `hw.log`.

With `[build] hw_session = "per_stage"`, step 8 is a loop instead: each stage
script runs in its own fresh Vivado, logs to its own file, and the first
failure stops the run. On the zybo_demo projects the single session was 29 to
49% faster.

For a single stage such as `make route`, one stage script runs in a fresh
Vivado, and `cli` first checks that the stage's inputs exist (for route, the
place or phys_opt checkpoint). If they don't, it says which earlier stage to
run.

`make generate` stops after step 7 and needs no tools. `make list` stops after
step 2.

## What is deliberately not here yet

Phase 1 is the foundation. These are designed but not built, so don't look for
them in the code:

- **Skipping unchanged stages.** `make hw` reruns everything each time.
  Input tracking and re-entry are Phase 3.
- **Status.** `make status` and per-attempt status records are Phase 3.
- **Firmware.** `[platform]` and `[apps.*]` are validated, but `make sw` and
  Vitis runs are Phase 4. So is a `vitis` executable lookup in practice,
  though `resolve_executable()` already accepts `"vitis"`.
- **Gating critical warnings.** Known warnings such as the PS7 DDR DQS ones in
  the example are not gated yet.
