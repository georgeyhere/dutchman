# Dutchman capabilities

This inventory groups Dutchman's requirements and planned delivery. The [spec](spec.md), [project/component model](project-model.md), and [roadmap](plan.md) define behavior and acceptance. Revision: 2026-11-04. The single-entry CLI and detailed first implementation are specified in [usage](usage-model.md) and [Phase 1](phase-1.md). The [support matrix](evidence/phase-1/support-matrix.md) records the implemented Phase 1 subset; this inventory also includes later work.

| ID | Capability | Contract | Delivery |
| --- | --- | --- | --- |
| C01 | Reusable submodule and multiple projects | Named one-image project manifests, pinned submodule, one thin `build.sh` frontend. | Core |
| C02 | Tool qualification | Declared releases, local installation discovery, capability checks, support matrix. | Core |
| C03 | Hardware identity and settings | Typed part/board/top plus native project properties and parameters. | Core |
| C04 | Native run configuration | Preserve native dotted synthesis/implementation property names. | Core |
| C05 | Reusable filesets | Literal paths, deterministic globs/exclusions, ordered groups and explicit source conditions. | Core |
| C06 | Per-file metadata | Language/library/order, include precedence, private/exported headers, definitions, and qualified native scope. | Core |
| C07 | Generics and profiles | Explicit generic/resource/run/quality overrides for the same project. | Core |
| C08 | Hooks | Ordered scripts with declared inputs/outputs and documented tool context. | Core common phases |
| C09 | Block-design reconstruction | Named authored/exported Tcl inputs, validation, products, wrapper discovery. | Core |
| C10 | Software relationships | Named platform/domain/application definitions in the complete SoC project. | Core |
| C11 | XSA export modes | One `xsa` operation with `include_bitstream=0|1` and explicit prerequisites. | Core |
| C12 | App sources and build settings | Explicit reference/copy modes, flags/includes/libraries, linker policy. | Core |
| C13 | Platform and BSP build | Explicit CPU/OS/BSP settings, shared domains, exact platform export identity. | Core |
| C14 | Input and artifact provenance | Relevant input/dependency/dirty hashes, tool identities, producing lineage. | Core; generated RTL/C constants later |
| C15 | Reports and products | Stable artifact paths/manifest, immutable attempt logs, quality evidence. | Core; distributable packaging later |
| C16 | Stage control | Recorded goals, live-source rebuilds, valid reuse, qualified stop/restart boundaries. | Core |
| C17 | Diagnostics and generation | Offline generation/inspection, doctor/plan/status, actionable failures, explicit required-setting validation. | Core |
| C18 | Reusable IP components | RTL and existing libraries, source-IP packaging, correct products/OOC prerequisites. | Core; validated shared cache later |
| C19 | SD boot packaging | Matching FSBL/bit/ELF, explicit BIF/Bootgen, cold-boot evidence. | Phase 7 |
| C20 | Simulation sets | Named sets reusing filesets; xsim/pass markers first, additional adapters later. | Post-core |
| C21 | CI integration | Machine results/artifacts, changed-project planning and templates. | Post-core |
| C22 | Configuration/hierarchy inspection | Inspectable resolved inputs/rendering context, origins/selection reasons; hierarchy reports later. | Core inventory |
| C23 | Human and agent drivers | A shared callable engine with one shell entry point and structured machine requests. | Architecture now; agent qualification later |
| C24 | Disposable labeled workspaces | Recorded project/configuration/goals, owned `build/<label>/`, automatic resolution/generation, retained state/history. | Core |
| C25 | Dependency identity and local overrides | Separate declaration, exact selection, and working content; explicit named overrides and no implicit downloads/updates. | Core identity; general resolver later |

## Configuration and implementation

One project manifest owns identity, hardware configuration, shared component references, software relationships, profiles, quality, and provenance. Reusable components own their own sources and paths. The [specimen](../examples/zybo-z7-20/dutchman.toml) demonstrates the proposed structure; its placeholder design inputs do not establish runtime support.

Keep native property names, for example `hardware.runs.impl_1."STEPS.PLACE_DESIGN.ARGS.DIRECTIVE"`. Validate structural conflicts before execution and native capability/value support in the vendor adapter. Required settings cannot be skipped silently.

Python owns parse → validate → resolve → plan → generate → execute → inspect → publish. Generated Tcl contains visible native operations and small live-state helpers. Vitis uses its supported Python API in its vendor environment. Keep the planner independent of frontend code so human and agent drivers share the same operations and correctness checks.

Success requires qualified native completion, fresh valid outputs, unchanged producing inputs, and applicable quality/compatibility evidence. Treat unknown Vitis statuses as failures, verify source synchronization, and preserve exact workspace/component identity. Software requests XSA mode `0` without P&R; deployment products use mode `1` with a matching bitstream.
