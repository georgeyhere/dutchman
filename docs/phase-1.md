# Phase 1 — Working project generation

Implemented and qualified 2026-11-04. This document describes the Phase 1 files, scripts, interfaces, workspaces, and acceptance slices. The [spec](spec.md) defines architecture; [usage](usage-model.md) defines the CLI; [the plan](plan.md#phase-1--working-project-generation) owns task completion. See the [qualification record](evidence/phase-1/qualification.md) and [support matrix](evidence/phase-1/support-matrix.md) for measured results and limits.

## Outcome and phase boundary

One `build.sh` entry point can create/reuse a Vivado project and export a fresh XSA without bitstream for a runnable Zybo reference consumer and an isolated aimbot snapshot. Normal builds resolve, generate, execute, and publish in one invocation. Python and emitted Tcl must both pass the [readability gate](generated-tcl.md).

Phase 1 includes the complete structural project/software model, selected reusable components, source resolution/inspection, existing IP libraries, tiny authored-IP packaging, basic reuse, ownership/locking, and checked publication. Conservative project recreation after relevant changes is acceptable; unchanged builds must reuse valid work.

Phase 2 adds synthesis/P&R/bitstream and XSA mode `1`. Phase 3 completes fine-grained restart/recovery and diagnostics. Vitis execution, formal aimbot migration, board operations, and dedicated agent adapters remain later work. Preparing BD/IP products in Phase 1 must not launch synthesis/P&R to hide missing XSA prerequisites.

## Public commands

Use the single entry point and explicit subcommands. There is no required preparation invocation.

```sh
./build.sh build --project zybo_minimal --label zybo-dev --target xsa
./build.sh build --label zybo-dev

# Explicit request changes are resolved and generated automatically.
./build.sh build --label zybo-dev --target project --profile dev

# Optional offline output for review.
./build.sh generate --project zybo_minimal --label review --target xsa
./build.sh inspect --label review --kind resolved --json
./build.sh inspect --label review --kind context --operation project --json
./build.sh plan --label review --json
./build.sh status --label review --json
./build.sh doctor
./build.sh list
./build.sh clean --label review
```

New labels require `--project`, `--label`, and one or more `--target` flags; profile defaults to `dev`. Existing labels restore their recorded selectors/overrides and reread current manifests. Explicit target lists replace previous lists. `--reset-overrides` clears stored explicit option/component overrides before applying new flags; project/profile/goals are retained unless explicitly changed. A label cannot switch projects.

Phase 1 executes `project` and `xsa --include-bitstream=0`; explicit XSA defaults to mode `0`. Reject mode `1`, hardware/software aggregate execution, stage restart, unknown flags, and conflicting goal options before launching tools. Record positive `--jobs` as a resource setting, applying only qualified native controls. Local `--component-override name=path` paths are consumer-relative and recorded; no fetching or dependency updates occur.

Build/generate mutate owned state. Plan resolves in memory without creating a label/lock or running tools. Status/inspect read saved records and report stale or live-unchecked facts; they do not claim native reuse is already proven. Doctor may run bounded tool/version probes, but never starts a design build. The initial `--json` result envelope supports inspection/diagnostics and build outcomes; dedicated agent protocols and asynchronous services remain outside this phase.

## Repository structure

These files implement the working slice. Later-stage modules are added when their operations are qualified; no empty hardware-run or Vitis scaffolding is included.

```text
dutchman/
  build.sh
  pyproject.toml
  requirements.lock
  .gitignore
  src/dutchman/
    __init__.py
    __main__.py
    cli.py
    api.py
    model.py
    config.py
    components.py
    sources.py
    inputs.py
    plan.py
    workspace.py
    records.py
    tools.py
    process.py
    execute.py
    artifacts.py
    diagnostics.py
    vivado/
      __init__.py
      project.py
      ip.py
      exports.py
      render.py
      quoting.py
      templates/
        operation.tcl.j2
        project.tcl.j2
        inspect.tcl.j2
        ip_package.tcl.j2
        xsa.tcl.j2
      runtime/
        checks.tcl
        observations.tcl
  examples/
    zybo-z7-20/                   existing non-runnable schema specimen
    zybo-z7-20-minimal/
      build.sh
      prj/
        zybo_minimal/
          dutchman.toml
          bd/system.tcl
          constr/leds.xdc
        zybo_ip_reuse/
          dutchman.toml
          bd/system.tcl
      components/
        skid_buffer/
          component.toml
          rtl/skid_buffer.sv
          package.tcl
      deps/vivado-boards/        explicitly provisioned pinned dependency
  tests/
    conftest.py                 complete temporary project/software fixtures
    unit/
      test_model_and_sources.py
      test_components.py
      test_provenance.py
      test_workspace_and_generation.py
      test_artifacts_and_execution.py
      test_cli_and_process.py
      test_exported_bd.py
      test_packaging_and_rendering.py
      test_quoting.py
    integration/
      conftest.py
      native_project_probe.tcl
      aimbot_baseline.tcl        independent native comparison recipe
      test_vivado_project.py
      test_vivado_ip.py
      test_aimbot_equivalence.py
  docs/evidence/phase-1/
    qualification.md
    support-matrix.md
```

The minimal project uses native IP only. The second project and the first project's `with_ip` profile consume the authored component, retaining `dev` as the small baseline. The existing library fixture uses the explicitly supplied pinned library from the aimbot snapshot or a separately provisioned equivalent; do not introduce hidden downloads.

The existing specimen's placeholders must remain clearly marked until replaced deliberately. New fixture inputs are real sources; generated examples are retained under ignored build output, never written over versioned sources.

### Shell and packaging responsibilities

| File | Responsibility |
| --- | --- |
| Dutchman `build.sh` | Resolve its installation root, choose `DUTCHMAN_PYTHON` or its local `.venv/bin/python`, verify it exists, and `exec` the Python module with untouched arguments/exit status. No installs, manifest parsing, command dispatch, or Tcl assembly. |
| Consumer `build.sh` | Resolve its own consumer root and forward to the pinned Dutchman launcher with global `--consumer-root`. Only this wrapper knows the chosen submodule path. |
| `pyproject.toml` | Package metadata, Python 3.10+ support, runtime dependencies, pytest settings, and package-data inclusion for templates/helpers. |
| `requirements.lock` | Fully pinned host environment, including TOML compatibility, renderer, build backend, and test dependencies. Normal commands do not refresh it. |
| `.gitignore` | Ignore host environment, local tool settings, example/qualification builds, caches, and vendor output. |

Provisioning is explicit: create the host environment, install the lockfile, and install Dutchman editable without dependency resolution/build isolation. Include the pinned packaging backend in the lockfile so the editable install is offline after provisioning. Document commands in README; no separate setup shell script is needed.

Use ignored `<consumer>/.dutchman.local.toml` for tool executable/settings-script locations. Resource options belong to the recorded request or versioned defaults. `tools.py` validates this small machine-only schema; it cannot override project sources, component selection, or native design settings. The host interpreter is selected by the launcher environment, not by parsing TOML in shell. Add no tracked machine paths.

Direct use accepts `./build.sh --consumer-root <path> <command> ...`. That root may be outside Dutchman; it is not inferred from the Dutchman installation name. Relative `--consumer-root` is caller-relative, while project/component inputs remain manifest-relative and relative `--build-root` is consumer-relative. The consumer wrapper works from another cwd.

### Python boundaries

| Module | Owns | Must not own |
| --- | --- | --- |
| `cli.py`, `__main__.py` | Argparse subcommands, selectors, JSON/text formatting, exit mapping; call the application API. | Native commands or planning policy. |
| `api.py` | Callable build/generate/clean mutation boundary, request loading/updates, resolution and transaction sequence. Read-only application functions live in `diagnostics.py`. | Tcl text or a second implementation for machines. |
| `model.py` | Small dataclasses for requests, selected components, resolved groups/projects, and operation plans. Validated definitions and result envelopes use ordinary JSON-compatible mappings. | I/O or string-based plugin dispatch. |
| `config.py` | TOML parsing/structural validation, discovery, profile merging, complete software-reference checks. | Source scanning or native capability guesses. |
| `components.py` | Selected closure, canonical identities, dependency order, explicit overrides, duplicate/cycle/VLNV checks. | Instantiating hardware or changing dependency revisions. |
| `sources.py` | Ordered groups, conditions, include/define propagation, origins and selection reasons. | Globally merging incompatible settings to make an adapter pass. |
| `inputs.py` | File/glob inventory, declared includes/hooks, relevant content hashes and dependency provenance. | Hashing the whole repository for every stage. |
| `plan.py` | Small dependency graph, relevant invalidation, ensure/reuse/recreate decisions and explanations. | Tcl code or a universal scheduler. |
| `workspace.py` | Canonical owned roots, stable per-label locks, existing-writer checks, safe cleanup. | Deleting shared sources or silently stopping unknown processes. |
| `records.py` | Versioned JSON read/validation, atomic writes, generation/attempt/receipt identities. | Declaring native success from a JSON file alone. |
| `tools.py` | Local tool configuration, child settings activation/environment, exact release/build probes. | Machine-specific design-source substitution. |
| `process.py` | Argv-based process launch, process-group identity, logs, signals, bounded cancellation/wait. | Quality decisions or global process-name kills. |
| `execute.py` | Execute planned operations, reconcile native observations, recheck inputs, publish receipts and the current-artifact manifest. | Parsing manifests again or embedding vendor commands. |
| `artifacts.py` | XSA/archive/package validation, quality checks, hashes, and stable file publication. | Guessing an arbitrary old XSA or native project. |
| `diagnostics.py` | Discovery/doctor/status/inspection projections, actionable reason/category/log references. | Mutating workspace state during read-only commands. |
| `vivado/project.py`, `ip.py`, `exports.py` | Typed operation contexts prepared from already resolved inputs. Native normalization is in the focused Tcl helper; host validation is in `execute.py`/`artifacts.py`. | Profile merging, subprocess ownership, or source discovery. |
| `vivado/render.py`, `quoting.py` | Strict template composition and one Tcl word/list encoder. | Reading manifests, selecting dependencies, or executing tools. |

These are ordinary modules/functions. Add only the specific operations needed by Phase 1; no generic registry/decorator/plugin framework or empty Vitis/run modules. Keep the native adapter independent of human presentation.

## Data and workspace contracts

### Records and types

Persisted host records use schema version `1`; native observations use protocol `1`. Request, source, component, resolved-project and plan records are dataclasses. Generation manifests, results and receipts are explicit JSON-compatible mappings, not a separate class hierarchy.

| Record/type | Minimum content |
| --- | --- |
| `BuildRequest` | Canonical project manifest identity, consumer/build roots, label, profile, goals, explicit options/component overrides. Keep selectors separate from effective manifest values. |
| `ResolvedProject` | Complete hardware/software model, selected component graph, ordered groups, effective settings/context, input origins and relevant fingerprints. |
| `SourceGroup` | Component/fileset origin, ordered files with language/library/usage metadata, include visibility/order, definitions, selection context/reasons. |
| `BuildPlan` | Operation keys/dependencies, reuse/create actions, reasons and live checks still needed. Product bindings live in typed contexts. |
| Generation manifest | File hashes covering request/resolved/plan/contexts/scripts/helpers, engine identity and required tool release. |
| Attempt records | Argv/cwd/process identity, start/end/exit status, native observations and failure context. Invocation results link operations, receipts and products. |
| Success receipt | Validated outputs/hashes, predecessor identities, native/quality evidence, start/end timestamps and producing generation/input/tool identities. Native exit evidence remains in the linked attempt. |

Use explicit error categories such as `invalid-request`, `unsupported-capability`, `tool-unavailable`, `workspace-busy`, `stale-input`, `native-failure`, and `invalid-artifact`. The [usage model](usage-model.md#result-and-exit-contract) documents the CLI exit mapping. `--json` emits a versioned result on stdout; progress/native output goes to stderr or saved logs. A machine driver never needs to scrape native stdout to locate products.

### Owned layout

```text
<consumer>/build/
  .dutchman/locks/<label>.lock
  <label>/
    owner.json
    current.json                           atomic active-generation pointer
    generated/<generation-id>/
      manifest.json
      request.json
      resolved.json
      plan.json                            dependency closure, offline checks
      contexts/<operation-key>.json
      project.tcl
      inspect.tcl
      ip_package_<component>.tcl
      xsa.tcl
      runtime/checks.tcl
      runtime/observations.tcl
    invocations/<invocation-id>/
      request.json
      plan.json                            actual reuse/live-check decisions
      result.json
    attempts/<operation-key>/<attempt>/
      invocation.json
      results/                             initially empty; native writes here
    state/
      active.json                          native process lifecycle/ownership
      receipts/<operation-key>/<receipt-id>.json
    logs/<operation-key>/<attempt>/
      vivado.log
      vivado.jou
      console.log
    work/ip/<component>/
    work/vivado/
    artifacts/ip/<component>/<package-id>/
    artifacts/hardware/xsa/no-bitstream/design.xsa
    artifacts/manifest.json                sole current-success pointer map
```

Exact operation keys are `project`, `inspect`, `ip/<component>`, and `xsa/no-bitstream`. The layout retains one public XSA operation while separating mode-specific receipts/products. No `work/vitis`, bitstream, or mode-1 product exists until the later phase needs it.

`artifacts/manifest.json` maps operation keys to immutable success receipts. There is no second mutable operation-success index. Failed or invalidated operations lose their current advertisement while historical receipts/products/logs remain available. A failure that discovers changed or unresolvable inputs also withdraws affected accepted predecessors.

Retain immutable generation packages. Publish a package completely, then atomically replace `current.json`; readers follow that pointer rather than independently reading mutable request/resolved files. Each invocation retains its actual request/plan/result, so a later generation does not change historical evidence. Compare inputs before and after resolution as well as across native execution.

Ownership records identify schema, canonical consumer/build root, label, and project. The selected configuration/generation is referenced by current state; changing configuration does not invalidate ownership or block cleanup. Lock files are outside disposable labels and survive `clean`. Acquire the stable lock before initializing/changing label state; refuse escaped roots/symlinks, wrong owners, another active writer, or indeterminate orphan work.

## M1.0 — Project/component model and request contract

Existing tasks: D010/D011/D012 portions, D018. Define the system before rendering native scripts.

1. Define the CLI request/update rules and schema-versioned dataclasses. Test new/existing labels, target-list replacement, profile changes, reset of explicit overrides, project mismatch and custom build roots.
2. Parse the complete SoC project, including named platforms/domains/apps and their relationships, while executing only supported hardware goals. Unknown keys and dangling software references fail before tools; the absence of a Vitis executor does not invalidate valid software declarations.
3. Resolve project paths against the project manifest and component paths against component manifests. Select only the requested hardware's component closure; validate cycles, missing references, duplicate names/identities/VLNVs and packaging-source versus directly consumed RTL.
4. Implement defaults → project → profile → explicit request overrides. Maps merge by key; override arrays replace. Reject protected/native identity conflicts and preserve dotted native run properties.
5. Define the initial ordered source surface below and its resolved JSON fixtures. Distinguish dependency declarations, exact pinned/path selection, and working-tree content. Local overrides name a selected component explicitly and appear in status/provenance.

### Initial source-schema slice

The parser implements `filesets.<name>.files` descriptors and the following group fields, with ordered resolution and real-Tcl/native adapter tests. Directly consumed HDL groups must have compatible effective include/define settings; unsupported native scoping is rejected.

```toml
[filesets.rtl]
files = [{ path = "rtl/skid_buffer.sv", type = "SystemVerilog", library = "xil_defaultlib" }]
include_dirs = ["include/private"]
export_include_dirs = ["include/public"]
defines = { FEATURE_ENABLE = "1" }

[filesets.rtl.when]
flows = ["synthesis"]
tools = ["vivado"]
profiles = ["dev"]
```

Literal file descriptors and declared glob expansion retain fileset order; expand each glob deterministically at its declared position. Empty required globs and missing literal inputs fail with the originating key. Deduplicate identical repeated declarations without reordering; reject incompatible metadata.

Include paths are manifest-relative. Own include paths precede dependency exports; dependency exports retain declared dependency order through resolution. Private includes are visible to their owning group; exports propagate to consumers through explicit dependency relationships. Definitions initially use explicit string values; identical inherited settings can deduplicate, conflicting values fail. Do not infer macro behavior from truthy TOML values.

Conditions use these fixed context fields: OR within a nonempty value list and AND across fields; absent fields impose no restriction. Phase 1's hardware context is `flow=synthesis`, `tool=vivado`, and the selected profile. This context is stable across project/XSA preparation; a goal name does not act as a source condition. Reject unsupported condition keys/values rather than adding an expression language.

The resolved model preserves visibility intent. M1.3 qualifies its Vivado mapping: if the selected groups require scopes the native adapter cannot express, reject that combination with origins and an explanation. Never silently sort includes, globalize private settings, or let a later definition overwrite an earlier one.

**M1.0 exit:** two complete project fixtures share components, resolve deterministically without vendor tools, expose their effective ordered inputs/context, and reject invalid references/conflicts. No native support follows from passing this model gate.

## M1.1 — Runnable reference consumer and native qualification

Existing tasks: D001 hardware portion and D002. Add real inputs under `examples/zybo-z7-20-minimal/`.

| Item | Initial selection |
| --- | --- |
| Project / BD / top | `zybo_minimal` / `system` / `system_wrapper`. |
| Device / board | `xc7z020clg400-1`; `digilentinc.com:zybo-z7-20:part0:1.2`. |
| PS | Pinned Digilent preset for DDR/MIO; verify UART1 on MIO 48–49 at 115200 baud. Do not invent DDR timing. |
| PL | PS GP0 → AXI interconnect → AXI GPIO; four output bits to LEDs, 100 MHz fabric clock, checked processor-system-reset connections. |
| Register map | GPIO segment at `0x41200000`, 64 KiB; an example choice, not a core default. |
| Inputs | Authored `bd/system.tcl`, board-derived LED XDC, complete project manifest, thin consumer `build.sh`. |
| Board dependency | Explicitly provision `deps/vivado-boards` pinned initially to `36f34ab687b7fa9c778b779d027f3bce63b3ace9`; no video IP library required. |

Use `tests/integration/native_project_probe.tcl` as a small parameterized qualification fixture. It creates a disk-backed project, applies declared board/IP settings, sources the authored BD, validates/saves it, generates required products/wrapper, applies constraints/top, and exports without bitstream. It has no discovery, profiles, scheduler, or reusable alternative build API. Once the generated path exists, use the same inputs for parity tests.

Record exact host/Python/Tcl/Vivado build, board revision, source provenance, commands, resolved IP versions and logs in `docs/evidence/phase-1/`; full generated workspaces stay ignored. Inspect XSA archive readability, part, PS/UART metadata, GPIO addresses, and absence of bitstream. Verify native synthesis/implementation runs remain unstarted.

**M1.1 exit:** versioned reference inputs and a no-display recipe produce a valid project, wrapper, and fresh XSA without synthesis/P&R. Missing board/IP/export prerequisites fail clearly. A failure to export early is resolved or documented before wrapping an assumed recipe in Python. Board behavior remains untested.

## M1.2 — First complete generated build

Existing tasks: D010–D015 phase portions, D017, D020, and mode-0 portion of D033. Their broader scopes remain unchecked until all later obligations pass.

### Generated native files

| File | Native body |
| --- | --- |
| `project.tcl` | Create a fresh owned project; set repositories/identity; add explicit ordered sources/settings; source declared BD; validate/save; generate products/wrapper; add constraints/top/hooks; report inventory. |
| `inspect.tcl` | Open the expected existing project and inspect identity, sources, required objects/products, IP state and freshness. No create/reset or run launch; native tools may still write their own journals. |
| `ip_package_<component>.tcl` | M1.3: create the owned packaging project, add selected inputs, create/customize/check/save a complete package, report outputs. |
| `xsa.tcl` | Open/check expected project/BD, export fixed XSA without bitstream into attempt staging, and report `include_bitstream=false`. |
| `runtime/checks.tcl` | Bounded live-object assertions and observed facts. |
| `runtime/observations.tcl` | Flat protocol-1 JSON observation writer. |

The templates are `operation.tcl.j2` plus one operation body. Use Jinja2 `StrictUndefined`, one typed context per operation and one tested Tcl value/list encoder. Package templates/runtime helpers as Python package data. Generation cannot depend on running from the source checkout.

The public `inspect` subcommand reads saved data without native tools. `inspect.tcl` is a separate native validation operation used inside a locked build before accepting reuse; it is not the implementation of the read-only public command.

Generate only operation types in the selected dependency closure. Record contexts as JSON beside scripts, with source origins/comments; keep attempt IDs/timestamps outside executable content. Each script accepts one existing empty attempt-results directory through `-tclargs`. Native commands stay visible in the operation body.

Phase 1 computes expected project/package/output locations offline, then requires the producer's native observations to match those bindings. Native inventory and generated wrapper paths remain observed facts. If later operations need paths unavailable offline, their host-side binding and rendered revision will need separate qualification. Tcl does not read project manifests or discover a different plan.

### Build transaction

1. Normalize the request and resolve canonical roots. Acquire the stable label lock, check ownership and surviving/uncertain native writers, then read or create the label request. Structurally invalid requests do not replace a previously accepted request.
2. Resolve current manifests/components/sources and record configuration/content identities. A source or manifest change during resolution fails as stale input. Compute the selected dependency closure and explain reuse/recreate decisions.
3. Generate and validate a complete immutable script/data package, atomically select it, and record the invocation. Invalidate current success advertisements for affected operations before executing replacements; keep historical receipts/logs.
4. For a reusable project candidate, run its qualified native inspection before accepting reuse. For changed project inputs, Phase 1 may recreate only `work/vivado/`; retain label metadata, package versions, and attempts. This decision belongs in Python.
5. Allocate a fresh attempt, logs and empty results directory. Persist a starting/ownership record before launching native code, then record child PID/start identity/process group. A coordinator crash in the uncertain start window blocks another writer rather than assuming no child exists.
6. Execute an argv list with explicit cwd, controlled child environment, script and log/journal paths. Hold ownership through native exit. Cancellation signals only the owned process group, waits for exit and records interruption. An active or uncertain orphan causes refusal; automatic adoption is Phase 3 work.
7. Require process success, well-formed protocol observations, exact project/part/tool identity, expected fresh products, qualified native completion, and unchanged producing inputs. Reject unknown/invalid native status, missing observations, corrupt XSA, or failed required settings.
8. Validate staged products, publish them, then write success receipts/current-artifact manifest last. Record failures with operation, reason, attempt/log paths and recovery context. A raw observation is never a success receipt.

Keep one small ensure-components → ensure-project → XSA dependency chain. Unchanged reuse still performs necessary live validation, but does not recreate products. App/documentation changes must not invalidate hardware. A missing declared dependency fails; hash relevant declared directories conservatively until finer enumeration is qualified.

**M1.2 exit:** one normal `build.sh build` command creates/reuses the reference project and publishes a checked XSA; source/manifest edits regenerate automatically. Offline `generate`, plan/status/inspection, safe clean, serialization, concurrency and failure tests pass. No qualified successful receipt can be produced by a fake old artifact.

## M1.3 — Components, full hardware surface, and aimbot

Existing tasks: D019, D021–D023 and remaining Phase 1 configuration/runtime portions.

### IP libraries and authored packages

Inventory existing selected libraries read-only. Package the tiny authored fixture with declared VLNV/top/filesets, optional `package.tcl` customization and explicit dependency order. Qualify native integrity/save behavior without synthesis/P&R.

Publish the complete package under `artifacts/ip/<component>/<package-id>/`, retaining HDL/XDC/metadata/assets. Select its exact published catalog root and validate it in a fresh catalog/instantiation. A package ID identifies producing inputs/tool context; valid published versions are never edited in place. A corrupt occupied version fails clearly in Phase 1 and requires owned cleanup or a new label; broader recovery is Phase 3.

Add `zybo_ip_reuse` and a component-enabled profile/configuration so two projects consume the same component sources with independent label-scoped workspaces/products. Source-IP internals must not also be flattened into final project direct RTL. Changed packaging inputs create a new package identity and invalidate affected consumers; independent projects/apps remain unaffected.

This proves packaging and reuse, not a CSI D-PHY implementation. Shared package caching and an IP-XACT abstraction remain outside this phase.

### Hardware settings, hooks, and BD contracts

Complete language/library/usage/source properties, XDC order, include/define mapping, generics, native project/parameter/run properties, profiles/repositories and compile-order handling. Qualification must establish native scope; fail incompatible group settings instead of silently broadening visibility.

Start hook support with ordered `post_project` Tcl while the project is open. The open project is available through native commands; `::dutchman::source_root`, `::dutchman::build_root` (the label root), `::dutchman::profile`, and `::dutchman::label` expose context. Track declared inputs and relative outputs under `<label>/work/hooks/`. Before project recreation, remove declared old output files; after sourcing each hook, require fresh outputs. Record them in project receipts. Other phases/languages fail as unsupported until implemented. Required settings and hook failures stop the build.

Require explicit BD entries with `name`, `format = "authored" | "vivado-export"`, `script` and declared included `inputs`. Authored scripts throw Tcl errors; their final return value remains ordinary data. Both adapters require expected design objects, validation, generated products and discovered wrapper paths.

Qualify the actual exported-script success/failure contract: aimbot has both `return 1` and `return 3`. Test both; unknown outcomes fail conservatively. Set/restore declared origin overrides and Tcl caller state without editing aimbot to conceal export behavior. The executable template and hand-prepared reference now reject every exported result except empty/`0`; authored final values remain ordinary data. Source the design in an isolated namespace while preserving the caller cwd and origin override.

### Aimbot comparison

Create a disposable consumer snapshot under ignored qualification output, with BD/XDC/design-owned input copies and explicit references to the existing pinned board/IP trees. Run the ordinary single-entry CLI against it; keep all manifests, workspaces and logs outside aimbot. Preserve its existing edits.

Observed baseline to recheck before execution:

- Aimbot commit `f0cf4ca0d5e555f1216d040d08f36b664445414d`; BD `prj/tpg_vdma/bd/tpg_vdma_bd.tcl`, defines `prj/tpg_vdma/tpg_vdma_defines.tcl`, constraints `prj/tpg_vdma/constr/tpg_vdma_pin.xdc`.
- Board revision `36f34ab687b7fa9c778b779d027f3bce63b3ace9`; IP revision `f4613fff005b098065fd5d619a2b88e55720a423`. Do not update pins to make reproduction pass.
- Twelve IP instances include PS7, `rgb2dvi:1.4`, VDMA, TPG, VTC, video output, clocking/interconnect/reset/concat blocks. PS segments include VDMA `0x43000000`, TPG `0x43C00000`, VTC `0x43C10000`.
- The legacy post-project file was empty at audit time. Preserve staged Makefile/untracked firmware notes; no consumer migration occurs in Phase 1.

Capture a legacy or checked-existing baseline in a separate disposable workspace. Compare normalized part/board/top, source/constraint order, cell paths/VLNVs/properties, ports, clocks/resets/interfaces, addresses, wrapper membership, and IP state. Record path/generated-order differences separately; unexplained semantic differences block completion. If a legacy defect blocks comparison, document it against versioned design intent rather than changing video logic or weakening acceptance.

**M1.3 exit:** authored reference and unchanged exported aimbot inputs produce valid projects and fresh XSAs without bitstream; shared library/package reuse is isolated and relocatable. No source/vendor mutation or unexplained semantic difference remains. Physical video/board behavior is untested.

## Implementation slices and acceptance

| Slice | Files/deliverable | Gate before expanding |
| --- | --- | --- |
| 0 — Model | `model.py`, `config.py`, `components.py`, `sources.py`, parser/resolution fixtures. | Complete project/software validation; ordered groups/conditions/overrides; two-project closure. |
| 1 — Native recipe | Runnable reference inputs, bounded native probe, support/qualification notes. | No-display project/BD/wrapper/XSA without synthesis/P&R on exact 2025.2 build. |
| 2 — Entry and state | Launchers, packaging/lockfile, CLI/API, workspace/records/input/planning modules. | Request updates, root resolution, generation transactions, read-only commands, ownership tests. |
| 3 — Rendering | Typed Vivado contexts, templates/helpers, quoting and generated fixtures. | Real Tcl data/no-injection round trips, strict missing-field errors, deterministic readable diffs. |
| 4 — Execution | Tool/process/execute/artifact modules and project/XSA integration. | One-shot build, unchanged reuse, automatic regeneration, checked publication, failure/cancellation/lock behavior. |
| 5a — Components | IP preparer/template, source fixture, second project and library fixture. | Fresh-catalog complete package, versioned products, two-project isolation, no source writes. |
| 5b — Full hardware | Native settings/scope/hooks and exported-BD adapter. | Scope/conflict checks, unsupported-setting failures, both export failure sentinels, authored ordinary return. |
| 6 — Equivalence | Aimbot snapshot harness and final qualification record. | Acceptance matrix and normalized baseline comparison pass with reproducible evidence. |

Use pytest for meaningful host/process/publication tests and real `tclsh` for serialization/helper behavior. Native tests require explicit tool/dependency configuration and report skipped when unavailable; skips do not qualify support. Install/export the Python package into a temporary environment to verify templates/helpers are included and source-checkout cwd is unnecessary.

| Scenario | Required evidence |
| --- | --- |
| Single-entry workflow | New-label one-shot build and saved-label repeat work; only `build.sh` is a shell entry point. Offline generation uses its subcommand. |
| Automatic refresh | RTL/header/BD/XDC membership and manifest edits refresh relevant inventories/packages; unrelated app/docs edits preserve hardware. Request/profile/goal changes preserve valid predecessors/history. |
| Offline boundaries | Generate starts no vendor tools; plan/status/inspect create no label/lock/workspace files and distinguish pending native checks. |
| Model/source semantics | Full software declarations validate during HW requests; ordered includes/defines/conditions/origins survive resolution; missing/cyclic/conflicting references fail. |
| Quoting/rendering | Whitespace, empty strings, Unicode, backslashes/braces/dollars/brackets/control characters remain data; NUL/invalid paths fail. Script/helper bytes are stable for identical inputs/context. |
| Native creation/export | DISPLAY absent; correct BD/products/wrapper/part/address metadata, fresh readable XSA without bitstream, native synth/impl unstarted. |
| Failure contracts | Missing IP, required property failure, Tcl errors, both exported failure returns, malformed observations and corrupt products yield nonzero failure with logs and no current success. |
| Input/record consistency | Edits during resolution/execution prevent mixed/stale publication. Current generation/receipt pointers never expose partially written packages. |
| Ownership/cleanup | Competing writers and active/uncertain orphans are refused; cancellation awaits exit. Clean/rebuild serialize through the same stable lock; wrong owners/escaping symlinks fail. |
| Portability | Independent consumer/submodule names, another cwd, custom build root, and paths with spaces; no machine paths in tracked configuration. |
| Reusable IP | Two projects/labels reuse source definitions with independent complete packages; published-location validation passes and shared sources are unchanged. |
| Qualification limits | Mode `1`, synthesis/P&R/software execution and stage restart fail as unsupported in Phase 1. Installed API presence alone never completes a gate. |
| Aimbot equivalence | Exact pinned inputs and normalized inventories have no unexplained semantic change; existing edits survive. |

Exact commands/results are retained in [qualification](evidence/phase-1/qualification.md). Dxxx tasks spanning later phases stay unchecked. Phase 1 implementation does not authorize source commits or pushes.
