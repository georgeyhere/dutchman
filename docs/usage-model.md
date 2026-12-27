# Dutchman usage model

**Review draft 3**

A consumer checks in enough source to recreate a design, simulate it, build
hardware and compile applications from a fresh checkout. An engineer can also
run just the operation needed for the next edit.

| I want to… | Where to start |
| --- | --- |
| [Add an IP library](#add-a-custom-ip-library) | Declare the repository, then instantiate a specific core in the design. |
| [Create or change a block diagram](#create-and-check-in-a-block-design) | Maintain a Tcl script by hand or export it from Vivado IP Integrator. Verify it with `make project`. |
| [Inspect what Dutchman will do](#preview-work-or-generate-tcl) | Append `DRYRUN=1` to preview a command. `make tcl` writes the scripts. |
| [Test a design](#simulate-and-test-a-design) | Run one case with `make sim` or a regression with `make test`. |
| [Edit application code](#work-on-firmware-while-hardware-is-still-in-development) | `make sw` uses the existing platform handoff and never launches Vivado. |
| [Resume from a checkpoint](#2-how-do-i-resume-a-build) | Run one stage using its local predecessor or supply `DCP=`. |
| [Compare timing](#compare-two-builds) | Use separate build directories or worktrees and inspect `make status`. |

**This page is a proposal, partly built.** It is the review draft for the
target interface. It is not a description of current behaviour except where the
table below says so. For what the code does today see {doc}`getting-started`,
{doc}`stages` and the `README.md` in the repository root.

| Area | Status at Phase 2 (complete) | Still proposed |
| --- | --- | --- |
| Hardware commands | `make project synth opt place phys_opt route bit hw` run guarded, verified stages. `make hw` always runs every enabled stage | Reusing current results and skipping stages (Phase 3) |
| Preview and scripts | `DRYRUN=1` shows the stages or file changes and writes, locks and launches nothing. `make check GOAL=…`, `make tcl` and its alias `make generate` | Reuse decisions and offline status in previews |
| Results and paths | One active result per stage: `synth/`, `opt/`, `place/`, `phys_opt/`, `route/`, `bit/`. Run-specific `scripts/<run-id>/` and `logs/<run-id>/`. A second root via `DUTCHMAN_BUILD_DIR` | `platform/`, `apps/`, `sim/` folders |
| Obsolete settings | `ATTEMPT=`, `[attempts]` and `[quality]` are refused with migration guidance | None |
| Timing and DRC | WNS and WHS are reported after route. Timing, route status and DRC reports are kept. Negative slack does not block the bitstream. Vivado's fatal DRCs fail it | Status display of slack and handoff provenance |
| External checkpoints | `DCP=` for `opt`, `place`, `phys_opt`, `route` and `bit` with a native part and state check. Relative `DCP=`, `XSA=` and `DUTCHMAN_BUILD_DIR` resolve from make's working folder (or `DUTCHMAN_CALLER_DIR`) | Promoting provenance from another Dutchman root, local ancestry for aggregate builds |
| Cleanup | `make clean` removes only the owned output of the selected build root, with a preview | Per-stage cleanup selectors |
| Make include | The space-safe include in the README works through `make -C` and `make -f` | Native Make runs from space-containing paths are not yet qualified |
| Custom IP and block designs | Hand-written and exported BD scripts and packaged IP repositories qualified on Vivado 2026.2 | GUI copy-back of edited BDs, standalone `.xci` refresh |
| `make status`, `make sim`, `make test`, `make sw`, `make all`, `XSA=` | Reserved. They print which phase brings them and exit | Everything about them below |
| Evidence-based reuse | Each stage's result is recorded and a stage reads its predecessor only if the record is current | Content, hook and BD-referenced RTL tracking, the change matrix below, forced reroute reasons |

Sections below that show `make status`, `make all`, `make sim`, `make test`,
`make sw`, reuse decisions or output such as "0 Vivado launches" describe the
proposal. Their command output is illustrative, not captured.

## Set up a consumer

The example consumer has two designs. `controller` is a Zybo SoC with a block
design, a UART application called `console` and a second app called `selftest`.
`blinky` is RTL only. They share an LED constraint file. The consumer pins
Dutchman as a submodule and keeps tool locations in an untracked
`setup.env` or the environment.

The include reads the Makefile's own path from `MAKEFILE_LIST` with spaces
protected, so it works from paths with spaces. Paths containing `|` are not
supported. Native Vivado runs from paths containing spaces are not yet
qualified.

```make
# Consumer Makefile
include $(subst |,\ ,$(dir $(patsubst |%,%,$(subst $() ,|,$(MAKEFILE_LIST)))))dutchman/dutchman.mk
DUTCHMAN_PROJECTS := prj/*
DUTCHMAN_DEFAULT_PROJECT := controller
```

The controller starts with this `prj/controller/dutchman.toml`. It assumes
the consumer supplies the referenced design, board files and C sources.
The [ps_gpio example](../examples/zybo_demo/ps_gpio/dutchman.toml) shows
the hardware portion in a real project. The two apps here are illustrative.

```toml
name = "controller"

[tools]
vivado = "2026.2"
vitis = "2026.2"

[build]
jobs = 4
hw_session = "single"

[device]
part = "xc7z020clg400-1"
board_part = "digilentinc.com:zybo-z7-20:part0:1.2"

[repositories]
boards = ["../../deps/vivado-boards/new/board_files"]
ip = ["../../ip"]

[sources]
top = "system_wrapper"
# This example uses a hand-written script. For a Vivado export use ["bd/system.tcl"].
block_designs = [{ script = "bd/system.tcl", format = "authored" }]
rtl = ["rtl/*.sv"]
constraints = ["../../common/zybo_leds.xdc"]

[platform]
cpu = "ps7_cortexa9_0"
os = "standalone"

[platform.bsp]
standalone_stdout = "ps7_uart_1"

[apps.console]
sources = ["sw/console/*.c"]
include = ["sw/common"]

[apps.selftest]
sources = ["sw/selftest/*.c"]
include = ["sw/common"]
```

Paths in TOML are relative to the manifest. This is one possible layout.

```text
consumer/
  Makefile
  dutchman/                       pinned build system
  deps/vivado-boards/             pinned board files
  ip/pulse_counter/               packaged IP, including component.xml
  common/zybo_leds.xdc
  prj/blinky/dutchman.toml
  prj/controller/
    dutchman.toml
    bd/system.tcl                 recreates the block design
    rtl/counter.sv                 standalone RTL
    sim/tb_counter.sv              verification only
    sw/console/  sw/selftest/  sw/common/
  build/                          ignored, disposable
```

## Add a custom IP library

Develop, unit-test and package a custom core in its own project or
repository. Publish the complete package and pin its revision in the
consumer. The consumer tests its own modules and the integrated design.
Make changes to the core's internals upstream and publish a new revision.

| Input | Declare in TOML | How the design uses it |
| --- | --- | --- |
| Library of packaged cores | `[repositories]` with `ip = ["../../ip"]` | Register the catalog. Select a core in IP Integrator or instantiate it in BD Tcl. |
| Configured standalone IP instance | `[sources]` with `ip = ["ip/clk_wiz_0.xci"]` | Import a working copy into the project and instantiate its module from RTL. The parser also accepts `.xcix`. |
| Plain HDL module | `[sources]` with `rtl = ["rtl/*.sv"]` | Compile it with the design. No packaging step is required. |

### Keep standalone IP inputs read-only

Import or copy each `.xci` or `.xcix` into the project workspace under
`build/` before generating output products. Vivado must operate on the
workspace copy. Keep the original file and its directory unchanged.
Prefer `.xci` when practical so reviewers can inspect configuration diffs.

A source edit refreshes the working copy on project recreation. To retain
a GUI customization, explicitly copy the updated customization back to the
consumer, review its diff and replay `make project` in a fresh build root.
Dutchman never writes changes back automatically. Generated products stay
in the workspace.

### Use a packaged counter in the controller

1. Pin the published IP library, for example as a submodule.
   Keep the complete distributable package together,
   including `component.xml`, its referenced sources, constraints and support
   files. AMD describes the [IP package contents](https://docs.amd.com/r/2026.1-English/ug1118-vivado-creating-packaging-custom-ip/Outputs-from-IP-Packager).
2. Point `repositories.ip` at the library root as shown above. A second
   project can reference the same path from its own manifest. Dutchman
   configures `ip_repo_paths` and refreshes the catalog before sourcing
   the BD script. Registration alone adds no logic to the design.
3. In the block design, create the instance, configure it, connect clocks,
   reset and data, and assign addresses if required. For a hand-written BD,
   this illustrative line goes after `create_bd_design system`. Replace
   the vendor, library, name and version with the package's actual identifier.

   ```tcl
   create_bd_cell -type ip -vlnv example.org:user:pulse_counter:1.0 counter_0
   ```

4. Inspect `build/controller/scripts/project.tcl` after generation. Run
   `make project PROJECT=controller` to exercise catalog lookup, BD validation
   and wrapper generation. Confirm the package directory stays unchanged.

A missing directory fails input validation. A missing core version must fail
project creation and identify the requested core and searched repositories.
Keep the declared package revision and BD changes together. Never silently
upgrade IP. An instance already created inside the BD needs no separate
`sources.ip` entry for its generated XCI.

## Create and check in a block design

Check in one **BD Tcl** file per diagram and its dependencies. Vivado
exports can be verbose. In the review description, call out changed IP
versions, connections, addresses and parameters so reviewers can locate
the intended changes in the diff. Verify the script by replaying it in a
fresh project.

Dutchman generates a separate **project Tcl** that loads it. The `.bd` canvas, project database
and generated HDL wrapper live in the disposable build directory.

| How you maintain the diagram | `[sources]` entry | How Dutchman detects failure |
| --- | --- | --- |
| Draw it in Vivado and export it | `block_designs = ["bd/system.tcl"]` | Defaults to `format = "exported"`. A Tcl error or a nonzero integer returned by the sourced script fails the build. |
| Write Tcl by hand | `block_designs = [{ script = "bd/system.tcl", format = "authored" }]` | A Tcl error fails the build. The final command's ordinary result may be any value, including a number. Use `error` to signal failure. |

Both forms must create a new block design. Dutchman validates and saves it,
generates its output products and wrapper, and sets the configured top. For
the example, `system` produces `system_wrapper`. The script owns the design
inside the project. Dutchman owns creation of the surrounding project.

### Draw or edit in Vivado

1. For a new design, use a scratch Vivado project on the pinned release with
   the same part, board, RTL and IP repositories. This avoids needing a BD
   script before one exists. Create a diagram called `system`. For subsequent
   edits, rebuild the checked-in export with `make project` and open the
   resulting `build/controller/project/controller.xpr` in Vivado.
2. Edit the diagram in IP Integrator, validate it and save it. With the intended
   BD current, export a candidate from the Vivado Tcl console. Here `repo`
   denotes the absolute consumer checkout root supplied by the engineer.

   ```tcl
   validate_bd_design
   save_bd_design
   write_bd_tcl -force [file join $repo prj controller bd system.new.tcl]
   ```

   Create the destination directory first. Use a fresh candidate filename
   to preserve the checked-in version for comparison. Dutchman generates the
   wrapper. Do not add `-no_project_wrapper` on Vivado 2026.2: it writes only
   a proc definition and never calls it, so sourcing the export creates no
   block design. Keep the IP versions in the export and regenerate on the same
   Vivado release, following AMD's [write_bd_tcl reference](https://docs.amd.com/r/en-US/ug835-vivado-tcl-commands/write_bd_tcl).
3. Review the candidate for changed IP versions, ports, address maps and
   machine-local paths. Replace `bd/system.tcl` with the reviewed candidate
   and use the exported form above. Close the GUI before recreating the
   project. **Saving the canvas alone loses the change on recreation.**
4. Recreate the project in an empty build directory. Check that the design
   validates and that the wrapper ports and address map match the edit.

   ```sh
   make project PROJECT=controller DUTCHMAN_BUILD_DIR=build/replay
   git status --short
   git diff -- prj/controller/bd/system.tcl prj/controller/dutchman.toml
   ```

### Maintain the design in Tcl

Edit `bd/system.tcl` directly. The [hand-written Zybo design](../examples/zybo_demo/ps_gpio/bd/system.tcl)
shows processor setup, IP creation, connections and address assignment.
Resolve companion files relative to the script using `[file dirname [info script]]`.
Run the same recreation check. A GUI experiment only becomes part of this
design when you reproduce it in the script or deliberately switch to the
exported workflow.

**Check in** the chosen Tcl script, manifest, referenced source and data
files, and any library or submodule changes required to replay it. Keep
the generated `.xpr`, `.bd`, wrapper, IP output products, XSAs and
Dutchman-generated stage scripts out of Git. Verify the resulting commit
from a fresh checkout with submodules before relying on it in CI.

## Preview work or generate Tcl

Append `DRYRUN=1` to the command you intend to run. Keep the same target
and selectors, then remove `DRYRUN=1` to execute it. Make’s built-in
`-n` only prints the Python invocation. Dutchman needs to run its Python
dependency checks to explain which results it can reuse.

`DRYRUN=1` is implemented for the current commands, including `clean`, `tcl`
and the hardware stages. The `make hw DRYRUN=1` row below shows reuse
decisions that are proposed: today it lists every enabled stage as a run.

| Command | Writes scripts? | Launches Vivado? | What you get |
| --- | --- | --- | --- |
| `make hw DRYRUN=1` | No | No | The selected stages and any blockers, including a missing or invalid sourced Vivado installation. Reuse decisions are proposed |
| `make tcl` | Yes | No | Readable scripts under `build/controller/scripts/`, including `project.tcl` |
| `make project` | Yes | Yes | Recreated Vivado project, BD products and early XSA for the controller |

`make generate` is an alias for `make tcl`, and both are implemented. Neither preview nor script generation is a
prerequisite for a build. Running `make tcl` never exports GUI edits back
to `bd/system.tcl`.

## Start from a fresh checkout

```sh
git submodule update --init --recursive
make list
make check
make all DRYRUN=1
make all
make all
```

```text
$ make list
controller  prj/controller/dutchman.toml  (default)
blinky      prj/blinky/dutchman.toml

$ make all DRYRUN=1
controller    goal all
RUN   project                       no previous build
RUN   synth → opt                   needs the new project
RUN   place → route → bit           needs the new opt checkpoint
RUN   platform/BSP                  needs the new early XSA
RUN   console, selftest              need the new BSP

$ make all     # second invocation
controller    hardware and both applications current
0 Vivado launches, 0 Vitis launches
```

The first build prints the paths to the bitstream, final hardware export
(XSA), BSP and both executables (ELFs). Its summary identifies the project,
build root and hardware handoff used by the apps. A clean checkout on another
machine should reproduce the workflow from the same sources and tool pins.
Byte-identical FPGA output is outside this promise.

## Simulate and test a design

**Proposed interface.** The consumer owns the testbenches, stimulus, expected
results and any behavioral models. Dutchman selects sources, invokes the
simulator and records the verdict. A named set selects the design and bench.
A regression names tests within that set. Switching simulators preserves
the registration and lists.

An RTL-only simulation project needs a name, `sources.rtl` and simulation
sets. It needs no FPGA part, board, Vivado or implementation configuration
when using an independent RTL simulator. An IP author can use this workflow
before packaging. The controller example tests its own `rtl/counter.sv`,
a module distinct from the packaged core in the catalog example.

Support simulator selection from the first release of simulation. The
proposed `SIMULATOR` override takes precedence over each set's default.
`SIM` selects the set. The examples use open-source Icarus Verilog for RTL
and XSim for the project. No backend has been qualified yet. Report an
unavailable simulator or unsupported model as blocked, without falling back.

### Register module tests and run a targeted regression

Put the self-checking bench in `prj/controller/sim/tb_counter.sv`. It
instantiates the standalone `rtl/counter.sv` module. Append this simulation
set to the controller manifest. The name `counter` identifies what to
compile. Each test names a scenario in the same bench.

```toml
[sim.counter]
simulator = "iverilog"
top = "tb_counter"
rtl = ["rtl/counter.sv"]
testbench = ["sim/tb_counter.sv"]
tests = ["reset", "wrap", "increment", "hold", "enable", "disable",
         "load", "reload", "clear", "priority"]
timeout_s = 30

[sim.counter.regressions]
rollover = ["reset", "wrap"]
control = ["increment", "hold", "enable", "disable", "load", "reload", "clear", "priority"]
```

`rtl` selects a subset of the project's ordered RTL list. Omitting it uses
the entire list. Only the selected RTL and declared verification inputs
enter this simulation. Keep testbenches out of synthesis. A plain RTL test
needs no board repository, BD, generated project, XSA, synthesis or Vitis.

```sh
make sim SIM=counter TEST=wrap DRYRUN=1
make sim SIM=counter TEST=wrap SEED=42
make sim SIM=counter TEST=wrap SEED=42 WAVES=1
make test SIM=counter REGRESSION=rollover             # two cases
make test SIM=counter REGRESSION=control              # eight cases
make test SIM=counter                                # all ten
make test SIM=counter REGRESSION=rollover SIMULATOR=xsim
```

After editing the rollover logic, run just the two cases that exercise it.
Use the reported seed and simulator to reproduce a failure.

```text
$ make test SIM=counter REGRESSION=rollover
PASS  counter/reset   seed 1
FAIL  counter/wrap    seed 1   expected 0 after 255, observed 255
      build/controller/sim/counter/wrap/iverilog/1/run-0042/run.log
      Replay with make sim PROJECT=controller SIM=counter SIMULATOR=iverilog TEST=wrap SEED=1 WAVES=1
1 passed, 1 failed
```

In this SystemVerilog example Dutchman passes `+TEST=wrap` and `+SEED=42` to the
bench. The bench applies reset, drives the count through rollover, checks
the value and emits `DUTCHMAN PASS wrap` once all checks pass. A failing
check terminates with a diagnostic. A seed defaults to 1 and is recorded
even for deterministic tests. `WAVES=1` requests a waveform and prints its
path. Keep the original failure log when replaying the same seed.

Each simulator integration defines how to select a case, set a seed, collect a verdict and
enable waves. Document required bench support such as dump tasks for
Icarus. The example plusargs and pass line apply to this bench. A VHDL
bench needs an explicit supported mechanism. Report missing capabilities
before launch. Each execution gets a unique run directory. Status shows
the latest verdict and seed per set, test and simulator.

### Exercise a block design

Add a second set only if the design includes the necessary simulation
models and a bench that drives the wrapper. The following test assumes a
consumer-supplied bus model that can write the GPIO register and check the
LED pins.

```toml
[sim.system]
simulator = "xsim"
design = "project"
top = "tb_system"
testbench = ["sim/bus_model.sv", "sim/tb_system.sv"]
tests = ["gpio_write"]
timeout_s = 120

[sim.system.regressions]
smoke = ["gpio_write"]
```

```sh
make project                 # only if the project is missing or stale
make sim SIM=system TEST=gpio_write
make test SIM=system REGRESSION=smoke
make test                    # every case in both sets
```

`design = "project"` uses the current project, wrapper and IP simulation
models. If they are unavailable, mark this set blocked and explain what is
missing. Independent RTL sets can still run.
Never start synthesis or place and route. A simulation may prepare simulator
libraries in its own workspace. It must leave hardware results unchanged.
An unsupported model must produce a diagnostic, with no silent substitution.
For mixed-language vendor designs, qualify the exported models, simulation
libraries and top-level support modules together. Block an RTL-only backend
when that combination is unsupported.

### Test and CI behavior

* `make sim` runs one case. Omit a selector only when the choice is
  unambiguous. Otherwise list valid sets and tests. Reject misspellings
  before launching the simulator.
* `make test` runs all declared cases in the selected project, or only one
  set with `SIM=<name>`. Add `REGRESSION=<name>` to run only that list.
  Require a set for a named list. Reject unknown lists, empty lists and
  unregistered members before launch. Lists may overlap. A full set runs
  each registered test once, including tests in no list.
* Always rerun requested tests. Reuse compiled
  libraries only when their inputs, simulator and version match. Continue
  independent cases after a failure, then summarize passes, failures and
  blocked cases. An empty selection is an error.
* A pass requires a clean compile, elaboration and simulator exit, the
  expected verdict from this run, and no failing assertions or timeout.
  A zero exit with no verdict fails. A failure or blocked case returns a
  nonzero Make result. The timeout is wall-clock seconds per test case.
  Preserve the simulator name, version, seed, log, replay command
  and any requested waveform for each case under `build/<project>/sim/`.
* Keep `make all` focused on build artifacts. A consumer can gate a build
  on rollover with `make test SIM=counter REGRESSION=rollover && make all`. To gate on
  both sets in a fresh checkout, run `make project && make test && make all`.
  These commands run design simulations. Dutchman's own Python unit tests
  remain separate, as described in the repository test instructions in `README.md`.

## Build hardware and firmware

### Work on firmware while hardware is still in development

```sh
# On a fresh checkout without an external XSA, build the first ELF.
make project
make sw

# Edit prj/controller/sw/console/main.c
make sw DRYRUN=1
make sw
```

```text
KEEP  early.xsa, platform/BSP, selftest
RUN   console    sw/console/main.c changed
```

The first two commands need no synthesis, placement or routing. The subsequent
edit runs only the console build. Vitis decides which translation units to
compile. A hardware implementation failure leaves this loop available.

Now change the processor address map in `bd/system.tcl`.

```text
$ make sw
BLOCKED  controller    early.xsa is stale
         bd/system.tcl changed since the last project build
         Run make project, then make sw. No vendor tool started.
```

Use `make all` instead when you also want the new bitstream. Dutchman never
falls back to an XSA found elsewhere in the checkout.

### Change RTL and see the cost before building

With a current build, edit the contents of an existing, ordinary RTL source
that has no role in the software handoff.

```text
$ make hw DRYRUN=1
KEEP  project, early.xsa
RUN   synth                 rtl/counter.sv changed
RUN   opt → place → route → bit    new synthesis result required
```

Run `make hw` to perform the previewed work. A change to shared source
affects each project that reads it when next inspected or built.

### Compare two builds

Keep the baseline in one build root and run the experiment in another.
For example, start with the default placement settings.

```sh
make hw DUTCHMAN_BUILD_DIR=build/baseline
make status DUTCHMAN_BUILD_DIR=build/baseline
```

Then change the controller manifest.

```toml
[place]
directive = "Explore"

[phys_opt]
enabled = true
```

```sh
make hw DUTCHMAN_BUILD_DIR=build/explore
make status DUTCHMAN_BUILD_DIR=build/explore
```

To skip repeating synthesis and opt in the experiment, point `place` at
the baseline's opt checkpoint and continue with explicit stages:

```sh
make place DCP=build/baseline/opt/opt.dcp DUTCHMAN_BUILD_DIR=build/explore
make phys_opt DUTCHMAN_BUILD_DIR=build/explore
make route DUTCHMAN_BUILD_DIR=build/explore
make bit DUTCHMAN_BUILD_DIR=build/explore
```

Do not follow an external-DCP experiment with `make hw` in that same root:
aggregate `hw` requires verified local ancestry and would rebuild from
`project`. Compare the recorded directives, input identities and timing
reports. Changing the manifest can make the baseline stale on inspection.
Its files stay intact until you rebuild or clean that root. Use separate
worktrees to keep both configurations current. See
[supply an existing checkpoint](#supply-an-existing-checkpoint) for full rules.

## 1. What makes a result valid?

Each arrow below identifies a prerequisite. A DCP is a Vivado design
checkpoint. Simulation results are reported separately from build outputs.

```text
RTL subset + bench ───────────────→ counter tests
project ─┬─ wrapper + models + bench → system tests
         ├─ synth → opt → place → [phys_opt] → route → bit + final XSA
         └─ early XSA → platform/BSP ─┬─ console.elf
                                      └─ selftest.elf
```

For an RTL-only hardware project the hardware path ends at the bitstream. For the SoC example
the early XSA describes the hardware platform before synthesis. The final XSA
includes the selected implementation's bitstream. The two exports serve
different consumers and have distinct paths.

### Evidence required for reuse

1. **The producer succeeded.** The tool exit status, native completion or API
   result, hooks and required reports all succeeded. A Vitis build returning
   failure fails the stage even if the process exits zero.
2. **The outputs are intact.** Required artifacts and reports were produced by
   this run, are nonempty and still match its record. A manually replaced
   DCP, an old ELF or a successful Tcl replay cannot certify a build.
3. **The inputs still match.** Compare content, ordered file membership,
   effective settings, relevant scripts and hooks, tool and generator identity,
   and the exact upstream results consumed. Check for changes during the run.
   Record Git revision and dirty state for diagnosis. Touching a file, editing
   comments in TOML or committing unrelated documentation causes no rebuild.
4. **The result belongs to this request.** Match project, workspace, stage
   and hardware handoff. `all` must establish that the ELFs and the
   chosen hardware derive from the same platform. A matching filename or
   processor name is insufficient.

Each result exposes its effective settings, tool version, input and output
identities, script, log and report paths. Hook authors must declare extra
inputs read indirectly. If dependencies cannot be determined, explain the
uncertainty and refuse automatic reuse of the affected work.

### Which changes matter?

Assume a current two-app build and no other edits. Each row gives the first
affected result. Its dependents follow the arrows above.

| Change | First affected result | What survives |
| --- | --- | --- |
| Edit a bench, stimulus or expected result | Only affected simulation cases | Hardware, firmware and unrelated tests |
| Change a packaged core's referenced HDL or metadata | Project and any simulations using the core | Independent RTL tests |
| Change hardware file membership or order, part, BD, board preset or IP definition | Project, conservatively including the early handoff | Independent projects |
| Edit ordinary RTL or synthesis constraints in place, change a synth setting | Synth | Project, early handoff and software |
| Change an opt hook | Opt | Synth and software |
| Change placement settings | Place | Opt and software |
| Enable phys_opt | Phys_opt, then route | Place and earlier stages |
| Disable phys_opt | Route now needs the placed DCP | Place and earlier stages |
| Change a route hook | Route | Its input DCP and all earlier stages |
| Change the BSP stdout device | Platform/BSP and both apps | Hardware and early XSA |
| Edit a header used by both apps | Both apps | BSP and hardware |
| Add, remove or edit console C files, or change only its flags | Console | Selftest, BSP and hardware |

An RTL edit also invalidates the tests that compile it. A stale test result
never counts as a current pass. If an input also affects the platform, use
the earlier boundary. For example,
RTL used to define an IP interface belongs to the project handoff. Unknown
effects on that interface require a fresh handoff. A changed tool pin affects
the stages that use that tool and their dependents.

Refresh compile order before synthesis. RTL referenced by a BD module
must be tracked at project creation. Recreate the project when that
boundary is uncertain. For hooks, track indirect files as well as the
script. For C/C++, include local and shared headers in each application's
dependencies. Unknown dependencies rule out reuse.

### What happens on failure?

Track each hardware stage and each software result (platform, BSP and each application) separately. A command
can fail while some of its results remain usable. Simulation verdicts are
separate and never invalidate a bitstream.

If an explicit rerun of route crashes, the next `make hw` retries route
and regenerates the bitstream, even when yesterday’s successful run used
identical inputs. Preserve the last successful record, metrics, reports
and logs alongside the latest failure evidence. Keep one active set of
heavy outputs. Old checkpoints, bitstreams and ELFs may be replaced.
Use a separate root to retain those files.

| Status | Meaning | Can a downstream stage use it? |
| --- | --- | --- |
| `CURRENT` | All reuse checks passed | Yes |
| `MISSING` | No result exists or a required artifact is absent | No |
| `STALE` | The inputs, producer or artifact changed | No |
| `RUNNING` | A writer is replacing this result | No |
| `FAILED` | The last run failed or was interrupted | No |
| `BLOCKED` | A prerequisite or required capability is unavailable | No |

Disabled stages display `off` and are skipped. A rejected request leaves
existing results alone. Once a rerun starts, the old stage and its dependents
are ineligible for reuse, even if the command, settings and filenames are
unchanged. Keep the last good result identifiable as historical and the
latest failure evidence available. Never silently fall back to it. The
same rules apply inside a single Vivado session and across fresh processes.
If a session stops during route, only stages with verified completion before
the stop can be reused. A DCP without that evidence never qualifies.

**Example — route wrote its DCP, then a report failed.** The command exits
nonzero. The successful phys_opt checkpoint still works. Any old bitstream
is stale. The failed route's DCP is useful for diagnosis only.

```text
$ make bit
BLOCKED  controller/bit needs a successful route
         Last route failed while writing the timing report
         Log  build/controller/logs/run-0042/route.log
         Run make route
```

After fixing the cause, `make hw` retries route and bit, keeping the current
phys_opt checkpoint. A chained failure names the stage and session log.

**Example — routing completed with WNS of −0.327 ns.** Show setup and hold
slack (WNS/WHS) in the log and `make status` alongside timing, route-status
and DRC report paths. Show unavailable metrics explicitly. Negative slack
alone does not stop bit generation. Dutchman imposes no timing thresholds,
DRC severity rules or waivers. Vivado enforces fatal DRCs at
`write_bitstream`. A tool error, failed report command or missing required
report still fails its operation. A successful bitstream does not certify
timing closure.

**Example — console fails to compile.** `make sw` fails even if yesterday's
ELF remains on disk. Selftest and the BSP remain current. After fixing the C
file, `make sw` retries console alone. A failed application can never be
reported as part of a successful `all`.

## 2. How do I resume a build?

Each project has one active result per stage in its selected build root.
For the controller, paths relative to `build/controller/` include

```text
project/                         Vivado project and imported IP
xsa/early.xsa                    software handoff
synth/synth.dcp                  linked design
opt/opt.dcp
place/place.dcp
phys_opt/phys_opt.dcp            when enabled
route/route.dcp                  reports alongside the checkpoint
bit/system_wrapper.bit
bit/controller.xsa               bit-inclusive handoff
platform/                        platform and BSP
apps/                            application outputs
sim/                             simulation runs
scripts/                         standalone stage Tcl
logs/<run-id>/                   session or individual stage logs
```

### Migrate from Phase 1

Remove `ATTEMPT=`, any draft `[attempts.*]` tables and the old
`[quality]` section. The new interface rejects these settings so an old
cleanup command cannot silently select a broader scope. Start with a fresh
build root. Keep any legacy checkpoints you want to supply explicitly.

### Resume locally

Run `make route` to reroute from the current phys_opt checkpoint, or from
place when phys_opt is disabled. Run `make bit` to replace the bitstream.
An explicit stage never repairs missing prerequisites. Use `make hw` to
bring the local chain up to date.

With `hw_session = "single"`, Python emits a run-specific driver under
`scripts/<run-id>/hw.tcl` for just the needed stages. If opt is current,
the driver starts by opening its checkpoint for place. Preserve the linked
synth checkpoint reopen at opt. Each stage still writes its own result.
A session log belongs to the run. With `"per_stage"` each selected stage
starts a fresh process. Explicit stage commands always start fresh.

### Supply an existing checkpoint

`DCP=` is implemented. It replaces one operation's normal input. These
examples are independent entry points.

```sh
make opt DCP=inputs/linked-synth.dcp
make place DCP=inputs/optimized.dcp
make phys_opt DCP=inputs/placed.dcp
make route DCP=inputs/placed.dcp
make bit DCP=inputs/routed.dcp
```

Use a placed checkpoint for route when phys_opt is disabled and a
physically optimized checkpoint when enabled. The phys_opt example
requires that step enabled. Select one project. `DCP=` is rejected on aggregate
commands, project creation and synthesis. Resolve relative CLI paths
(`DCP=`, `XSA=` and `DUTCHMAN_BUILD_DIR`) from the caller's working
directory, or accept absolute paths. For Make this is make's own working
folder: where make was started, or the `-C` folder under `make -C`, as make
resolves `-f`. An inherited `PWD` is never used because a launcher can leave
it stale; `DUTCHMAN_CALLER_DIR=<dir>` overrides the folder. Reject missing inputs and aliases of
outputs before replacement.

Implemented: the generated `scripts/dcp/<stage>.tcl` verifies part match
(`[device] part`) and minimum physical state natively, after
`open_checkpoint` and before changing the design: `opt` and `place` accept an unplaced checkpoint,
`phys_opt` and `route` require a placed checkpoint, and `bit` requires a
routed checkpoint (for BD projects, `write_hw_platform` validates embedded
hardware metadata natively). Reject mismatched parts or physical states.
Today every supplied checkpoint is recorded with its external origin and
content identity; a file shaped like another Dutchman root's result is noted
only as an unverified candidate. Proposed: if it belongs to another Dutchman
build root with valid evidence, record its stage and origin. A dry run reports any unchecked live facts.

Treat supplied files as read-only. Record the path, content identity and
external origin. A successful explicit stage can feed later explicit stages
in the same root. For example, after `make place DCP=inputs/optimized.dcp`,
`make route` can use the resulting placement when phys_opt is disabled.
This does not certify local synthesis or opt. Aggregate `hw` and `all`
require verified local ancestry and rebuild from the first unverified
boundary. Use a separate root to preserve experimental outputs.

## 3. What does each Make target promise?

### Select a project first

Use `PROJECT=<name>` to override the default. A single discovered project
needs no selector. With several projects and no default, list the choices
and stop. Names must be unique. Reserve `all` for project selection.
Resolve paths from each manifest, including shared files outside its folder.
The same invocation must work through `make -C` or `make -f` from another
directory, including consumer paths with spaces. The README's space-safe
include handles this; native Make runs from space-containing paths are not
yet qualified.

```sh
make hw PROJECT=blinky            # one RTL project, no Vitis or board repo needed
make all PROJECT=controller
make hw PROJECT=all               # hardware for each project
make all PROJECT=all              # all deliverables of each project
```

Discover names and paths before validating the chosen projects. Surface
malformed manifests in `list`. An unrelated missing board repository must
never block blinky. For `PROJECT=all`, validate the requested selection
across all projects before starting tools, then process in name order and
stop on the first build failure.

### Bring results up to date

| Target | Successful outcome | Work it may start |
| --- | --- | --- |
| `make hw` | Current bitstream and, for BD projects, bit-inclusive XSA | Proposed: only missing, failed or stale hardware stages. Today: every enabled stage |
| `make sw` | Current platform, board support package (BSP) and configured application ELFs | Only necessary Vitis work. Never Vivado, including version probes |
| `make all` | Current hardware and all configured software with verified compatibility | Both branches, sharing project creation and early XSA export |

No work means no vendor process. A hardware-only project treats `all` as
`hw` and reports a configuration error for `sw`. Run hardware first in
`all` and stop on failure. Validate inputs for the requested
branch only. A missing C file cannot prevent a hardware build. A full
rebuild from scratch is two explicit commands, `make clean` followed by
`make all`. Use a fresh build root to preserve existing results.

### Choose the software handoff

An XSA (Xilinx Support Archive) describes the platform to the software
tools. Projects with block designs export an early XSA during project
creation and a bit-inclusive XSA after bit generation. Plain RTL projects
produce no XSA in this workflow.

```sh
make sw XSA=hardware/controller.xsa   # use a supplied handoff once
make sw                               # require current local early.xsa
make all                              # create or reuse the local handoff
```

The proposed `XSA=` override applies only to a single project's `sw`
request, including its preview. Resolve it like `DCP=`. The external file
must exist and stays read-only. No local hardware build is required.
Use the CLI override instead of a persistent `[platform] xsa` setting.
Reject the override on `all`. Print the origin and path and record the
content identity. Rebuild platform, BSP and dependent apps when the
handoff changes. The next invocation returns to the local default.

### Rerun exactly one operation

Every target here runs even when its own result is current. It uses a fresh
Vivado process. Check the actual enabled predecessor before invalidating
anything. On rejection, name the first broken prerequisite and print its
repair command with the selected project and build root.

| Target | Requires | Produces |
| --- | --- | --- |
| `make project` | Valid hardware configuration and project sources | Recreated project, validated BDs, wrappers and early XSA where required |
| `make synth` | Current project | Linked synthesis DCP and reports |
| `make opt` | Current synth DCP | Optimized DCP and reports |
| `make place` | Current opt DCP | Placed DCP and reports |
| `make phys_opt` | Enabled step and current place DCP | Physically optimized DCP and reports |
| `make route` | Phys_opt DCP when enabled, otherwise place DCP | Routed DCP, timing, utilization, route status and DRC reports |
| `make bit` | Current routed DCP | Bitstream and final XSA for BD projects |

The table describes local prerequisites. An explicit compatible checkpoint
can replace the corresponding DCP. Disabled `phys_opt` fails clearly.

### Inspect, debug and clean

| Target | Contract |
| --- | --- |
| `make list` | Show discovered names, config paths, selection errors and the default. No vendor tools. |
| `make check` | Validate the requested goal's inputs, configuration and tool availability. It may query versions. Never start a build. |
| `make status` | Show stages, handoff origin, WNS/WHS, test verdicts, reasons and log locations offline. |
| `make tcl` | Write standalone per-stage hardware Tcl under `scripts/` (run-specific `hw.tcl` drivers are generated only during single-session execution). Keep `make generate` as an alias. Run no vendor tools and preserve prior build evidence. |
| `make sim` | Execute one test case, with optional seed and waveform capture. |
| `make test` | Run a named regression, one set or all registered tests and return a combined verdict. |
| `make clean` | Remove only verified Dutchman-owned output for selected projects in the chosen build root. Requires no tools or intact source dependencies. |

`make check` defaults to `GOAL=all` and also accepts `hw`, `sw`, `sim`,
`test` or an individual stage. Pass the same selectors as the corresponding
run, including `DCP=`, `XSA=` and simulation selectors.

**Dry runs.** For builds, individual stages, script generation, simulations,
regressions and cleanup, `DRYRUN=1` passes `--dry-run` to Python. Apply
the target’s normal input validation, dependency resolution and safety
checks. Explain what would run, what could be reused and what is blocked.
Write nothing, leave result validity unchanged and launch no vendor tools
or simulators.

* `make route DRYRUN=1` shows a forced rerun even if route
  is current, provided its prerequisites are valid.
* `make test SIM=counter REGRESSION=rollover DRYRUN=1` lists the selected
  tests and simulator.
* `make clean DUTCHMAN_BUILD_DIR=build/explore DRYRUN=1` lists removals.

Offline commands identify anything they cannot verify. Compare the tool
pin and resolved executable identity without a process on a no-op. Probe
versions only before invocation or during `make check`.

Successful inspection exits zero even when status reports a failed stage.
A blocked dry run, invalid request, failed check, rejected lock, unsafe clean
or failed build exits nonzero. Every tool failure prints the project, stage,
log, generated script when applicable and a shell-safe replay command.
Replay is diagnostic. Use the Make target to record a trusted result.

Only one writer may work on a project at a time, including generation and
cleanup. Different projects can run concurrently. Refuse to clean an
unverified directory, a symlink escape or a tree containing consumer inputs.
Never modify consumer inputs or the pinned submodule.

## Review decisions

| Question | Agreed direction | Tradeoff |
| --- | --- | --- |
| What goes in Git for a BD? | One authored or exported Tcl file per diagram plus dependencies. | Verbose exports need review context and replay. |
| What should simulation support? | Register integration tests and project-owned RTL tests, group them into named regressions and let users select the simulator from day one. | Each backend needs qualification for the models it runs. |
| Should `all` run tests? | Keep `test` separate and let the consumer choose CI gates. | Building the deliverables alone provides no test verdict. |
| Should `sw` create a missing handoff? | Always require an existing one. | Without an external XSA, a new checkout needs `make project` first. A firmware edit cannot unexpectedly start Vivado. |
| How do we compare strategies? | Use independent roots or worktrees. | Supply a checkpoint explicitly to share work. |
| Who evaluates timing? | Dutchman reports slack. The consumer decides whether to release. | A bitstream may have negative slack. |
| Should a failed rerun restore the previous success? | Keep it as history and require a new successful run. | Recovery is explicit. Old outputs can never hide a failure. |
| Which XSA supplies firmware? | Allow an external XSA for `sw`. Always use the local early XSA for `all` with software. | Switching handoffs can rebuild software. |

This draft leaves a dedicated GUI launch target, automatic strategy sweeps,
remote builds, post-route simulation, deployment and boot packaging open
for later review. CLI spellings for external inputs, hook dependency syntax,
header discovery and backend-specific bench conventions need qualification.
The [roadmap](roadmap.md) tracks the engineering work.
