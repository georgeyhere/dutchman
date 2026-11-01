# Hog feature and schema adaptation

User direction, 2026-10-31: borrow Hog's features/schema concepts extensively and implement Dutchman independently. Prefer Python-controlled Tcl generation to large hand-maintained Tcl control scripts. The earlier backend/vendoring recommendation is superseded. This is semantic adaptation, not `hog.conf` compatibility or a runtime code import. Detailed contracts: [spec](spec.md).

| ID | Hog concept | Dutchman representation | Delivery |
| --- | --- | --- | --- |
| H01 | Submodule/multiple projects/descriptions | Discovered named manifests, descriptions/defaults, pinned build submodule | Core |
| H02 | Tool/version header | `toolchain` table; local installation discovery and capability checks | Core |
| H03 | `[main]`, `[parameters]` | Typed hardware identity plus native `project_properties` and `parameters` | Core |
| H04 | `[synth_1]`, `[impl_1]` | `hardware.runs.<name>` with native dotted property names | Core |
| H05 | Source/constraint/external lists | Named reusable `filesets`, globs/exclusions, declared external roots | Core |
| H06 | Per-file metadata | Library, type, usage, ordering and scoped native properties | Core |
| H07 | Generics and flavors | `hardware.generics`, named profile resource/generic/run/quality overrides | Core; wider flavors later |
| H08 | Creation/build hooks | Ordered `hooks.<phase>` scripts, language, declared inputs/outputs, context | Core common phases |
| H09 | Sourced Tcl generation/BD | Explicit block-design script/include inputs, authored or exported | Core |
| H10 | Named platform/app sections | Named platform/domain/app maps and validated references | Core |
| H11 | Pre-synthesis XSA/Vitis-only | Early metadata branch, independent software target, explicit external XSA | Core |
| H12 | Source import/reference and app flags | Explicit source mode, supported native app settings, linker policy | Core |
| H13 | Automatic BSP/platform build | Explicit CPU/OS/BSP config/libraries; shared domain/app dependencies | Core, expanded for SoC use |
| H14 | Git/version identification | Input/dependency/dirty hashes and artifact provenance | Core; generated RTL/C constants later |
| H15 | Binary/report export | Stable products/manifest, attempt logs and quality reports | Core; distributable packages later |
| H16 | Partial workflows/reset controls | Daily project/hw/sw/all, expert stages, automatic reuse, `TO`/`RESTART` | Core |
| H17 | Config/list/environment checks | `doctor`, `plan`, `generate`, `status`, required-setting validation | Core |
| H18 | IP products/status/reuse | Parent-aware IP generation, OOC prerequisites, explicit version checks | Core correctness; validated cache later |
| H19 | BIF/Bootgen/processor handling | Matching FSBL/bit/ELF boot manifest and device-specific architecture | M7 |
| H20 | Simulation sets/cocotb/pass markers | Named simulation sets reusing filesets; xsim first, adapters later | Post-core |
| H21 | Project-aware CI/artifacts/badges | CI-neutral machine results, changed-project planning/templates later | Post-core |
| H22 | Hierarchy/list/config inspection | Resolved input inventory and effective config; hierarchy report later | Core inventory |
| H23 | Custom commands/multi-vendor breadth | Focused typed operations and hooks initially | Broad plugin/multi-vendor framework deferred |

The intent is broad feature coverage without importing mandatory repository layouts, CERN/GitLab release policy, interactive setup, legacy Vitis Classic, or Hog's global Tcl procedure structure. Existing aimbot simulations remain consumer-owned until a dedicated migration.

## Schema shape

Use TOML named sections to retain Hog's useful data relationships while making the SoC domain explicit. A single manifest owns identity/defaults, filesets, hardware settings, hooks, platforms/domains/apps, profiles, quality, and provenance. [The Zybo specimen](../examples/zybo-z7-20/dutchman.toml) demonstrates the core shape. Its design paths are placeholders; parsing is checked, vendor execution is not.

Keep native Vivado property names, for example `hardware.runs.impl_1."STEPS.PLACE_DESIGN.ARGS.DIRECTIVE"`. Avoid a new translated field for every vendor knob. A required invalid property fails during native preflight instead of being skipped. Protect duplicate/conflicting declarations between convenience fields and native bags.

File entries accept a path shorthand or structured metadata: `path`, `library`, `type`, `used_in`, and native `properties`. Deterministic glob expansion, exclusions, and declared external paths produce an explicit inventory. Reuse named sets across hardware, apps and later simulation. Hooks/design scripts are tracked dependencies, not hidden source discovery.

Platforms select generated metadata by default or explicit external XSA; domains reference platforms and own CPU/OS/BSP settings; apps reference domains and own source sets/build/link settings. Sharing a domain means sharing the BSP. The schema and runner must not duplicate domain configuration in every app.

Profiles have explicit jobs/threads/generic/run/quality overrides. Map keys merge and scalars replace; array merging is not guessed. Local machine configuration does not silently change design semantics. Names/settings/defaults have one source of truth, consumed by Make via Python discovery.

## Implementation structure

Host phases are parse → validate → resolve → plan → generate → execute → inspect → publish. Keep their Python modules independently testable. Tcl is generated per operation and retains only live Vivado actions/queries plus focused runtime helpers. Vitis uses its Python API in a vendor environment. Generated artifacts include exact commands, effective inputs, and script locations so failures can be reproduced outside Dutchman.

Feature parity does not mean reproducing implementation defects: unknown Vitis statuses fail, required setting failures stop execution, workspace reuse checks canonical identity, source references are qualified, and early software work does not require P&R. The [historical review](hog-review.md) retains source locators and the isolated numeric-status finding.
