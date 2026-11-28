# Technical specification

High-level contract revised 2026-11-04. This specifies the full behavior and architecture, delivered incrementally. [Requirements](requirements.md) define acceptance; [research](research.md) records evidence. The [usage model](usage-model.md) defines the CLI and [Phase 1](phase-1.md) supplies its initial implementation layout. The Phase 1 project/IP/XSA-without-bitstream slice is implemented and [native-qualified](evidence/phase-1/qualification.md); later-phase operations remain planned.

## System model and ownership

A consumer repository can contain multiple named Dutchman projects. Each project defines one hardware image and its associated software platforms/domains/apps. Projects can share components located inside or outside project directories. The generated Vivado/Vitis projects are disposable realizations of these definitions.

| Concept | Role |
| --- | --- |
| Project | Versioned SoC system definition: one hardware design, component references, software relationships, and declared configurations. |
| Component | Reusable RTL, an existing packaged-IP library, or authored IP to package; owns its source paths and dependencies. |
| Profile | A declared configuration of the same project, including permitted generic/native/resource/quality settings. |
| Goal | Requested outcome such as project preparation, bitstream, XSA, or software; prerequisites are derived by the engine. |
| Label | A named build instance binding a project, profile/configuration, goals/options, and owned workspace. |
| Generation | A recorded configuration/resolution/rendering revision within that workspace. |
| Attempt | One execution with its producing input/generation identity, native observations, logs, and result. |

Labels are unique within the selected consumer build root and remain bound to one project. Multiple labels can instantiate the same project/profile independently. A changed request can be built or generated into an existing compatible label without discarding its valid completed work or attempt history. Unrelated hardware images belong to different projects.

The consumer owns manifests, RTL, BD Tcl, constraints, firmware, component declarations, and pinned dependencies. Dutchman owns generic resolution, planning, readable generation, execution/state, validation, and publication. Native work never writes component/vendor source trees.

## Frontend and lifecycle

One thin `build.sh` launcher calls the Python application boundary. Make can wrap it for consumer compatibility. Shell code locates the provisioned host interpreter and forwards arguments; Python owns configuration, dependencies, state, generation, and vendor execution.

Proposed command spelling:

```sh
./build.sh build --project hdmi_tpg --label hdmi-dev --target project
./build.sh build --label hdmi-dev

# Change the request and build it in one invocation.
./build.sh build --label hdmi-dev --target xsa --include-bitstream=1

# Optional offline inspection path through the same entry point.
./build.sh generate --project hdmi_tpg --label review --target xsa
```

The CLI uses explicit subcommands; the [usage model](usage-model.md) owns argument/default semantics. A new label requires project and target selection. An existing label supplies recorded selectors; explicit request options replace the corresponding fields, and current manifests supply the current project configuration. A label cannot be rebound to another project. Multiple goals form a dependency union, not a manually ordered sequence.

A normal build loads/updates the request, parses and structurally validates the complete project, resolves its selected component/source closure, plans supported operations, generates any required package, executes qualified native work, and validates/publishes products. Generation is an internal stage, so source edits, source membership changes, manifest edits, and explicit request updates do not require a separate preparation command. Compare stage-relevant identities to retain compatible work and history.

The optional `generate` subcommand performs the same offline resolution/planning/rendering and records the request/package, then stops before vendor execution. It cannot certify native capability or success. Expected native products may remain late-bound until observations identify their actual paths. A later build rechecks live inputs rather than treating an older package as a frozen snapshot.

Record the request's selectors/explicit overrides separately from effective configuration and resolved input identity. Repeated builds resolve current manifests under those selectors; changing a profile recomputes inherited configuration rather than carrying forward flattened values from the old profile. Target lists replace the previous list when supplied. Removing a recorded override has an explicit reset control; omission alone retains it.

Inputs changing during a native operation prevent publication. Configuration edits between invocations cause automatic re-resolution; concurrent edits during resolution or execution cause a stale-input failure rather than an internally mixed package. A separate frozen-input mode is outside the initial contract.

Generation/build mutations use one stable per-label lock under `<build-root>/.dutchman/locks/`. Cleaning removes only the label directory while retaining that lock file, preventing a cleanup/recreation race through two different lock inodes. Read-only discovery/plan/status/input inspection works without native tools and identifies pending live checks. Planning must not create locks, labels, generated files, or tool processes.

## Component and source resolution

Project manifests use versioned TOML with explicit paths and named hardware/software relationships. Parse the complete definition even when only hardware executes; an absent software executor does not make valid software declarations invalid. Native software checks run only when that branch is executed.

Components resolve their own relative paths against their own manifests. Project-owned paths resolve against the project manifest, with an explicit consumer root where needed. Directory names/layout and the Dutchman installation name are not fixed assumptions.

Initial component kinds are:

- `rtl`: source/constraint groups consumed directly by hardware.
- `ip-library`: an existing packaged-IP repository consumed read-only.
- `ip`: authored sources and native metadata/customization used to create a complete owned IP package before the consuming project/catalog.

Resolve the selected dependency closure deterministically; reject missing/cyclic references, inconsistent identities, duplicate supplied VLNVs, and incompatible file declarations. Dependencies provide inputs/catalogs and do not implicitly instantiate hardware. An IP's internal packaging RTL must not also be flattened into the final project's direct sources.

The resolved input model is a first-class data artifact. It records the component graph, exact selected dependency paths/revisions, relevant dirty content, source membership/order, effective settings/context, origins, and selection reasons. Human-readable JSON and generated-source annotations make this inspectable before native execution. Per-operation rendering contexts can be inspected through the same data boundary.

Source groups retain:

- Ordered files and language/library/file metadata.
- Ordered include search paths with private/exported visibility intent.
- Explicit macro definitions and inheritance.
- Source-selection conditions and their effective context.
- Component/manifest/fileset origins.

Preserve meaningful order through flattening, including HDL declarations, XDC processing, and include precedence. Sort only unordered data. Source-selection conditions describe flow/tool/configuration applicability; they are distinct from goals such as project or XSA.

Native adapters validate how these settings map to actual tool scopes. They must reject incompatible macro values or unsupported visibility rather than silently globalizing settings, replacing definitions, or reordering includes. Per-component declarations do not by themselves establish per-file compilation isolation in Vivado.

Dependency intent, exact selection, and working-tree content are separate records. Existing submodule pins and explicit local paths are sufficient initially. Builds do not re-resolve version constraints, update remotes, or implicitly provision inputs. Local development overrides explicitly name components, participate in the recorded build request, and appear in resolved identity/status. Machine/tool configuration cannot silently substitute design sources.

## Configuration contract

The existing manifest structure remains the starting point; the [project/component examples](project-model.md) and [specimen](../examples/zybo-z7-20/dutchman.toml) illustrate it. The [Phase 1 source-schema slice](phase-1.md#initial-source-schema-slice) defines the implemented include/define/condition fields. The current adapter requires compatible effective include/define settings across directly consumed HDL groups and rejects unsupported scoping.

| Area | Declared information |
| --- | --- |
| Project/toolchain | Identity, descriptions/default apps, required releases; local configuration supplies installation paths. |
| Filesets/components | Literal files, deterministic globs/exclusions, metadata, ordered groups, component aliases/dependencies. |
| Hardware | One part/board/top, selected components/sources/constraints, named authored/exported BDs, board/IP repositories. |
| Native settings | Project properties, parameters, typed generics, dotted run properties, resources, and explicit profiles. |
| Hooks | Ordered scripts with language, declared inputs/outputs, and native execution context. |
| Software | Named platforms, processor/OS/BSP domains, applications, source mode, build/linker settings, and external XSA when selected. |
| Quality/provenance | Acceptance policy, explicit waivers, relevant input selection, and producing identities. |

Reject unknown keys, duplicate/invalid names, dangling references, missing required inputs, empty required globs, unsupported modes, and conflicting settings before expensive execution. Native property bags preserve vendor names, including dotted run settings; structural validation rejects convenience/native conflicts and protected identity changes. Live adapters validate property/value support and fail required unsupported settings.

Configuration precedence is defaults, project, selected profile, then explicit recorded request overrides. Maps merge by key and scalars replace; list behavior must be explicit and preserve semantic order. Record the effective configuration and its origins. Paths are data without shell-expression expansion. Generated names cannot escape owned output.

Relevant included Tcl, headers/data, generated prerequisites, and hook inputs must be declared or inventoried; missing dependencies fail closed. Until dependency enumeration is precise, hash declared input directories conservatively. Operational job/log settings do not invalidate completed products unless qualification establishes a semantic effect; record them with each attempt.

## Engine and generated scripts

The engine separates parse/validate/resolve, planning, typed operation preparation, rendering, execution, inspection, and publication. Keep these responsibilities in ordinary Python. Host Python initially supports 3.10+, with a TOML compatibility dependency where needed; Vitis Python executes in the vendor environment.

Generate deterministic focused Tcl/Vitis operation scripts from resolved models. Use small typed contexts and strict templates; retain one common envelope plus one operation body. Native commands remain visible. One tested Tcl value/list encoder handles all data substitutions. Generated code does not discover sources, inspect Git, parse manifests, merge profiles, or duplicate the planner.

Live Tcl performs native object queries, project/BD/IP checks, property application, run control, reports, and exports. Small runtime helpers assert facts or report observations. They do not choose a new build/recovery policy. Source-IP packaging follows the same boundary, with explicit native customization for interfaces/parameters where required.

Retain each generated package with effective inputs, renderer/runtime identity, script hashes, and rerun information. Atomically select a complete package through `current.json`; request/resolved/context records reside inside that immutable revision. Retain per-invocation plans/results separately so changing a label's request cannot alter historical execution evidence. Attempts receive fresh staging/results directories separately from deterministic script content. Manual script reruns aid debugging; normal publication still requires host ownership/freshness/quality checks.

## Goals and XSA handoff

```mermaid
flowchart LR
  components[Selected components / IP packages] --> project[Project / BD / products / wrapper]
  project --> xsa0["XSA: include_bitstream=false"]
  xsa0 --> platform[Platform / domains / BSP]
  platform --> apps[Applications]
  project --> synth[Synthesis]
  synth --> opt[Optimize]
  opt --> place[Place]
  place --> physopt[Optional physical optimization]
  physopt --> route[Route]
  route --> bit[Bitstream]
  bit --> xsa1["XSA: include_bitstream=true"]
```

There is one XSA goal with `include_bitstream=0|1`, default `0`. The inclusion option changes both prerequisites and archive content. Mode `0` uses project/BD preparation without synthesis/P&R; mode `1` requires a matching completed bitstream. There is no separate metadata-export goal.

The `hw` aggregate requires the bitstream and mode `1`; `sw` consumes mode `0`, while `all` ensures both hardware and software branches when declared. Aggregate requests derive these modes explicitly, and contradictory goal options fail clearly. An explicitly supplied external XSA is a hashed software-only hardware input; it cannot silently replace a local hardware/software bundle contract.

The two XSA modes are packages of the same hardware definition and use separate identities/products. Hardware and software record a common software-visible hardware lineage. Register maps, interrupts, clock/PS settings, or relevant component/BD changes refresh affected XSA/BSP/apps; implementation-only changes need not rebuild software when its contract is unchanged.

Initial hardware execution uses Vivado Project Mode and its native runs/checkpoints. Authored/exported BD Tcl retain explicit contracts and discovered product/wrapper paths. Source-IP packages are complete relocatable owned repositories and are verified from their published locations. Publish source-IP packages into immutable versioned directories and select their exact catalog roots; replacing a nonempty package directory in place is not assumed atomic.

## Reuse, restart, and success

Normal builds ensure the request's goals and reuse valid predecessors. A stage is reusable only when relevant input identity matches, required products validate, and native state agrees. Native run/checkpoint state is authoritative; host receipts provide identity, freshness, and quality evidence.

Content-based invalidation includes source membership, headers, include/define settings, effective source conditions, component/package inputs, BD/XDC, native options, and declared hook inputs. Unrelated app/documentation edits do not invalidate hardware. Explain which input changed and the earliest affected operation.

Stop/restart controls apply to qualified operation boundaries. Explicit restart invalidates the selected boundary and descendants while preserving valid predecessors. Unsupported combinations fail with recovery context. Disabled optional physical optimization is recorded as skipped. Changing a label's request is not an implicit destructive reset.

After failure/interruption, reconcile receipts with actual native state before another writer starts. A dead coordinator is not proof that its child tool exited. Active or uncertain orphan work blocks another writer until explicitly reconciled. Cancellation affects only owned processes and waits for exit. Preserve logs and historical attempt records.

Publish only after process success, qualified native completion, valid fresh artifacts, unchanged producing inputs during execution, and required quality/compatibility checks. Observations are not success receipts. Stage products first and atomically publish validated files/manifests, with success recorded last. Invalidated products cannot remain advertised as current.

Timing, DRC, routing, and unwaived critical-warning policy form part of acceptance. A policy change can reevaluate saved evidence without rerunning unrelated native work when that evidence is sufficient.

## Disposable labeled workspaces

Default layout (stable locks are outside disposable label directories):

`<consumer>/build/.dutchman/locks/<label>.lock`

```text
<consumer>/build/<label>/
  owner.json
  current.json
  generated/<generation-id>/request.json
  generated/<generation-id>/resolved.json
  generated/<generation-id>/plan.json
  generated/<generation-id>/contexts/
  generated/<generation-id>/manifest.json
  invocations/<invocation-id>/
  attempts/<operation-key>/<attempt>/results/
  state/
  logs/
  reports/
  work/ip/<component-name>/
  work/vivado/
  work/vitis/
  artifacts/ip/<component-name>/<package-id>/
  artifacts/hardware/design.bit
  artifacts/hardware/xsa/no-bitstream/design.xsa
  artifacts/hardware/xsa/with-bitstream/design.xsa
  artifacts/software/<app>/<app>.elf
  artifacts/manifest.json
```

These filenames describe artifact roles; exact record schemas are versioned during interface implementation. The build root is configurable, including a consumer's `lib/` convention, while preserving explicit ownership and label lookup. Each command using a custom root must select it consistently; a label is unique only within that root.

Disposable means reproducible from authoritative sources and declared dependencies. Retain the workspace between runs to support reuse/resume. Native working state and packages are label-scoped; shared component sources remain read-only. A full label cleanup resets that build instance without affecting project definitions or other labels.

Ownership records identify the canonical consumer/build root, label, and project. Current generation state references the selected configuration without making it an immutable ownership field. Lock the workspace for mutations, retain ownership while native writers are active, and reject cleanup outside the owned tree or through escaping paths/symlinks. Relocating vendor workspaces is not assumed safe; regenerate/recreate them when canonical roots change.

Operation keys distinguish per-component packaging and XSA inclusion modes. Receipts record request/generation/input/tool identities, predecessors, native state, products/hashes, quality, timestamps, and log references. Status reports candidate reuse versus live-confirmed state and gives exact artifact paths.

## Human and agent drivers

Humans use the single shell frontend and readable diagnostics. Agents can use the same callable engine through structured requests/results, beginning with versioned CLI/JSON support. Optional later API/MCP adapters reuse the same model, planner, executor, and validation rules.

Provide discovery, capabilities, request/plan inspection, resolved inputs, invocation status/cancellation, artifact/log references, and structured failure categories. Human console output is a presentation of those same results. Long builds have durable attempt identities; an agent-specific daemon, SDK, or repair loop is later work.

## Vendor qualification and delivery boundaries

Initially qualify Linux, Vivado/Vitis 2025.2, and Zybo Z7-20. Installed command/API availability alone is insufficient evidence of a working native flow. Preserve the [generated-script readability contract](generated-tcl.md) and validate concrete scripts against installed tools.

Qualify exported-BD failure returns as well as Tcl exceptions; authored final values remain ordinary data. Check exact project/part/native run identity, freshness, artifacts, and terminal status. Use qualified native continuation/reset semantics and do not infer success from progress percentages. See [run-control reference](https://docs.amd.com/r/2025.2-English/ug835-vivado-tcl-commands/launch_runs) and [XSA export reference](https://docs.amd.com/r/2025.2-English/ug835-vivado-tcl-commands/write_hw_platform).

The Vitis adapter creates/reopens the selected platform/domain, applies BSP settings, builds it before dependent applications, records the exact valid export, and validates fresh ELF products. Source reference/copy mode is explicit; copied sources synchronize deletions. Typed native failure/in-progress/unknown statuses and failed required settings cannot count as success. Use the release-qualified client/server lifecycle and supported native build/linker settings.

Later board operations require stable target selection, matching artifacts, explicit Zynq PS/DDR initialization, board ownership, and UART evidence. SD boot requires a matching FSBL/BIF/Bootgen bundle. Linux has its own backend/device/release qualification and serial-boot gate.

A remote version solver, shared IP cache, general plugin framework, RTL parser/pruning system, additional device families, and dedicated agent transport remain separately scoped. The implementation plan and Phase 1 detail use this single-entry lifecycle. Source-schema and native support are qualified through their milestone gates.
