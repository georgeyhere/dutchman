# Generated Tcl and Python organization

Draft output contract, 2026-10-31. This makes [the main spec](spec.md)'s generation design concrete. The user requires readable, organized Python **and** generated Tcl; otherwise the extra layer is unjustified. The linked Tcl files are reference output candidates, with illustrative paths and draft helpers. There is no working generator or qualified hardware build behind them yet.

> **Lifecycle revision, 2026-11-04:** One `build.sh` entry point performs resolution/generation automatically during a normal build; optional offline generation is a subcommand. Packages and contexts belong to labeled workspaces. [Phase 1](phase-1.md) owns the complete initial file tree. Reference Tcl remains illustrative and native-unqualified.

## The design test

A generated operation should read like a small Vivado batch script an engineer would willingly maintain by hand. Its purpose, inputs, native commands, mutations, checks, and outputs should be apparent from one file. Python should expose ordinary configuration/planning/rendering functions, not another language that must be learned before understanding that Tcl.

Generation earns its place by resolving repetition and configuration before execution: expanding filesets, merging profiles, selecting an operation, serializing values, and emitting explicit commands. It does not eliminate the need to understand Vivado's native semantics. A Python wrapper that emits a Tcl configuration interpreter or a giant conditional workflow would increase complexity without delivering this benefit.

## A concrete placement operation

Read the complete [place.tcl](examples/generated-tcl/place.tcl). Its operational body is deliberately ordinary:

```tcl
open_project $project_file
dutchman::require_project "tpg_vdma" "xc7z020clg400-1"

set synthesis [dutchman::require_one [get_runs synth_1] "synthesis run"]
set implementation [dutchman::require_one [get_runs impl_1] "implementation run"]
dutchman::require_run_finished $synthesis "synth_design"

launch_runs impl_1 -to_step place_design -jobs 8
wait_on_runs impl_1
dutchman::require_run_finished $implementation "place_design"

open_run impl_1
report_utilization -file [file join $attempt_dir "utilization.rpt"]
report_timing_summary -file [file join $attempt_dir "timing.rpt"]
set observed [dutchman::observe_run $implementation]
close_project
dutchman::write_observation $observation_file "place" $observed
```

The full file adds explicit paths, argument checks, helper imports, and a standard `try`/error/exit envelope. It has no manifest parser, profile merge, dynamic command builder, target dispatcher, implicit reset, or tool autodetection. The selected step and job count are emitted literals. The run objects and their state are resolved in Vivado because they exist only at execution time.

`require_run_finished` checks exact native terminal status and stale state. It is a focused assertion, not a build operation. It does not reset/relaunch anything. Its draft strict check expects exactly the requested boundary; a later completed boundary is not silently treated as equivalent by this helper. The planner can skip already-valid work or choose a different operation. Checkpoint/artifact validation and input identity still contribute to the host's final reuse/publication decision.

The native command boundary follows [AMD's 2025.2 launch_runs reference](https://docs.amd.com/r/2025.2-English/ug835-vivado-tcl-commands/launch_runs). Actual cross-session continuation, completed-stage reuse, failure statuses, and restart checkpoint preservation still require qualification. Syntax availability is not evidence that every proposed sequence works.

## Output package and script boundaries

Within `build/<label>/`, retain one package per resolved generation/input identity:

```text
generated/<generation-id>/
  manifest.json                  # inputs, renderer/runtime identities, script hashes
  project.tcl
  inspect.tcl                    # planned: read current native state, no mutation
  synth.tcl
  place.tcl
  route.tcl
  bit.tcl
  restart_place.tcl              # only for an explicit restart plan
  xsa.tcl                       # one operation; inclusion mode in context
  ip_package_<component>.tcl    # selected source-IP packaging, before project
  runtime/
    checks.tcl
    observations.tcl
```

Generate operation types in the selected dependency closure, retaining inspection scripts needed to validate reuse. `inspect`, route, and bit are specified boundaries but have no reference files yet. The other files are provided below. This is one vendor invocation per **planned operation**, not one invocation per `set_property`. `project.tcl` can contain several setup sections without launching another Vivado between them. Batch adjacent compatible native steps when qualified and useful; do not add a general persistent RPC/session service to v0.1 merely to avoid startup overhead. If startup becomes material, revise operation granularity using measured evidence.

| Reference file | Visible work and boundary |
| --- | --- |
| [project.tcl](examples/generated-tcl/project.tcl) | Create a fresh project, add resolved source groups, source an exported BD, validate/generate products/wrapper, add constraints, apply visible native run properties. |
| [synth.tcl](examples/generated-tcl/synth.tcl) | Open expected project, launch/wait synthesis, check completion, produce reports and observations. |
| [place.tcl](examples/generated-tcl/place.tcl) | Require current completed synthesis, continue implementation to place, check/report observed state. |
| [restart_place.tcl](examples/generated-tcl/restart_place.tcl) | An explicit `reset_runs -from_step place_design`; no other script quietly inserts this mutation. |
| [export_xsa_no_bitstream.tcl](examples/generated-tcl/export_xsa_no_bitstream.tcl) | Open/validate the declared BD and export a fixed XSA without bitstream to the attempt's staging directory. |
| [export_xsa_with_bitstream.tcl](examples/generated-tcl/export_xsa_with_bitstream.tcl) | Require the completed bitstream run, open it, export an XSA including bitstream, and report its path. |

Project **creation** is separate from project reuse/configuration update. The create script refuses an existing project directory. Python decides reuse/update/recreate based on inputs and native state; an explicit recreate operation must preserve logs and own its output tree. These reference files do not implement the incremental update operation yet. Do not make a normal project build mean unconditional destructive recreation.

`project.tcl` uses placeholder RTL paths to demonstrate a resolved file group; it is not aimbot's exact source inventory. Its BD stanza is specifically for the exported-script adapter: it recognizes that export's `1` failure sentinel and checks the expected design object. Do not interpret an arbitrary authored script's last Tcl result as an exit code. The generator must know the script contract; authored hooks/design scripts should normally throw errors and have explicit expected outputs. This adapter distinction needs schema/runtime qualification before implementation.

Phase 1 inspection also found `return 3` in aimbot's missing-IP branch (`prj/tpg_vdma/bd/tpg_vdma_bd.tcl:161`, aimbot commit `f0cf4ca0d5e555f1216d040d08f36b664445414d`). The reference candidate's `1`-only check is incomplete. The [Phase 1 plan](phase-1.md#hardware-settings-hooks-and-bd-contracts) requires explicit adapter/design identity, qualification of successful results, and tests for both failure sentinels before implementing the executable adapter. The reference candidate has not been runtime-qualified or corrected here.

The wrapper is generated/added using native `make_wrapper -top -add`, avoiding guessed wrapper paths or an assumption that the command returns a list of filenames. See [AMD's wrapper reference](https://docs.amd.com/r/2025.2-English/ug835-vivado-tcl-commands/make_wrapper). The two reference export files show modes of the same `xsa` operation, selected by `include_bitstream=0|1`; they are not separate public targets. The generator uses one typed XSA context and one focused template with a shallow inclusion conditional. Mode `0` is Phase 1 work and mode `1` is Phase 2 work. The separate `metadata` target is removed. Both reference cases use native [write_hw_platform](https://docs.amd.com/r/2025.2-English/ug835-vivado-tcl-commands/write_hw_platform); archive contents/bit association and metadata readiness remain host/vendor qualification work.

## The Python source layout

Start with modules that correspond to real responsibilities. The subset below illustrates preparation/rendering; the [Phase 1 file tree](phase-1.md#proposed-repository-structure) lists the complete initial package, launchers, records, and tests. Run/Vitis modules are added in their later phases, not scaffolded upfront:

```text
src/dutchman/
  cli.py                        # single-entry subcommands, formatting and exits
  api.py                        # callable build/generate/inspect application functions
  config.py                     # parse and validate user-facing TOML
  model.py                      # small typed resolved models
  components.py                 # selected closure, explicit overrides and identities
  sources.py                    # ordered groups, include/define visibility, conditions
  inputs.py                     # paths, file membership, declared dependencies
  plan.py                       # ensure/restart decisions, no Tcl text
  workspace.py                  # canonical ownership, stable label locks, clean
  records.py                    # versioned records and atomic generation pointers
  tools.py                      # tool selection and controlled child environment
  process.py                    # argv/process-group/log lifecycle
  execute.py                    # execute the plan and validate native observations
  artifacts.py                  # observed result validation and publication
  vivado/
    project.py                  # prepare project-creation/update contexts
    ip.py                       # prepare source-IP packaging contexts
    runs.py                     # later: prepare run/restart contexts
    exports.py                  # prepare XSA contexts with explicit bitstream inclusion
    render.py                   # strict template loading and composition
    quoting.py                  # data-to-Tcl word/list encoding only
    templates/
      operation.tcl.j2           # one common error/argument envelope
      project.tcl.j2
      inspect.tcl.j2
      synth.tcl.j2               # later hardware phases
      place.tcl.j2
      restart.tcl.j2
      xsa.tcl.j2
      ip_package.tcl.j2
    runtime/
      checks.tcl
      observations.tcl
  vitis/
    ...                          # direct vendor Python request/execution boundary
```

Use Jinja2 with `StrictUndefined` as the proposed text renderer. This adds one host-side dependency and a conventional templating syntax, avoiding a custom emitter DSL or escaped f-string brace soup. Keep this a single rendering strategy. No custom Jinja extensions, template inheritance chains, dynamic template dispatch from manifest values, or generic AST infrastructure. One common envelope plus one operation body is the maximum composition depth; helper function definitions are ordinary Tcl source, not templates that duplicate themselves into each script.

The Python operation preparer accepts a resolved model and returns a small typed context. It performs grouping, filtering, validation, and domain decisions in readable Python. The renderer only serializes/composes it; it neither reads project manifests nor runs commands. The executor accepts an operation/script/argv, not rendering callbacks or arbitrary template expressions.

Illustrative preparer (not a production implementation):

```python
@dataclass(frozen=True)
class PlaceContext:
    project_file: Path
    project_name: str
    part: str
    jobs: int


def prepare_place(project: ResolvedProject, resources: Resources) -> PlaceContext:
    if resources.jobs < 1:
        raise ConfigurationError("jobs must be positive")
    return PlaceContext(
        project_file=project.vivado_project_file,
        project_name=project.name,
        part=project.hardware.part,
        jobs=resources.jobs,
    )
```

Illustrative template fragment:

```jinja2
open_project {{ context.project_file | tcl_word }}
dutchman::require_project {{ context.project_name | tcl_word }} {{ context.part | tcl_word }}

set synthesis [dutchman::require_one [get_runs synth_1] "synthesis run"]
set implementation [dutchman::require_one [get_runs impl_1] "implementation run"]
dutchman::require_run_finished $synthesis "synth_design"

launch_runs impl_1 -to_step place_design -jobs {{ context.jobs | tcl_word }}
wait_on_runs impl_1
dutchman::require_run_finished $implementation "place_design"
```

The template contains recognizable native code and a few substitutions. Loops are allowed to repeat explicit property assignments/source groups, and a shallow conditional may emit an optional section. Dependency selection, enum translation, source discovery, policy, and state interpretation belong in Python or the small live-query helper, never buried in template expressions. Use a dedicated operation template when a mode meaningfully changes control flow instead of stacking many booleans onto a universal template.

## Readability rules for both languages

1. **Visible native operations.** Keep `create_project`, `set_property`, `launch_runs`, `wait_on_runs`, `reset_runs`, reports and exports in the operation file. A helper named `build_project(config)` or `execute_stage(stage)` fails this rule.
2. **Specific names and sections.** Use `synthesis`, `implementation`, `project_file`, and `attempt_dir`; comments explain purpose/source provenance, not the meaning of every `set`. Four-space indentation, no semicolon command packing, and multiline `[list ...]` for file groups.
3. **Resolved data.** Generated Tcl does not walk source directories, parse TOML, merge profiles, inspect Git, or choose tools. Emit explicit native properties and resolved file membership. Preserve semantic source/XDC order; sort unordered properties deterministically.
4. **Bounded indirection.** An operation should be understandable with its file plus the two narrow runtime modules. No `globalSettings`, hidden interpreter setup, or a chain of scripts sourcing scripts. Inputs like an exported BD are clearly identified separately from Dutchman runtime code.
5. **One owner per rule.** Python plans and publishes; Tcl performs/reports the requested native action. A live assertion may recheck a precondition to protect execution, but it does not independently choose an alternate build/recovery plan.
6. **Data stays data.** All manifest-derived strings pass through one Tcl-word/list encoder. Literal vendor expressions such as `[get_runs synth_1]` are authored in templates. There is no manifest `raw_tcl` interpolation escape hatch; deliberately executable custom code is an explicit script input/hook.
7. **Enough duplication to read the file.** Repeating a short standard error envelope or two setup commands across output files is acceptable. Do not introduce an interpreter/framework to eliminate those lines. Templates centralize that source-level repetition.
8. **Meaningful size limits.** Typical run/export scripts should be roughly 40–90 lines including the envelope; project setup may be longer. Treat 150 lines of control flow as a review trigger, not a hard validator. A long resolved file list is data volume, not justification for nested control logic. Large inventories may live in a clearly named generated data-only file with explicit provenance.

Safe encoding can initially use double-quoted Tcl words, escaping backslash, quote, dollar, brackets and control characters; quoted braces remain ordinary data. Lists are encoded structurally with `[list ...]`/separate words, never joined and reevaluated as command text. Types, non-finite numbers, NUL/path restrictions, encoding/newline behavior and nested lists need explicit tests. Human-friendly bare/braced formatting is optional only after correctness is established. No `eval` or manifest-derived `subst` is needed.

Source-IP packaging follows the same readable generation boundary: resolve component manifests and sources in Python, emit focused native project/package commands, then validate the complete owned IP repository. The optional authored customization script handles IP-specific interfaces/metadata. Do not interpret component TOML in Tcl or package into source trees. See [component contracts](project-model.md#reusable-component-declarations).

## Runtime helper budget and observation protocol

Reference helper candidates are [checks.tcl](examples/generated-tcl/runtime/checks.tcl) and [observations.tcl](examples/generated-tcl/runtime/observations.tcl). Assertions inspect cardinality, project identity, file presence, stale state and exact native completion. They return data or raise errors; they never launch/reset runs, select branches, delete outputs, discover sources, or swallow errors.

`observations.tcl` writes a small flat JSON object using a tested string encoder, not a generic Tcl object serializer. Keeping a narrow encoder avoids requiring an unverified Tcl package in the vendor installation. If a standard JSON package is qualified later, it may replace this helper without changing operation scripts or the protocol.

```json
{
  "protocol": 1,
  "operation": "place",
  "values": {
    "needs_refresh": "0",
    "part": "xc7z020clg400-1",
    "project": "tpg_vdma",
    "run": "impl_1",
    "run_directory": "/work/video/build/tpg-dev/work/vivado/tpg_vdma.runs/impl_1",
    "status": "place_design Complete!",
    "tool_version": "2025.2"
  }
}
```

For the unified `xsa` operation, observations include the explicit `include_bitstream` value. Request/receipt/attempt identity also includes that mode so the two export variants cannot be mistaken for each other. Published output paths are defined in the [project model](project-model.md#one-xsa-export-operation).

Values are strings in protocol 1; Python validates/normalizes them by operation. This file is a vendor **observation**, never the final success receipt. Publication also requires process success, expected fresh outputs/checkpoints, unchanged producing inputs, and applicable quality/compatibility evidence. Unknown status/fields/version, missing observations, a nonzero process exit, or failed required output validation stop publication. The host retains raw observations and native logs when a later validation fails.

Each invocation receives one existing empty attempt-results directory, passed with `-tclargs`. It writes reports/staged exports there and atomically installs the observation last, after closing the project. Logs/journals and host invocation metadata live outside that empty results child. A retry gets a new attempt directory. This keeps timestamps/attempt counters out of the generated executable content and prevents confusing historical output with a fresh result. The host alone publishes stable artifact paths.

## Execution and diagnostics

The host calls Vivado with an argv list, a controlled cwd/environment, explicit log/journal paths, the generated source file and attempt-results argument. It records these arguments and settings activation in invocation metadata. A displayed rerun command is for humans; it is never reconstructed and executed by shell splitting a joined string.

After substituting real project roots at generation time, a human rerun has this shape:

```sh
mkdir -p /tmp/dutchman-place-debug/results
vivado -mode batch -source generated/CONFIG/place.tcl \
  -log /tmp/dutchman-place-debug/vivado.log \
  -journal /tmp/dutchman-place-debug/vivado.jou \
  -tclargs /tmp/dutchman-place-debug/results
```

Rerun only with the original required tool environment and no competing writer to that project. Direct Vivado execution bypasses the host lock, input freshness checks and artifact publisher; it is a debugging action, not an automatically accepted successful Dutchman build. A previously generated script uses its recorded roots and the current files there; it is not a hermetic source snapshot. Before an attempt, the host refreshes source inventories/scripts as needed under current manifests and recorded selectors/overrides, then records the actual package identity. Normal builds re-resolve manifest changes and explicit request updates automatically. The host checks that producing inputs remain unchanged across execution and refuses mismatched packages or mid-build input changes.

The outer `try` handler reports the operation, error text and Tcl error stack, then exits nonzero. Do not catch-and-continue on missing IPs, invalid settings or failed required reports. No deep per-command exception wrappers are necessary. Successful operations exit zero, but the host still validates observations/artifacts. Runtime/library paths are relative to `info script`; cwd changes in BD scripts cannot redirect helper lookup. Script packages snapshot their tiny runtime helpers by content so a later Dutchman checkout change cannot silently change an existing generated package.

## Verification and review gate

Before implementing the general generator, review the reference operation files as output we would actually want to debug. Then require:

- Deterministic fixture rendering and stable diffs for a setting/fileset change; explicit manifests/runtime hashes, no timestamp noise in executable scripts.
- Tcl-word/list round trips using a real Tcl interpreter, including metacharacters, Unicode, empty values, nested lists and no injected command execution.
- Missing context fields fail generation; native capability checks remain distinct from offline rendering.
- Python tests exercise model resolution/planning without templates or tool processes; template fixture tests inspect resulting native commands. No duplicated Python/Tcl planner.
- Helper contract tests cover stale/wrong/completed/failed native states and JSON/control-character round trips. These tests prove the helper contract, not Vivado behavior.
- Installed-tool project/BD, synth/place/route/restart, both XSA-mode and IP-packaging tests prove actual vendor semantics. Native checkpoint/status variants and unsupported properties must fail clearly.
- A maintainer can locate a manifest setting in its operation's native command and locate a tool error in the generated file/log. If ordinary work requires tracing many layers, simplify the design before adding another abstraction.

Current verification is recorded separately in [the evidence note](evidence/generated-tcl-checks.md). Do not infer successful synthesis/P&R/export or a complete generator from these samples.
