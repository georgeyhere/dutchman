# Requirements

Planning draft, 2026-10-31. User requirements are distinguished from proposed implementation choices. The user requested planning and datashard tracking; implementation and migration have not begun. See [research](research.md) for evidence and [plan](plan.md) for task state.

## Purpose and scope

Provide single-command, headless builds for SoC projects, starting with the Zynq-7000 on Zybo Z7-20. Extract aimbot's build responsibilities into an independent repository that aimbot and other designs can pin as a submodule. Preserve practical stage-by-stage development and diagnose failures without opening the GUI.

The initial deliverable is a reliable standalone hardware-plus-firmware build on the installed 2025.2 tools. Board interaction and Linux are part of the roadmap, with explicit contracts and later acceptance gates. Supporting every AMD device family or every tool release is not an initial promise.

Hog is a feature/schema reference for an independent implementation. Python owns orchestration and generates focused vendor scripts; large imported Tcl control layers and a Hog backend are outside this direction. See [feature map](hog-feature-map.md).

## Functional requirements

| ID | Priority / milestone | Requirement and acceptance |
| --- | --- | --- |
| R01 | Required / M1 | A consumer includes a small Make fragment from a pinned Dutchman submodule. Two independent consumers build without editing Dutchman's core or assuming the submodule's directory name. |
| R02 | Required / M1 | Validated project configuration declares part, optional board part, sources, constraints, BD Tcl, IP/board repositories, run settings, and software domains/apps. Bad inputs fail before expensive work. |
| R03 | Required / M2 | `make project` recreates a project, block design, generated targets, and wrapper in batch mode from versioned inputs, with no display or GUI interaction. Missing files/IPs and Tcl scripts returning failure must stop the flow. |
| R04 | Required / M2 | Both exported BD Tcl and authored IP Integrator Tcl use the same input contract. Migration does not require rewriting aimbot's BD. A small authored-Tcl example proves that GUI-free authoring works. |
| R05 | Required / M3 | Public stages cover synthesis, optimization, placement, optional physical optimization, routing, bitstream, and XSA export. Jobs and supported tool options are configurable. |
| R06 | Required / M3 | Fresh, repeated, interrupted, resumed, and explicitly restarted builds have defined behavior. A second unchanged build skips completed valid stages. Later-stage builds reuse valid predecessors; stale/missing prerequisites cannot be silently reused. |
| R07 | Required / M3 | Success requires vendor completion status, expected artifacts, and configured quality gates. Merely returning from a wait API or finding an old file is insufficient. Failure returns nonzero through Make. |
| R08 | Required / M3 | `make xsa` exports a fixed hardware platform including the completed bitstream. A separate fresh metadata-only XSA supports BSP/application development before synthesis/P&R. Final hardware/software packaging verifies common hardware-definition lineage. An explicitly supplied external XSA is recorded and hashed. |
| R09 | Required / M4 | Headless Vitis creates/reopens the selected platform and standalone domain for `ps7_cortexa9_0`, applies BSP settings/libraries, builds it, and publishes a known `.xpfm`. No recursive search for an arbitrary platform file. |
| R10 | Required / M4 | `make app APP=<name>` builds a declared C/C++ application and publishes its ELF and build/link evidence. Sources, include paths, definitions, compiler/linker options, and linker script policy are versioned. Software-only changes do not rerun hardware. |
| R11 | Required / M4 | `make all` ensures hardware through final XSA and software through early metadata → platform/BSP → selected apps, preserving dependencies and verifying compatibility even with `make -j`. It does not deploy to a board. |
| R12 | Required / M1–M4 | `doctor`, `plan`, `status`, logs, reports, input fingerprints, versions, and artifact provenance make failures and reuse explainable. Read-only planning/status work without vendor tools. |
| R13 | Required / M1 | Generated outputs are confined to an owned build root. Consumer and Dutchman roots are resolved independently of caller cwd. Tool installation paths come from local configuration/environment. Multiple projects/profiles do not share mutable workspaces. |
| R14 | Required / M5 | Aimbot migrates through a thin compatibility layer with documented target changes. Preserve video sources, constraints, BD behavior, and existing user edits. Retire duplicate build logic only after equivalent builds pass. |
| R15 | Roadmap / M6 | Discover targets, select a unique JTAG board, initialize the Zynq PS/DDR, program PL, download/start an ELF, and capture UART through explicit commands. Prove operation with a bounded UART smoke test. |
| R16 | Roadmap / M7 | Generate a Zynq-7000 SD boot bundle using a matching FSBL, bitstream, application, explicit BIF, and Bootgen. Verify a power-cycle boot on the target. Flash programming and disk writing are separate scope decisions. |
| R18 | Required / M1–M4 | Borrow Hog's named configuration, native property bags, typed reusable filesets, hooks, domains/apps, profiles and provenance semantics; implement them independently with Python-owned generation. |
| R19 | Required / M1–M4 | `make generate TARGET=...` emits deterministic readable per-operation Tcl/Vitis scripts or requests with effective inputs and rerun commands, without invoking vendor tools. Live tool queries remain in focused runtime helpers. |
| R20 | Required / M1–M4 | Both generator Python and generated Tcl must pass the [readability review gate](generated-tcl.md): ordinary typed preparation/rendering modules, visible native commands, bounded template/helper indirection, no second manifest interpreter or duplicated planner. Review output fixtures before general generator implementation. |
| R17 | Roadmap / M8 | Export a traceable XSA/hardware manifest to a selected headless Linux flow; track device tree, bootloader, kernel, root filesystem, and image packaging inputs. Prove the selected release on Zybo before claiming Linux support. |

## Quality requirements

| ID | Requirement |
| --- | --- |
| Q01 | No GUI requirement for normal build, resume, firmware, packaging, or board commands. Optional GUI inspection is a debugging convenience. |
| Q02 | Default builds require no MCP service, Docker, remote scheduler, or network downloads after declared dependencies/toolchains are provisioned. |
| Q03 | Reproducible configuration and provenance: record source/submodule revisions, dirty input hashes, tool versions/builds, selected settings, and output hashes. Identical bitstream bytes across hosts/runs are not promised. |
| Q04 | One writer per project/profile build root; a concurrent writer fails clearly. Separate profiles may build independently subject to resources and licenses. Interrupted builds retain logs and never publish partial success. |
| Q05 | Stage invalidation is conservative and content-based, including additions/deletions in source lists, included Tcl, dependencies, and declared hook inputs. Explain the earliest invalid stage. |
| Q06 | Clear failure diagnostics include stage, command, vendor log, and recovery action. Quality policy includes timing/DRC checks with explicit waivers; a failing build cannot be silently accepted. |
| Q07 | Keep orchestration testable without proprietary tools. Use installed-tool integration tests to validate vendor behavior; fake runners alone do not establish tool support. |
| Q08 | Versioned configuration schema and adapter compatibility boundary. Initially qualify Linux + Vivado/Vitis 2025.2 + Zynq-7000; other versions fail clearly until qualified. |

## Deliberate boundaries

Initial scope excludes video algorithm changes, automatic IP upgrades, a block-design DSL, Vivado Non-Project Mode, distributed builds, simulation regression extraction, HLS/accelerator packaging, RTOS support, and Linux image construction. Existing aimbot simulation commands must survive migration, but do not become Dutchman features by accident.

JTAG deployment, SD packaging, and Linux support require their own implementation and hardware validation. No initial target writes flash, SD media, or a remote service. Dependencies remain explicitly pinned by the consumer; Dutchman does not hide board/IP downloads in a build.

## Release acceptance scenarios

1. **Clean checkout:** initialize submodules, provide local tool paths, run `make all`; obtain `.bit`, `.xsa`, `.xpfm`, `.elf`, reports, and provenance without a GUI.
2. **Reuse:** repeat unchanged command; no synthesis, implementation, or unnecessary platform rebuild.
3. **Resume:** stop at place, run route in another process, then bit/XSA; earlier valid stages remain intact.
4. **Failure:** kill a run or inject invalid Tcl/C; Make fails, logs remain, no current-success receipt is published, and retry starts at a valid boundary.
5. **Invalidation:** change app source, BSP setting, XDC/BD input, or place directive; rebuild only the required stage and descendants, conservatively recreating hardware when necessary.
6. **Isolation:** build another consumer/profile, exercise parallel Make, and relocate the consumer to a path containing spaces. No artifacts or commands target the wrong checkout.
7. **Migration:** compare aimbot's recreated topology, part, ports, constraints, address map, firmware configuration, and reports. Any difference is explained before the old path is retired.

8. **Independent software path:** build current metadata/BSP/ELF without P&R; change a register-map/BD input and prove stale metadata/BSP cannot be reused.
9. **Generation:** identical resolved inputs produce stable executable script contents; serialization tests cover Tcl/shell metacharacters and paths with spaces; generated scripts can be inspected and manually rerun.
