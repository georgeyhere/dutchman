# Implementation plan and task tracker

Planning baseline: 2026-10-31. This file owns task state; datashard retains requirements, evidence, decisions, and links to this plan. All implementation milestones are **not started**. Choices described as proposed need review through implementation evidence; they are not user-approved compatibility guarantees.

## P0 — Planning baseline

- [x] Inspect aimbot's current hardware/firmware flow and preserve its existing edits.
- [x] Inspect local 2025.2 tool/API availability and the supplied reference tools.
- [x] Create an independent local Dutchman repository and datashard binding.
- [x] Draft requirements, usage model, technical spec, research notes, and this plan.
- [ ] Review the proposed interface, initial support boundary, and later milestones with the user.

## Adopted design direction

Use Hog as a feature/schema reference, with an independent implementation. Python owns orchestration and generates focused Tcl/Vitis scripts; narrow runtime helpers handle live tool objects. The user explicitly rejected direct code/backend import. [Feature map](hog-feature-map.md) and [spec](spec.md) are the revised baseline; schema details remain proposals to validate.

## M0 — Qualify the two vendor paths

Do this before implementing a large orchestration layer. The firmware spike is a priority because it was the original blocker. These two spikes can be scheduled independently; they do not require parallel agents.

- [ ] D001: Capture exact installed Vivado/Vitis builds, host prerequisites, supported ARM compiler, and required licenses. Confirm no-display startup. Record results in a support matrix.
- [ ] D002: Recreate a minimal Zybo PS + UART hardware design using authored Tcl in a disposable output directory. Validate BD, wrappers, generated products, PS clocks/DDR/UART configuration, and fixed XSA export.
- [ ] D003: Using the existing aimbot XSA as an explicitly external spike input, create a fresh 2025.2 standalone Cortex-A9 platform/domain, configure UART stdout, build BSP and a hello-world ELF, reopen, and rebuild without GUI. This XSA is not accepted as Dutchman's default handoff.
- [ ] D004: Verify actual Vitis success/failure return values, generated `.xpfm`/ELF paths, source import/update/delete behavior, linker settings, and client/server cleanup. Intentionally break C input to verify nonzero failure propagation.
- [ ] D005: Demonstrate native synth → place → route → bit progression across separate Vivado sessions. Test step reset from place/route, checkpoint preservation, disabled physopt, failed runs, and interruption. Distinguish API existence from supported resume semantics.
- [x] D006: Record the user decision to adapt Hog's features/schema in an independent Python-led generation flow. Add feature map and illustrative TOML specimen; supersede the backend adoption recommendation.
- [ ] D007: Validate the proposed platform/domain/app/fileset schema against aimbot needs and the installed vendor APIs; prove early metadata XSA → BSP/ELF without P&R in the independent adapter spike.

**Gate:** a reproducible no-GUI firmware recipe on the installed tools, a documented Vivado stage/reset matrix, and a qualified early metadata/software path with the feature/schema mapping validated against aimbot. If either vendor path fails, narrow the support contract and document the issue before building around unproven assumptions. Do not rewrite the video design to make the spike pass.

## M1 — Consumer interface and coordinator

Depends on the relevant M0 findings. Covers R01–R02, R12–R13, Q02–Q05, Q07–Q08.

- [ ] D010: Implement the Hog-inspired named fileset/native-property/platform-domain-app schema, effective configuration, manifest-relative/consumer-relative paths, profile/app selection, tool settings discovery, and host/vendor Python separation. Supply a lean pinned bootstrap path.
- [ ] D011: Implement the thin Make fragment and CLI with help, doctor, plan/status text and JSON, target aliases, and explicit exit categories. Verify multiple requested targets and `make -j` cannot race a shared root.
- [ ] D012: Implement a small dependency planner, input inventory/identity, ownership and artifact freshness records, atomic publication and safe clean. Native vendor runs remain authoritative; defer a general cache/scheduler.
- [ ] D013: Implement local locking and owned subprocess lifecycle, cancellation, orphan detection/adoption policy, and failure preservation. Keep mutation out of plan/status.
- [ ] D014: Add meaningful vendor-free tests for config failures, file additions/deletions, dirty dependency input, graph invalidation, explicit `TO`/`RESTART`, artifact corruption, concurrency, cancellation, and path/symlink safety.

- [ ] D015: Implement deterministic per-operation Tcl/Vitis script/request generation, safe value/list encoding, generated artifact retention and rerun commands. Test rendering without tools and qualify scripts against installed tools. `generate` must not start vendor processes.
- [x] D016: Draft the [concrete generated-Tcl/Python contract](generated-tcl.md) with six reference operation files, two narrow helper candidates, typed context/template examples, result protocol and readability rules. Syntax/helper/escaping and native-property probes are documented; vendor run semantics remain unqualified.
- [ ] D017: Review the reference output and Python organization with the user, then implement one typed-context → strict-template → readable-script → native-observation vertical slice before expanding the general generator. Verify quoting and error paths with real Tcl; avoid growing a generic DSL or universal stage dispatcher.

**Gate:** two fixture consumers work from different directories, including spaces; dry planning does not require vendor tools; failure and parallel invocation cannot publish false success or delete source files.

## M2 — Project and block design recreation

Depends on M1 and D002. Covers R03–R04 and the project portion of R14.

- [ ] D020: Implement generated focused Vivado scripts plus a small request/result protocol and live-query helpers, controlled batch environment, Tcl exception/nonzero-return handling, and generated workspace ownership.
- [ ] D021: Configure declared part, board/IP repositories, HDL/file sets, XDC ordering, top, compile order, and hooks. Fail on missing files, unavailable IPs, or wrong board/part.
- [ ] D022: Support both exported and authored BD Tcl, remote/managed BD discovery, validation, output generation, and wrapper path discovery. Publish an inventory/address-map report.
- [ ] D023: Recreate aimbot's existing BD unchanged in an isolated directory using its pinned Digilent dependencies. Compare cells, ports, clocks/resets, address map, constraints, and top against a captured baseline.

**Gate:** `make project` works headlessly for a minimal independent consumer and the aimbot design. Repeated calls reuse valid state; BD errors fail clearly. No design upgrade occurs implicitly.

## M3 — Hardware stages, restart, and handoff

Depends on M2 and D005. Covers R05–R08 and hardware portions of Q01/Q03–Q06.

- [ ] D030: Implement synth, opt, place, optional physopt, route, and bit using the qualified native run mapping. Expose jobs and declared run settings.
- [ ] D031: Implement cross-session continuation, automatic native-state resume, `TO`, and qualified explicit `RESTART` stage reset. Reconcile receipts with native state and artifacts after interruption or lost publication.
- [ ] D032: Collect checkpoints, utilization, timing, routing, and DRC evidence; enforce quality policy and explicit waivers. Resolve aimbot's recorded PS DDR warnings before migration acceptance.
- [ ] D033: Implement separately identified early metadata-only and final bitstream-inclusive XSA exports, atomic publication, XSA/bit association, artifact hashes/provenance, and a stable software handoff.
- [ ] D034: Execute clean/repeated/interrupted/failed/stale/restarted integration scenarios. Change place settings, XDC, BD/IP inputs, and corrupt outputs to test real invalidation behavior.

**Gate:** `make hw` produces a validated `.bit` and `.xsa`; stop/resume across every advertised stage works in separate processes; no false success or unnecessary synthesis in valid later-stage resumes. A reproducible build here means controlled inputs and traceable outputs, not byte-identical bitstreams.

## M4 — Platform, BSP, and application build

Depends on M1, M3, and D003–D004. Covers R09–R11 and the software portions of R12/Q01/Q03–Q07.

- [ ] D040: Implement `vitis -s` adapter and typed request/results, explicit generated/external XSA modes, domain validation, BSP settings/libraries/custom driver input, and platform create/reopen/rebuild behavior.
- [ ] D041: Resolve and verify the complete platform export at its valid generated workspace path; avoid arbitrary `.xpfm` discovery. Defer relocatable export packaging. Conservatively recreate workspace after incompatible XSA/platform changes.
- [ ] D042: Implement application source/header/assembly inventory and explicit reference/copy modes, qualifying native reference support and copy synchronization. Add build flags, include/library paths, linker policies, component build, ELF validation, and optional map/size outputs.
- [ ] D043: Implement project → metadata → platform → selected apps plus the hardware implementation branch and per-app fingerprints. Verify an app edit does not rerun hardware; a BSP edit rebuilds platform/apps; a changed XSA cannot reuse an old BSP.
- [ ] D044: Verify clean build, unchanged repeat, app add/delete/rename, failed compile/link, stale checked-in XSA avoidance, workspace reopen, and vendor process cleanup.

**Gate:** `make all` produces traceable bit/XSA/platform/ELF for the minimal consumer and aimbot firmware without GUI or absolute-path rewriting. Hardware compatibility and application compilation do not yet establish correct HDMI output on the board.

## M5 — Integrate aimbot and publish a usable v0.1

Depends on M4. Covers R14 and complete v0.1 acceptance.

- [ ] D050: Agree repository remote/location and license before publication. Create an initial commit and remote only when explicitly requested; the current planning session creates neither.
- [ ] D051: Add a pinned Dutchman submodule to aimbot, version a project manifest, and preserve existing Make edits. Provide compatibility aliases for `project`, `full`, `vitis_init`, `vitis_build`, `vitis` and document the old `STOP_AFTER` mapping, output directory changes, and any behavior changes.
- [ ] D052: Keep aimbot simulation targets and video-specific design/software in aimbot. Retire hardcoded generic scripts, generated-workspace sanitization, and the checked-in XSA as default firmware input after both paths are compared successfully.
- [ ] D053: Verify a clean recursive checkout, pinned dependencies, tool preflight, reproducible input inventory, no GUI, independent second consumer, and all release acceptance scenarios. Publish a support matrix and troubleshooting guide.

**Gate:** a new user can follow the documented setup and one-command build; aimbot's build no longer depends on local absolute paths or duplicate generic logic. Publication and commits remain separate user-authorized actions.

## M6 — Board discovery, JTAG, and UART

Depends on M5 and physical board access. Covers R15.

- [ ] D060: Qualify installed hw_server/debugger interfaces and define stable cable/device/UART selection, remote endpoint handling, board locks, and target discovery.
- [ ] D061: Implement explicit PL programming and a Zynq-specific PS reset/clock/DDR initialization procedure associated with the built XSA. Determine the appropriate supported debugger Tcl/Python interface for this release; keep it separate from the Vitis build adapter.
- [ ] D062: Download/start the matching ELF, capture UART before reset/run, and implement configurable marker/timeout smoke checks. Record deployed artifact identities and transcripts.
- [ ] D063: Test ambiguous board selection, disconnected cable/UART, hardware/firmware mismatch, timeout, repeated run, and reset behavior. Prove hello-world first, then aimbot's video app.

**Gate:** one explicit command runs known firmware on a uniquely selected Zybo and returns pass/fail from a bounded UART check. Video functional acceptance is separately defined in aimbot.

## M7 — SD boot packaging

Depends on M4/M6 evidence. Covers R16.

- [ ] D070: Qualify Zynq-7000 FSBL generation from the same hardware handoff and the release's Bootgen/BIF flow. Determine whether automatic platform boot components are suitable or need an explicit FSBL component.
- [ ] D071: Implement deterministic boot input selection and BIF generation; package FSBL + bitstream + application, with provenance. Generate files only; no implicit media writes.
- [ ] D072: Validate cold/power-cycle SD boot and UART result on Zybo; document boot-mode jumper and media requirements.

**Gate:** a matching SD bundle boots without an attached debugger. Flash programming and media writing stay separately scoped.

## M8 — Linux backend selection and first boot

Depends on a stable XSA handoff and board/UART access. Covers R17.

- [ ] D080: Compare release-qualified Zynq-7000 support in available PetaLinux/Yocto/EDF workflows, including host dependencies, headless setup, Zybo board/device-tree support, licensing, and maintenance burden. Do not choose merely because EDF is installed.
- [ ] D081: Record a backend decision and exact release/source pins. Define bootloader, kernel, DT, rootfs, SD packaging, and cache/download contracts separately from Vitis standalone.
- [ ] D082: Implement the selected headless hardware import and image build. Establish a UART boot/login test on the minimal Zybo design before integrating video drivers/userspace.

**Gate:** reproducible image inputs and successful serial Linux boot on the actual board. Video capture/display drivers, DMA memory policy, and application porting belong in subsequent aimbot work.

## Post-core feature backlog from Hog

- [ ] D090: Named simulation sets reusing filesets, xsim/pass markers first and cocotb adapters later; coordinate migration of aimbot simulations explicitly.
- [ ] D091: Optional generated RTL/C version constants and stable build/report artifacts without modifying consumer sources.
- [ ] D092: CI-neutral machine results, changed-project planning/templates, hierarchy reports and qualified IP cache/reuse.

## Open decisions and risks

| Item | Proposed default / resolution task |
| --- | --- |
| Initial tool releases | 2025.2 only; qualify installed builds in D001. Do not upgrade for the newer MCP. |
| Native place/route reset fidelity | Require D005/D031 evidence; document coarser fallback explicitly if needed. |
| Vitis source/linker/export behavior | Supported component APIs, copied source synchronization initially; qualify D004/D041/D042. |
| Timing/DRC/DDR warnings | Strict explicit policy; investigate or justify narrow waivers in D032, preserving evidence. |
| Board availability and UART mapping | Unknown; required for M6 onward, not for the v0.1 build acceptance gate. |
| Generic board scope | Zybo first, consumer-declared board/IP data; a second minimal consumer proves separation. Other families are future qualifications. |
| Repository license and remote | Undecided; needed before external publication, not to draft or implement locally. |
| Linux backend | Undecided until D080 verifies Zynq-7000 support. |

The next concrete work is D001–D005 and D007: prove the installed vendor flows, particularly the standalone firmware build, then implement the coordinator around those verified recipes.
