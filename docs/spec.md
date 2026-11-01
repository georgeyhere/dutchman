# Technical specification

Proposed v0.1 contract, 2026-10-31. This is a design to implement and qualify, not a statement of working software. [Requirements](requirements.md) define acceptance and [research](research.md) separates verified API availability from untested integration assumptions.

Revised direction: adopt Hog's features and configuration concepts in an independent Dutchman implementation. Python owns orchestration and Tcl generation; small vendor-side scripts handle live tool operations. See [the feature/schema map](hog-feature-map.md). The earlier suggestion to vendor Hog or use it as a backend is superseded.

The concrete [generated-Tcl/Python organization contract](generated-tcl.md) includes reference operation files, the proposed module/template layout, helper limits, observation protocol, and a readability review gate. It refines the general generation rules below; reference fixtures are not a working generator.

## Architecture and ownership

The flow is **parse → validate → resolve inputs → plan → generate → execute → inspect results → publish**. Implement these phases in ordinary host Python, organized by configuration, inputs, generation, vendor execution, and artifacts. GNU Make is the consumer-facing entry point. Initial qualification remains Linux, Vivado/Vitis 2025.2, and Zybo Z7-20. Host Python supports 3.10+ with pinned `tomli` below 3.11; vendor Python runs in Vitis's environment.

Python owns project/profile selection, configuration and path validation, source inventory, dependency decisions, script generation, locks/process ownership, input identity, and artifact publication. Generate small operation-specific Vivado Tcl scripts and Vitis Python requests/scripts. Vitis's Python API is used directly in its vendor process; do not route ordinary Python configuration through a Tcl layer.

Tcl retains the work that depends on live Vivado objects: project/run queries, IP and BD validation, property application, launch/wait, checkpoint checks, reports, and exports. A little runtime branching is necessary. Keep shared Tcl helpers small and focused on these concerns rather than building another large global-procedure control layer. The host chooses operations; Vivado owns native run/checkpoint scheduling. Small validity/provenance records supplement native state; no independent generalized cache/scheduler is required in v0.1.

Generated scripts are inspectable artifacts, with effective configuration, input/generator identity, and a reproducible vendor invocation. Emit one focused script per operation, not a giant conditional script for every target. Keep executable content deterministic and separate attempt timestamps. The proposed renderer uses Jinja2 with strict undefined-variable handling, small typed contexts prepared in Python, and one envelope plus one operation body. Pin that host dependency during implementation. Use a tested Tcl value/list serializer; do not build a universal FPGA DSL or a large generic AST framework. Template interpolation alone is not safe quoting. Test paths/lists containing spaces, braces, backslashes, brackets, dollar signs, newlines, and empty strings. Values are data, never arbitrary Tcl or shell commands.

`make generate TARGET=hw|sw` emits scripts/requests without starting vendor tools. A user can inspect and rerun a generated operation directly in its recorded environment. Generation success establishes rendering, not native property support or build correctness. Runtime status/results and installed-tool tests establish those separately.

The consumer owns design/firmware sources, authored/exported BD Tcl, constraints, dependencies, and configuration. Existing BD Tcl is sourced by the generated driver; no conversion into Python or a new block-design language is required. Versioned hooks have ordered phases, declared inputs/outputs, and explicit tool context. They may perform generation, but undeclared side effects restrict reuse. Source trees and the Dutchman submodule remain read-only during builds.

## Configuration contract

Schema 1 is TOML. [The example manifest](../examples/zybo-z7-20/dutchman.toml) is a schema specimen with placeholder inputs, not a runnable Zybo design. [The feature/schema map](hog-feature-map.md) defines the adaptation from Hog concepts. This is semantic reuse: Dutchman does not import `hog.conf` syntax, Hog runtime code, or fixed `Top/Projects/Hog` directories.

| Section | Meaning |
| --- | --- |
| `schema`, `name`, `description`, `default_apps` | Project identity and defaults; discovered once for the Make interface. |
| `toolchain` | Required Vivado/Vitis releases; local config supplies installation paths. |
| `filesets.<name>` | Reusable lists of literal paths/globs with exclusions and per-file metadata. |
| `hardware` | Part, optional board part, top, source/constraint-set references, BD scripts/includes. |
| `hardware.repositories` | Explicit board/IP repositories; no implicit Digilent installation. |
| `hardware.project_properties`, `parameters`, `runs.<name>` | Native Vivado property and parameter names, including quoted dotted run properties. |
| `hardware.generics` | Top-level generics/parameters, serialized with explicit types. |
| `hooks.<phase>` | Ordered script entries with language, inputs, outputs, and stage context. |
| `software.platforms.<name>` | Current generated hardware metadata by default, or explicit external XSA. |
| `software.domains.<name>` | Platform reference, CPU/OS, BSP OS settings and libraries. |
| `software.apps.<name>` | Domain and fileset references, source mode, native settings, linker policy. |
| `profiles`, `quality`, `provenance` | Resources/explicit overrides, quality/waiver policy, input and artifact identity. |

A fileset string is shorthand for `{path = "..."}`. A file descriptor can add `library`, `type`, `used_in`, and native `properties`. Deterministic glob/exclusion expansion records membership; empty required globs fail. Preserve file order where significant, particularly constraints. Reuse filesets across hardware, software, and later simulation sets. Declare included Tcl/data and generated-input dependencies; do not guess every file in a repository.

Native property bags avoid a parallel vocabulary for every Vivado `STEPS.*` setting. Host validation checks structure and protected/conflicting keys; installed-tool preflight checks property existence/type/value support. A required unsupported setting fails. Do not allow convenience fields to contradict native properties, such as `library` and `properties.LIBRARY`, or `hardware.part` and `project_properties.PART`.

Named maps make platform → domain → app relationships explicit. Multiple apps may share a domain/BSP. Platform default hardware is this project's metadata; `xsa` explicitly selects external hardware. Source/generated linker policies are mutually exclusive. Assembly/startup files, include/library paths, and custom BSP repositories are explicit inputs where used.

Validate unknown Dutchman keys, invalid/duplicate names, dangling references, missing required files, unsupported modes, and conflicting settings before expensive work. Native capability checks happen in preflight/execution, not by pretending offline generation can fully validate a Vivado installation.

Relative paths resolve against the manifest directory. `consumer_root` resolves relative to it; repository entries with `base = "consumer"` resolve against that root. No shell expression expansion. Generated names cannot escape the owned build root. Precedence is defaults → project → selected profile → explicit invocation overrides. Local config/environment supplies machine/tool/board settings, without silently replacing design inputs. Profiles have explicit jobs/threads/generic/run/quality overrides; maps merge by key, scalars replace, and array merge behavior is not implicit. Record the effective configuration.

## Stage graph and artifact contract

```mermaid
flowchart LR
  project --> synth --> opt --> place --> physopt --> route --> bit --> xsa
  project --> metadata[metadata XSA without bitstream]
  metadata --> platform
  externalXSA[explicit external XSA] -. software mode .-> platform
  platform --> appA[app A]
  platform --> appB[app B]
  appA -. later .-> boot
  bit -. later .-> boot
  platform -. matching FSBL, later .-> boot
```

`physopt` is a recorded skipped stage when disabled. Post-route physical optimization is outside the initial mapping; enabling it later needs an explicit stage/contract. The route dependency includes enabled pre-route physical optimization. `hw` reaches the final XSA with bitstream. `sw` uses freshly generated metadata without synthesis/P&R; `all` ensures both branches and checks compatible hardware lineage. External-XSA mode is limited to software targets. Qualify early export on the actual design; fail on missing metadata prerequisites rather than silently consuming an old XSA or hiding P&R inside `sw`.

| Stage | Vendor work / success evidence | Published output |
| --- | --- | --- |
| project | Set board/IP repositories, create `.xpr`, add HDL, source BD scripts, validate/save BD, generate required IP/BD products and wrappers, add XDC, set top/compile order, apply declared hooks. Validate topology/required objects and files. | Project inventory and BD/address-map/IP reports; workspace remains in `work/vivado/`. |
| metadata | Export fixed hardware description after project/BD preparation, without bitstream. Validate output and input identity. | `artifacts/hardware/metadata.xsa`. |
| synth | Configure and launch `synth_1`, wait, check native completion and netlist/checkpoint. Account for generated IP/OOC dependencies. | Synth checkpoint, utilization/timing reports. |
| opt | Continue `impl_1` through `opt_design`; verify completion at that boundary. | Optimized checkpoint/reports. |
| place | Continue through `place_design`. | Placed checkpoint, utilization/timing reports. |
| physopt | Continue through enabled `phys_opt_design`, otherwise record skipped. | Checkpoint/reports when enabled. |
| route | Continue through `route_design`; verify routing, timing, and DRC policy. | Routed checkpoint, timing/DRC/route reports and metrics. |
| bit | Continue through `write_bitstream`; verify new output and quality policy. | `artifacts/hardware/design.bit`, optional matching `.ltx`. |
| xsa | Open the matching implemented design and export fixed platform including the completed bitstream. Verify archive content and association. | `artifacts/hardware/design.xsa`, hardware handoff manifest and PS initialization collateral as available. |
| platform | Create/reopen hardware platform, validate processor/domain/settings, generate/build BSP and platform, verify export and required libraries/headers. | Complete export at its valid generated workspace path, with exact `.xpfm` location recorded. |
| app:<name> | Bind exact platform/domain, configure sources/build/linker inputs, build component; verify status and ELF architecture. | `artifacts/software/<name>/<name>.elf`, map/size/build reports where supported. |

Published products have hashes and producing-input identity. The early `metadata.xsa`, final `design.xsa`, and app ELF record their hardware-definition lineage; equal filenames or equal XSA byte hashes are not the compatibility test. A register-map/interrupt/clock/BD change refreshes metadata and affected BSP/apps. Final XSA includes the matching published bitstream. The complete platform export initially remains in its valid generated workspace; status prints the exact `.xpfm` path. Relocatable platform packaging is a later feature, not an initial-build prerequisite.

## Re-entry, validity, and invalidation

Each stage records state (`pending`, `running`, `succeeded`, `failed`, `interrupted`, `stale`, or `skipped`) and an immutable attempt log. A stage can be reused only when its input fingerprint matches, all required predecessors are valid, its outputs exist and match recorded hashes, and authoritative vendor state agrees. `skipped` is valid only for an explicitly disabled stage. Progress percentages and file timestamps do not establish completion.

Fingerprints contain normalized effective configuration relevant to that stage, input contents and resolved file-list membership, declared hook inputs, upstream artifact/receipt hashes, tool release/build identity, and relevant adapter/core source hashes. Record Git revisions and dirty state for provenance; do not invalidate hardware simply because unrelated firmware or documentation changed. Hash relevant dependency files including dirty/untracked files that are actual inputs, not just submodule SHAs. Until dependency enumeration is precise, hash declared directories conservatively. Missing declared dependencies fail closed.

| Changed input | Earliest affected stage |
| --- | --- |
| Part, board files, IP definitions, BD Tcl/includes, hardware file list, XDC, top, project hooks | project and affected metadata/hardware/software branches |
| HDL content with unchanged project structure | native synthesis refresh; conservatively refresh metadata if hardware-description effects are unknown |
| Synthesis settings | synth |
| Optimization settings | opt |
| Placement directive/settings | place |
| Physical optimization policy/settings | physopt |
| Routing settings | route |
| Bitstream settings | bit |
| XSA export settings | xsa |
| Metadata/external XSA content, domain CPU/OS/BSP settings, driver/library repositories | platform and dependent apps |
| App source/header/flags/linker script | that app |
| Tool or relevant adapter implementation | affected vendor branch at its earliest stage |

A policy change re-evaluates the applicable quality evidence and invalidates downstream success; it need not rerun placement just to evaluate a saved report. Jobs/log verbosity are recorded operational settings and do not invalidate completed artifacts unless qualification finds they affect a particular stage's semantics. Tool paths alone are not a version identity. Moving an existing workspace is not assumed safe: a changed resolved workspace/source root invalidates generated workspaces while source manifests remain portable.

Normal invocation ensures prerequisites and reuses valid native state. `RESTART=<stage>` explicitly invalidates that boundary and descendants while preserving valid predecessors; reject impossible target/boundary combinations. For app restart select `APP=<name>`. `TO=<stage>` on `hw` stops at a qualified hardware boundary. The initial draft's strict `FROM` and `RERUN_FROM` interfaces are removed. Native run/checkpoint state is authoritative; host records add input identity/freshness, not a competing vendor scheduler.

Vivado Project Mode is the initial backend. Use `launch_runs ... -to_step ...` with a qualified continuation/reset strategy. Do not invent a `launch_runs -from_step` option: the 2025.2 command provides `-to_step` and `-next_step`, with restrictions on combining them. Installed help confirms `reset_runs -from_step <step>` exists for implementation runs; its checkpoint preservation and continuation behavior still require installed-tool run tests before place/route restart support is considered complete. See [AMD's launch_runs reference](https://docs.amd.com/r/2025.2-English/ug835-vivado-tcl-commands/launch_runs). If a requested boundary cannot preserve predecessors, fail and identify the supported coarser boundary.

After interruption, reconcile Dutchman state with the actual native run before launching another process. A dead coordinator does not prove its child tool is dead. An active orphan run blocks another writer until it is adopted or explicitly stopped; never launch a second writer into the same project. No unverified native completion is promoted to success. If the tool finished but the receipt was lost, revalidate it against the original input fingerprint; otherwise rebuild the affected stage. Partial project creation can be recreated within its owned workspace, retaining prior attempt logs.

Use a local advisory lock and an ownership marker containing canonical consumer/project/profile identity; retain the lock for the whole mutating graph invocation. Child process lifetime/ownership must prevent the lock being released while native writers remain active. Cancellation terminates only this invocation's owned process group, awaits exit, and records interruption; no global process-name kills. M1/M3 must test this behavior. Initial locking assumes a local filesystem; shared-filesystem/distributed coordination is deferred.

Success publication uses temporary outputs, validation, then atomic file replacement and an atomic success receipt written last. For future distributable multi-file exports, publish a versioned directory and switch its manifest only after complete validation. Never leave an older artifact advertised as current after invalidation. Retain it only as an explicitly historical output. `clean` requires a matching ownership marker, refuses consumer/repository roots and escaping symlinks, and never follows paths outside the selected output tree.

## Vendor adapter details

Vivado runs a generated operation-specific batch Tcl script. Values are encoded as Tcl lists/data or passed through a structured request with a qualified decoder. Never interpolate raw shell command text from project values. A top-level Tcl `catch` prints structured stage/error context and exits nonzero. Exported BD scripts may signal failure with a nonzero return value rather than a Tcl exception: check their result and expected design objects. Discover `.bd` objects and wrapper output paths through Vivado, avoiding assumptions about remote versus managed BD directories.

Use the canonical `wait_on_runs` command rather than relying on abbreviated Tcl resolution. Check `STATUS` and relevant native run properties, checkpoint availability, expected step completion, and output hashes after waits. Avoid `-quiet` where it masks command errors. Normalize version-specific statuses in the adapter and test failures explicitly. `PROGRESS=100%` alone is insufficient. Query/report quality evidence after route: setup and hold results, unconstrained paths/check-timing coverage, routing success, and DRC errors. Initial release policy fails timing/DRC errors and unwaived critical warnings; aimbot's historical PS DDR warnings need a deliberate migration disposition. Do not suppress them globally.

The Vitis adapter implements this sequence:

1. Create a client and select the owned workspace; use a matching existing component only after fingerprint validation.
2. Create the platform from the generated or explicitly external XSA. Validate requested processor and OS against available hardware/SDT metadata.
3. Create/select named domains, apply BSP OS/library/driver configuration, regenerate as required, and build the platform. Treat a hardware change as platform invalidation; v0.1 may recreate the generated software workspace conservatively.
4. Resolve the exact platform export from known component identity/API, then create/select each application in the named domain. A fresh platform build precedes app creation in the initial implementation.
5. Use explicit `source_mode = "reference"` or `"copy"`. Prefer supported native references after qualification; copying requires synchronization including deletions. Never silently fall back between modes. Test nested sources, duplicate basenames, includes, and rebuild tracking. Set supported native app settings/linker policy and build through the component API; do not hand-edit generated sources/CMake metadata.
6. Normalize release-specific typed status codes as well as exceptions; unknown/empty/in-progress status is not success. The inspected 2025.2 API returns numeric build statuses. Failed required settings stop the build. Check fresh artifacts, then publish complete outputs. Always release the client/server with the release-qualified lifecycle API in `finally`.

These APIs exist in the installed 2025.2 client and Zynq example; successful execution on the aimbot XSA is still an M4 qualification task. [AMD's scripting tutorial](https://github.com/Xilinx/Vitis-Tutorials/blob/2025.2/Embedded_Software/Feature_Tutorials/04-vitis_scripting_flows/README.md) provides a reference, not a substitute for testing this target. No legacy XSCT or internal `empyro` build executable is the default software backend. Existing generated CMake files remain vendor-owned; customizations are expressed through declared supported settings/hooks.

## Artifact layout and diagnostics

```text
build/dutchman/<project>/<profile>/
  owner.json
  .lock
  config/effective.json
  state/<stage>.json
  logs/<stage>/<attempt>/
  generated/<configuration-id>/
  attempts/<stage>/<attempt>/results/
  work/vivado/
  work/vitis/
  reports/
  artifacts/manifest.json
  artifacts/hardware/
  artifacts/software/
```

Receipts include schema version, stage/attempt, start/end UTC, input fingerprint, predecessor receipts, native run identity/status, relevant tool identity, output hashes, quality results/waivers, exit result, and log paths. Failure records never substitute for success receipts. Status and plan expose both human text and a versioned JSON form. Stable exit categories distinguish invalid configuration, unavailable tools, invalid restart boundaries, build failure, quality failure, and lock contention; exact numeric assignments are fixed during M1.

Keep full logs and journals within the owned root and print short progress plus log locations. Redact credentials and avoid dumping the entire environment. `doctor` can probe tool versions and capabilities; `plan` and `status` use saved identity and file checks and report unknown/live-unchecked state without needing a running tool.

## Extension contracts

Hardware profiles later supply hw_server address, cable identity, device identity, UART endpoint/baud, PS initialization procedure, and reset policy. Validate that deployed bit/XSA/ELF belong to a compatible artifact set; select targets by stable identity rather than numeric enumeration. Volatile JTAG commands are explicit side effects with independent board locks. Programming PL alone does not initialize PS DDR; a qualified Zynq initialization sequence is required before downloading an application to DDR.

Boot packaging later uses a matching Zynq-7000 FSBL and an explicit BIF to produce `BOOT.BIN`. Linux support uses the same hardware handoff and a separately versioned backend configuration; choose among qualified PetaLinux/Yocto/EDF or other supported approaches through an M8 spike. Do not assume Zynq UltraScale+ boot artifacts or current EDF device support apply to this Zynq-7000 board.

MCP may help an engineer inspect sessions and documentation, but it is outside the deterministic build dependency chain. Named simulation sets, optional RTL/C version injection, CI change selection/artifact templates, hierarchy reports, and validated IP reuse are later features in the feature map. Alternate device families require separate qualification.
