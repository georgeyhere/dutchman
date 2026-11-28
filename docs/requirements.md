# Requirements

High-level baseline revised 2026-11-04. These requirements describe the full intended behavior. The Phase 1 project/IP/XSA-without-bitstream slice is implemented; hardware implementation, firmware, and consumer migration remain later work. The [technical specification](spec.md) defines the architecture. The [implementation plan](plan.md) tracks delivery; [Phase 1](phase-1.md) details the first implementation.

## Purpose and scope

Provide a reusable headless SoC build flow, initially for Linux, Vivado/Vitis 2025.2, and Zybo Z7-20. Separate generic build responsibilities from aimbot's video design while preserving practical source editing, incremental builds, explicit restart, and useful diagnostics.

A consumer repository contains named projects. Each project defines one hardware image and its associated firmware/software. Reusable RTL/IP components may live outside project directories or in separately pinned repositories.

The human workflow uses one `build.sh` entry point. A normal build resolves inputs, generates scripts when needed, and executes the request in one invocation; offline generation is an optional subcommand. Workspaces are disposable and retained between invocations for reuse/resume. Source definitions remain authoritative outside the workspace.

## High-level use cases

1. **Human-driven development:** a developer builds an inspectable request in one invocation, reuses its label, edits sources/configuration, and rebuilds. Readable scripts, plans, reports, and stage controls support debugging without a GUI.
2. **Agent-driven development:** an agent uses the same engine through structured requests/results, discovery, plans, status, artifacts, and actionable failures. Agent-specific integration remains later work; the primary shell frontend must preserve a callable, machine-readable boundary.

## Functional requirements

| ID | Delivery | Requirement and acceptance |
| --- | --- | --- |
| R01 | Core | A consumer pins Dutchman as a submodule and exposes one thin `build.sh` frontend for building, offline generation, and diagnostics. Configuration, dependency handling, vendor commands, and state belong in the Python engine. Two consumers work without changing the core or depending on the submodule directory name. Make may wrap the interface optionally. |
| R02 | Core | A complete project definition declares one hardware image, component references, part/board/top, sources/constraints/BD inputs, native settings, and software platforms/domains/apps. Validate structure and named references before planning; hardware requests accept software sections without requiring software execution. |
| R03 | Core | A request whose goal is project preparation recreates or reuses the native Vivado project, BD, generated products, and wrappers in batch mode. Missing required inputs, failed native settings/scripts, and invalid design objects stop execution. |
| R04 | Core | Authored and exported IP Integrator Tcl use explicit input contracts. Preserve aimbot's exported BD initially; a small authored example proves GUI-free authoring. |
| R05 | Core | Public operations cover project preparation, synthesis, optimization, placement, optional physical optimization, routing, bitstream, XSA, platform/BSP, and application build. Supported resources and native options are configurable. |
| R06 | Core | Fresh, repeated, interrupted, resumed, and restarted builds have defined behavior. Repeating a labeled build reuses valid work. Source and manifest changes refresh resolution/generation automatically and trigger affected rebuilds through the same build command. |
| R07 | Core | Success requires qualified native completion, fresh expected artifacts, unchanged producing inputs during execution, and applicable quality gates. Failures propagate through the engine/frontend with structured context and nonzero status. |
| R08 | Core | One XSA operation takes a bitstream-inclusion option. Mode `0` needs project preparation without synthesis/P&R; mode `1` ensures and includes a matching completed bitstream. Default inclusion is `0`. Mode-specific identities/products prevent clobbering; compatibility uses hardware-definition lineage. |
| R09 | Core | Headless Vitis creates/reopens a platform and standalone Cortex-A9 domain, applies BSP settings/libraries, builds it, and records the exact valid platform export. |
| R10 | Core | An application request builds declared C/C++ sources against its domain/BSP and publishes ELF/build/link evidence. Include paths, definitions, compiler/linker settings, and linker policy are versioned. App-only changes do not rerun hardware. |
| R11 | Core | Combined hardware/software requests ensure compatible bit/XSA/platform/ELF products with explicit dependencies. Software alone uses an XSA without bitstream and does not require P&R. Build execution does not imply deployment. |
| R12 | Core | Discovery, doctor, plan, status, input inspection, logs, reports, fingerprints, and provenance explain selection, failure, and reuse. Read-only inspection works without vendor tools and reports where live checks are still needed. |
| R13 | Core | All mutable build state/products stay under an owned consumer build root, default `build/<label>/`. Consumer, component, and Dutchman roots resolve independently of caller cwd. Native workspaces are isolated per label; machine paths come from local tool configuration. |
| R14 | Core migration | Integrate aimbot through thin compatibility wrappers with documented command/output changes. Preserve its video sources, constraints, BD behavior, simulation ownership, and existing edits. Retire duplicate generic logic after equivalent builds pass. |
| R15 | Later | Discover/select a unique board, initialize Zynq PS/DDR, program PL, download/start a matching ELF, and capture UART. Qualify with a bounded smoke test. |
| R16 | Later | Generate a matching Zynq-7000 FSBL/bit/application BIF/Bootgen bundle and prove cold SD boot. Media writing and flash programming remain separately scoped. |
| R17 | Later | Feed a traceable hardware handoff into a qualified Linux backend, track image inputs, and prove serial boot on Zybo. |
| R18 | Core | Support named configuration, native property bags, reusable filesets/components, hooks, profiles, software relationships, and provenance through Python-owned resolution/generation. |
| R19 | Core | Generation writes a recorded request, inspectable resolved input model, and deterministic readable operation scripts without invoking vendor tools. Normal builds perform this generation stage automatically for changed inputs/configuration and retain the actual package used by each attempt; `build.sh generate` stops before execution. |
| R20 | Core | Both Python and generated Tcl satisfy the [readability contract](generated-tcl.md): small typed preparation/rendering boundaries, visible native commands, bounded helpers/templates, and one owner per planning rule. |
| R21 | Core | Multiple projects share a repository/components while each defines one hardware image. A project may have several labeled build instances with independent native state; profiles select declared project configurations. Generated vendor projects remain disposable artifacts. |
| R22 | Core | Declare reusable RTL, existing packaged-IP libraries, and authored IP to package. Resolve explicit dependencies, package into owned output before catalog/project creation, and verify complete relocatable packages and two-project reuse without source/vendor mutation. |
| R23 | Architecture now; agent qualification later | Human and agent drivers share one engine and versioned machine records for discovery, planning, execution/status/cancellation, artifact/log references, and failures. A dedicated agent transport/SDK is outside the initial frontend implementation. |
| R24 | Core | A label binds one project, selected profile/configuration, goals, options, and workspace. A normal build creates or refreshes that binding and performs any necessary generation while preserving valid state/history. Existing labels reuse recorded selectors; explicit build options update goals/profile/overrides, while current manifests remain authoritative. Cleaning removes only the selected owned workspace. |
| R25 | Core | Model ordered source groups with language/library, ordered include paths, private versus exported header visibility, macro definitions, and origin. Preserve semantic order and inheritance. Detect conflicting settings or unsupported native scoping rather than silently changing them. |
| R26 | Core model; additional flows later | Express source-selection conditions separately from build goals. Record effective flow/tool/configuration context and why files/settings were included. Make the resolved component/source model and rendering inputs inspectable as data. |
| R27 | Core identity; broader dependency management later | Separate declared dependencies, exact selected revisions/paths, and current working-tree content. Record explicit component overrides and relevant dirty inputs. Generation/build must not silently update dependency versions or fetch undeclared inputs. Existing pins/paths are sufficient initially. |

## Quality requirements

| ID | Requirement |
| --- | --- |
| Q01 | Normal generation, build, resume, firmware, packaging, and board workflows are headless. GUI inspection is optional. |
| Q02 | After explicit provisioning, normal generation/build requires no network downloads, AI service, MCP server, Docker, or remote scheduler. |
| Q03 | Record the request, effective configuration, dependency identities, ordered input selection, dirty-content hashes, tool/generator identity, and producing artifact hashes. Identical bitstream bytes across builds are not promised. |
| Q04 | One writer owns a labeled workspace; competing writers fail clearly. Separate labels can build independently subject to resources/licenses. Interrupted work retains logs and cannot publish partial success. |
| Q05 | Invalidation is conservative and content-based, including source membership, included files, source conditions, includes/defines, component/packaging inputs, and hooks. Explain the earliest affected operation. |
| Q06 | Failures identify the operation, reason, command/attempt, native log, and recovery context. Timing/DRC policy has explicit waivers; failed quality cannot become accepted success. |
| Q07 | Test the engine without proprietary tools; use installed-tool integration evidence to establish vendor semantics. |
| Q08 | Version project/machine contracts and adapter compatibility. Initially qualify Linux + 2025.2 + Zynq-7000; unsupported capabilities fail clearly. |

## Boundaries

Initial delivery covers project/components, hardware, XSA, and standalone firmware. Board/SD/Linux and dedicated agent integration retain separate qualification gates. Existing aimbot simulations remain consumer-owned until an explicit migration.

A general remote package/version resolver, shared IP cache, arbitrary build plugins, RTL-parser-based pruning, a BD DSL, automatic IP upgrades, Non-Project Mode, distributed execution, HLS/accelerator packaging, RTOS support, simulation regression extraction, and video algorithm changes are outside initial delivery. Source conditions do not require introducing a general expression language upfront.

Current documentation defines Dutchman directly and remains self-contained. The usage model defines the single-entry CLI; Phase 1 gives its implemented file/module/script layout and source-schema slice. The [support matrix](evidence/phase-1/support-matrix.md) distinguishes qualified support from the remaining design contracts.

## Acceptance scenarios

1. **Clean setup:** provision pinned dependencies/tools and run one combined build request under a label; obtain traceable bit/XSA/platform/ELF/report products without GUI interaction.
2. **Daily edits:** change RTL or C, run the same label's build command, and rebuild only affected work without a separate generation step.
3. **Explicit configuration:** change manifests or explicitly update goals/options/profile through the same build command; preserve compatible completed stages/history and invalidate affected work.
4. **Resume/restart:** stop at placement, continue in another process, and explicitly restart a qualified boundary while retaining valid predecessors.
5. **Failure/interruption:** inject native Tcl/C failure, change an input mid-run, or terminate work; preserve evidence and publish no false success.
6. **Isolation/clean:** use two labels, two projects, concurrent invocations, and paths with spaces; cleaning one workspace preserves sources and other builds.
7. **Project/components:** two projects consume a shared library and a tiny authored IP with valid packaging/source/header boundaries and correct invalidation.
8. **Software independence:** build BSP/ELF from a current XSA without P&R; changed hardware contracts cannot reuse stale software.
9. **XSA modes:** export mode `0`, then mode `1`; verify prerequisites/content and preserve both packages of the same hardware definition.
10. **Generation/inspection:** inspect resolved JSON and annotated scripts; confirm stable rendering, source-order/include precedence, explicit selection reasons, and safe value encoding.
11. **Dependency development:** select an explicit local component override, edit its sources, and see the override/dirty identity plus affected consumers in diagnostics.
12. **Migration:** aimbot's recreated hardware/software configuration matches its recorded design intent with every semantic difference explained.
