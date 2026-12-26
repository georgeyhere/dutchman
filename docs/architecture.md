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

Config values reach Tcl only through `dutchman_core/vivado/tcl.py`
: A path with spaces, brackets or `$` signs can never change what a script
  does, because every value is turned into a Tcl word by one quoting function.

Everything version-specific lives in an adapter
: Install layouts, command lines and tool quirks that change between Vivado
  releases sit in `dutchman_core/adapters/`, one module per qualified version. See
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

All of the code is in the `dutchman_core/` package, Python with no third-party
dependencies, grouped by domain into `configuration/`, `artifacts/`,
`adapters/`, `vivado/` and `execution/`. The entry points sit beside it.

| File | Owns |
| --- | --- |
| `dutchman.mk` | The consumer interface: Make targets and variables, turned into one `dutchman.py` call |
| `dutchman.py` | The single entry point. Puts the package on `sys.path` and calls `cli.main()` |
| `dutchman_core/execution/cli.py` | Parses the command, resolves a request into ops, then lists, checks, previews, writes, cleans or runs them |
| `dutchman_core/execution/request.py` | Decodes one `Request`: command, projects, build root, selectors and dry-run mode. Rejects obsolete `ATTEMPT=` |
| `dutchman_core/artifacts/checkpoint.py` | Validates a `DCP=` input and its provenance, read-only |
| `dutchman_core/artifacts/workspace.py` | The ownership marker, the per-project writer lock and guarded cleanup |
| `dutchman_core/artifacts/evidence.py`, `dutchman_core/artifacts/results.py` | Per-stage result records, written atomically, and whether a recorded result is current |
| `dutchman_core/configuration/discovery.py` | Finds `dutchman.toml` files under the search paths and picks the projects for `PROJECT=` |
| `dutchman_core/configuration/config.py` | The config schema. Reads one `dutchman.toml`, validates it, resolves paths, returns a frozen `Project` |
| `dutchman_core/configuration/toml.py` | Loads TOML with `tomllib` (3.11+) or `tomli` (3.10) |
| `dutchman_core/execution/ops.py` | Resolve the validated request into ordered ops |
| `dutchman_core/adapters/` | One `ToolAdapter` per qualified Vivado/Vitis version, plus executable lookup |
| `dutchman_core/artifacts/layout.py` | Every path inside `build/<project>/`: one active result per stage |
| `dutchman_core/vivado/generate.py` | One template function per stage; turns a `Project` and `Layout` into `StageScript`s |
| `dutchman_core/vivado/tcl.py` | `quote()` and `tcl_list()`, the only way values enter Tcl |
| `dutchman_core/execution/runner.py` | Starts a run, runs one driver in a fresh tool process, keeps the log, verifies stage markers and products, reports failures |
| `dutchman_core/errors.py` | `DutchmanError` and `ConfigError`, the user-facing failures |

## How the modules depend on each other

Arrows point from a module to the modules it imports.

```{mermaid}
flowchart TD
    mk["dutchman.mk"] -->|runs| entry["dutchman.py"]
    entry --> cli
    cli --> discovery
    cli --> ops
    cli --> adapters
    cli --> generate
    cli --> layout
    cli --> runner
    discovery --> config
    config --> toml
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

The layering is simple. `config` and `toml` turn files into plain
data. `layout` and `adapters` answer questions about that data ("where does
the place checkpoint go?", "how do I start Vivado 2026.2?"). `generate` turns
data into text. `runner` turns text into a tool run. `cli` is the only module
that knows the order of all of these.

Nothing below `cli` prints to the terminal except `runner`, which reports each
stage as it starts and fails.

## The data model

Configuration is parsed once into immutable dataclasses, defined in
`dutchman_core/configuration/config.py`. Everything downstream reads these and never touches the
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

Every path in a `Project` is already absolute and already checked to exist.
Globs such as `rtl/*.sv` have been expanded and sorted. That is what lets
`generate.py` stay a set of simple templates: it never has to resolve,
validate or guess.

`Platform` and `App` are parsed and validated today, but nothing consumes them
yet. They are there for the firmware flow in Phase 4.

Three other objects carry the rest of the state:

`Layout` (`layout.py`)
: Built from a build root and a `Project`. Answers every "where does this
  go?" question: scripts, run-specific drivers and logs, checkpoints,
  reports, the `.xpr`, the bitstream and XSAs. There is one folder per stage
  and no attempt dimension.

`StageScript` (`generate.py`)
: One generated script: its stage name, path, full text, the inputs it reads
  and the outputs it must produce.

`RunResult` (`runner.py`)
: What happened when a script ran: exit status, log, the exact argv, and any
  declared outputs that are missing. `ok` is true only when the exit status is
  0 and nothing is missing.

## Walk-through: what `make hw` does

Here is one complete run of `make -C examples/zybo_demo hw PROJECT=blinky`,
traced through the code. Append `DRYRUN=1` to stop after step 6 and print the
ops instead.

```{mermaid}
sequenceDiagram
    autonumber
    participant Make as dutchman.mk
    participant CLI as cli.py
    participant Req as request.py / discovery.py
    participant Ops as ops.py
    participant Ws as workspace.py
    participant Run as runner.py
    participant V as vivado -mode batch

    Make->>CLI: dutchman.py hw --root … --search … --project blinky --caller-dir …
    CLI->>Req: decode_request(...)
    Req-->>CLI: Request (selected projects, build root) or every problem at once
    CLI->>Ops: resolve_ops(request)
    Ops-->>CLI: ordered ops (read-only; blocked ops listed)
    CLI->>Ws: workspace_writer() takes the lock
    CLI->>Ops: recheck the ops under the lock
    CLI->>Run: begin_run(): scripts/<run-id>/, logs/<run-id>/
    CLI->>Run: run_vivado_session(driver, stages)
    Run->>V: vivado -mode batch -source hw.tcl
    loop inside Vivado: project, synth, opt, place, phys_opt, route, bitstream
        V->>V: source the stage script, write its checkpoint
    end
    V-->>Run: exit status, hw.log
    Run->>Run: verify markers and products per stage, record evidence
    Run-->>CLI: result (names the failed stage)
```

Step by step:

1. **Make to Python.** `dutchman.mk` turns the target and variables into one
   command line: `dutchman.py hw --root <consumer> --caller-dir <make's
   folder> --search blinky --search ps_gpio --project blinky
   --default-project blinky`, plus `--build-dir`, `--selector DCP=…` and
   `--dry-run` when set. `ATTEMPT` is always passed on when set so it can be
   rejected. The root is absolute, so `make -C` and `make -f` from any folder
   behave the same.
2. **Decode the request.** `request.decode_request()` rejects obsolete
   selectors, resolves relative `DCP=`, `XSA=` and `DUTCHMAN_BUILD_DIR`
   from `--caller-dir`, runs discovery (`discovery.find_configs()` skips
   `build/`, VCS folders, Vivado workspaces and the Dutchman checkout), loads
   each `dutchman.toml` with `config.load_project()`, applies `PROJECT=`, and
   qualifies the tool versions through `adapters.adapter_for()`. Problems
   from all configs are reported together. The request is read-only.
3. **Resolve ops.** `ops.resolve_ops()` inspects the workspace, existing
   results and tool locations without writing, locking or launching, and
   returns one ordered `Op` per requested result with its inputs, outputs,
   reason and blockers. A single stage is blocked unless its predecessor's
   record is current or `DCP=` supplies the input.
4. **Preview.** With `--dry-run`, `display_ops()` prints the ops and the
   command exits (nonzero if any op is blocked).
5. **Refuse blocked ops.** Execution consumes the same ops and starts nothing
   if any is blocked.
6. **Lock.** `workspace.workspace_writer()` takes an exclusive `flock` on
   `build/blinky/.lock`, verifies or creates the ownership marker, and
   rechecks that the ops are still exactly the same.
7. **Generate and run.** Stage scripts are regenerated, and `begin_run()`
   creates this run's `scripts/<run-id>/` and `logs/<run-id>/`. `hw.tcl`
   there sources the standalone stage scripts in order and prints a marker
   around each. `runner.run_vivado_session()` prepares every selected stage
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

`make tcl` (alias `generate`) writes the standalone scripts under the same
lock and needs no tools. `make list` stops after step 2, and `make check`
validates the request without writing anything. `make clean` resolves a
`REMOVE` op and removes exactly its listed paths under the lock.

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

See {doc}`usage-model` for the proposed target interface and {doc}`plan` for
phase status.
