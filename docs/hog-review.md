# Hog comparison and usage-model review

Historical recommendation: the user subsequently chose feature/schema adaptation with an independent Python-led generation implementation. Suggestions below to vendor Hog or use it as a backend are superseded by [the feature map](hog-feature-map.md). The inspected code findings remain applicable as reference evidence.

Review date: 2026-10-31. Hog inspected at clean local revision `db7af4f48fb6e143d864b73d0638d8a54faaad4b` (origin `https://gitlab.com/hog-cern/Hog`). This is a source review plus an isolated Python function probe, not a completed Hog/Vivado/Vitis build. Recommendations here are proposals and do not constitute an adoption decision or silently replace the original specification.

## Assessment

Hog overlaps substantially with Dutchman's proposed build engine, including the Vitis Unified portion. It should be evaluated as a potential foundation before implementing another framework. The distinctive Dutchman value could be a simpler SoC workflow, explicit artifact compatibility, safer incremental builds, and board interaction. Headless Tcl, declarative project recreation, a reusable submodule, and even XSA-to-application automation are already covered by Hog.

The user's basic model—one-shot Make commands, reusable build-flow submodule, versioned inputs, optional GUI, and resumable vendor runs—is sensible. The initial Dutchman draft adds more orchestration machinery than is justified by the evidence so far. Its first milestone should be a working standalone firmware build and an adoption experiment, rather than a comprehensive independent state/cache engine.

## Overlap and useful source locations

Paths below are relative to `/home/george/repos/Hog`; locators refer to the inspected commit.

| Capability | Hog evidence | Dutchman implication |
| --- | --- | --- |
| Generic submodule and project definitions | `Tcl/create_project.tcl:1279` (`CreateProject`), `Templates/hog_vivado.conf`; documented `Top/<project>/hog.conf` and `list/` conventions | The extraction pattern is established. Hog adoption would require accepting its `Hog/Top/Projects` conventions or maintaining adapters/patches. |
| Declarative Vivado settings | `Templates/hog_vivado.conf: [main], [synth_1], [impl_1]`; `Tcl/create_project.tcl:570` (`ConfigureProperties`) | Borrow native property namespaces. Avoid inventing separate wrapper keys for every Vivado setting. |
| Source lists and per-file properties | `Tcl/hog.tcl:7408` (`ReadListFile`), `Templates/list.src`; [list-file documentation](https://hog.readthedocs.io/en/2026.2/02-User-Manual/01-Hog-local/02-List-files.html) | Explicit sources, HDL libraries, file types, constraint scope/order, and use-in-synthesis/simulation are useful. Dutchman's initial string-only source lists are too limited for more complex designs. |
| Scripted design generation and hooks | `Tcl/create_project.tcl:1455–1520`; list-file `source` property; `ConfigureSynthesis`/`ConfigureImplementation` | An existing exported BD Tcl can be sourced during project creation; no new BD language is needed. Validate aimbot's generated paths/version guards in an adoption spike. |
| Batch synthesis/implementation and partial workflow | `Tcl/commands.tcl:64–121`; `Tcl/launch.tcl:115,754`; `Tcl/hog.tcl:5536,6106` | Hog has create/synth/implementation/workflow, impl-only and bitstream-only modes, and `-no_reset`. Default reset behavior differs from Dutchman's desired automatic reuse. Fine place/route boundaries remain a gap to qualify. |
| Software hardware handoff before P&R | `Tcl/create_project.tcl:1087–1145,1602` | Generate a pre-synthesis fixed XSA for platform/BSP/application work. This is the most important dependency-graph improvement over the initial Dutchman spec. |
| Vitis Unified platform/application automation | `Other/Python/VitisUnified/PlatformCommands.py:183`, `AppCommands.py:147,314,511`; `Tcl/hog.tcl:6225` | Directly relevant recipes for `vitis -s`, platform build, exact `.xpfm` identity, app configuration/import/build, and artifacts. This is much closer to Dutchman's blocker than generic FPGA scripting alone. |
| Native source references | `AppCommands.py:386–410` probes `is_skip_copy_sources` support | Qualify supported live-source references on 2025.2 before committing to source copying. Avoid a mandatory custom symlink-replacement mechanism. Source deletion, nesting, duplicate basenames, and build dependency tracking still need tests. |
| Vitis server/workspace lifecycle | `SharedCommands.py:180–264` | Workspace identity and ownership matter. A stable reconnect strategy can avoid abandoned workspace locks, but a hashed port is not proof of workspace identity. |
| Provenance and release artifacts | `Tcl/integrated/pre-synthesis.tcl:138–255`, `Tcl/hog.tcl:3618,7937`, `Tcl/integrated/post-bitstream.tcl` | Borrow project/dependency revision tracking, dirty-build identification, artifact manifests, optional generated RTL/C version information, and report collection. Keep dirty development builds usable; release policy can be stricter. |
| Boot packaging | `Tcl/hog.tcl:6774,6858` (`GetArchFromPart`, `GenerateBootArtifacts`) | Reuse BIF/Bootgen flow knowledge. Code distinguishes `xc7z*` as `zynq`; do not reuse the supplied A53/ZynqMP template verbatim for Zybo. Matching FSBL and real SD boot remain qualification work. |
| IP-generation edge cases | `Tcl/hog.tcl:6966` (`GenerateStandaloneXciTargets`) | Generate standalone XCI targets while letting a parent BD/composite generate nested IP. This prevents a common nested-subdesign failure. |
| XSA export context | `Tcl/integrated/post-bitstream.tcl:29` (`WriteHwPlatformWorkaround`) | Hog documents/export-works-around hook context by opening the implemented run in another Vivado process. Prefer an explicit post-implementation export stage in Dutchman; qualify behavior before copying the extra-process workaround. |

Hog's documented [Vivado/Vitis configuration](https://hog.readthedocs.io/en/2026.2/02-User-Manual/01-Hog-local/01-conf.html) confirms both Classic and Unified flows. Its [usage documentation](https://hog.readthedocs.io/en/2026.2/01-Getting-Started/04a-Hog-Do.html) describes stage-level commands and `-no_reset`. Documentation gives intended behavior; local source establishes what this checkout implements. Neither proves Zybo/2025.2 works end to end.

## What should not be copied unchanged

**Failure-status handling.** `AppCommands.py:511–571` converts the build return value to a string, rejects strings containing `FAILURE`, and accepts `None` or any unrecognized result as success. An isolated execution of that unchanged function with fake vendor objects returned `True` for `0`, `1`, `2`, and `None`; it rejected the literal string `FAILURE`. Evidence: [hog-status-probe.json](evidence/hog-status-probe.json). No vendor server or project was started by this probe.

The installed 2025.2 `vitis/_build.py:159–180` returns the final protobuf `buildStream.type`; `cli/proto/build_pb2.py` defines `SUCCESS=0`, `FAILURE=1`, `IN_PROGRESS=2`. Thus numeric failure can be incorrectly accepted by this helper. The probe establishes helper behavior; it does not show that a particular real compiler failure always reaches this branch rather than raising an exception. A subsequent missing-ELF check also cannot establish that an existing ELF is fresh.

`ConfigureApp` also catches exceptions from requested app settings and logs warnings before reporting configuration success (`AppCommands.py:264–300`). For declared required flags/linker settings, Dutchman should fail rather than quietly produce a differently configured ELF.

**Destructive recreation as the software lifecycle.** `ConfigureVitisComponents` deletes an existing Unified workspace (`create_project.tcl:1089–1096`); `CreatePlatform` removes an existing platform directory (`PlatformCommands.py:313–321`). These are reconstruction paths, not proof that every software invocation deletes the workspace. Still, wrapping CREATE to mean everyday incremental software build would be a poor fit. Test which existing commands preserve valid state.

**Unverified workspace reuse or upgrade.** `SharedCommands.py` maps workspace paths into a finite port range and considers an already-set workspace sufficient to reuse the client. Require a matching canonical workspace identity and a lock; handle port collisions explicitly. Avoid silently upgrading generated workspaces across tool releases when the project pins 2025.2.

**A second full state machine on top of Hog.** Running Hog's reconstruction/hooks/reset logic under an independently maintained per-step cache graph risks two authorities disagreeing about validity. Either adopt Hog's model and add narrow checks/extensions, or use a small direct vendor adapter. A thin Make frontend does not need a second scheduler. Small provenance/validity receipts remain useful.

**The entire multi-vendor/CI methodology.** Hog supports many tools and Git/CI conventions that this side project may not need. Its procedures depend on `globalSettings` and conventional paths throughout the source. Importing a few Tcl procs does not create a clean standalone library. Direct adoption is more coherent than secretly copying its whole core; selective reuse should isolate narrow routines. The checkout declares Apache-2.0 in `LICENSE`; preserve its license and attribution when code is copied. This review copies no Hog implementation into Dutchman's runtime.

## Candid usage-model recommendations

Keep Make as the preferred consumer interface and the build-flow submodule pinned. Do not require two public interfaces for ordinary use; an internal CLI may exist for testing and invocation. Keep the project/app defaults discoverable from one project definition, avoiding duplicate declarations in Make and TOML.

Reduce the everyday surface to the following intent (illustrative, not implemented):

```sh
make project                 # recreate/reuse project and BD for inspection
make hw                      # build bitstream and final hardware handoff
make sw APP=demo             # platform/BSP + ELF, using fresh hardware metadata
make all                     # compatible hardware and software artifacts
make status
make clean
```

Keep `doctor`/`plan` and advanced synth/place/route targets available where useful. The objection is not to stage control; it is to requiring developers to navigate internal pipeline stages during normal work. With one project/app, omit redundant selectors. With several, support `PROJECT=...` and `APP=...` consistently.

Re-running a build should naturally resume/reuse valid work. The draft's strict `FROM` option is surprising: users commonly read “from route” as “start/restart route,” while the draft means “refuse to rebuild predecessors” and may also skip route if already valid. Defer this flag from the initial UI. Expose explicit restart intent, for example `make hw RESTART=place`, and document exactly what is invalidated. Resume support still requires real checkpoint/run-state tests.

The biggest graph correction is a fresh **metadata-only XSA** after project/BD preparation, allowing the BSP/ELF path to proceed without synthesis/P&R. Final hardware export can separately include the built bitstream. Use different names and fingerprints for these products, and verify their hardware-description lineage when assembling a deployable bundle. An arbitrary old checked-in XSA remains inappropriate as the default. Software edits should rebuild software; a hardware register-map/interrupt/clock change must refresh its metadata and affected BSP/apps. Qualify this early export for the actual design, including whether its CPU/OS configuration is determined sufficiently at that boundary.

Do not insist that a complete Vitis platform export must relocate before the first useful build is possible. A generated workspace may be local and disposable. Build an explicit package/export feature only when the consuming workflow needs distribution. Keep the basic generated ELF, bitstream/XSA, logs, and manifest stable.

Likewise, do not rebuild a Vivado project merely for every HDL content edit if the native project can correctly mark affected runs stale. Start with coarse safe invalidation, use native run state, and add precise caching only when demonstrated build time warrants it. Preserve full clean recreation as the recovery/release path.

## Recommendation and adoption experiment

Before writing the custom coordinator, evaluate Hog as a backend using a disposable consumer with the existing pinned aimbot BD and Digilent dependencies, a Zybo/2025.2 configuration, and a minimal Cortex-A9 UART app. Do not alter aimbot's working tree for this experiment. Check five things: clean project recreation; pre-synthesis XSA/BSP/ELF; software-only edit/rebuild; real compile/configuration failure propagation (including the identified status issue); and cross-session hardware continuation without unwanted resets.

Then choose explicitly among adopting Hog with a small Make/SoC layer, contributing a focused extension, or building a smaller AMD-only direct flow with selected recipes. A unique independent framework is justified only if Hog's conventions or incremental behavior impose more maintenance than the direct adapters. The default recommendation is to try adoption first; source inspection alone does not settle that decision.
