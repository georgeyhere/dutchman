# Implementation plan and task tracker

> **Interface revision, 2026-11-04:** One `build.sh` entry point handles normal one-shot builds, optional offline generation, and diagnostics. Labeled workspaces, automatic resolution/generation, ordered source inputs, and the concrete Phase 1 file layout are reflected below. Phase 1 is implemented and qualified; full-scope task completion is recorded below.

Planning baseline: 2026-10-31. Hardware-first roadmap selected by the user: 2026-11-02. This file owns task state; datashard retains requirements, evidence, decisions, and links here. Phase 1 milestones **M1.0–M1.3 are complete** for the qualified slice. Phases 2 onward are not started. The [qualification record](evidence/phase-1/qualification.md) and [support matrix](evidence/phase-1/support-matrix.md) distinguish real native evidence from illustrative later-stage scripts.

## Direction and finish line

Build hardware first, including reliable resume and recovery, before starting Vitis. The user selected both hardware-first delivery and finishing hardware reliability after the first clean bitstream/XSA build. Deliver small working milestones rather than implementing the entire framework upfront.

The v0.1 finish line is a pinned Dutchman submodule building aimbot's hardware and standalone firmware headlessly. Python owns configuration, planning, and generation; Tcl contains visible native operations and small live-state helpers.

The implementation order is project/component definition and generation → clean hardware → hardware reliability → firmware → consumer migration. This scheduling choice does not introduce a runtime P&R dependency into software builds: the software branch remains project → xsa(include_bitstream=false) → platform/BSP → application.

## Delivery phases and milestones

### Phase 1 — Working project generation

Detailed work order, interfaces, fixture design, and acceptance matrix: [Phase 1 implementation detail](phase-1.md). [Project/component ownership](project-model.md) and one parameterized `xsa` operation precede script generation. Phase 1 supports project generation and XSA mode `0`; Phase 2 adds hardware/mode `1`.

- **M1.0: Project and component model.** Define one hardware image plus software per project, multiple projects per repository, shared typed RTL/IP components, and their dependencies. Parse complete manifests before target selection; software sections do not block hardware commands.
- **M1.1: Runnable reference consumer.** Create a minimal Zybo PS/UART design with versioned inputs and pinned dependencies. Qualify no-display Vivado startup, project/BD creation, generated products, wrappers, and XSA export without bitstream on the installed 2025.2 release. Record exact tool builds, prerequisites, and native commands.
- **M1.2: First complete generator slice.** Implement a small Python package and one thin `build.sh` entry point that resolves configuration and generates scripts automatically during a build. Connect typed operation context → Jinja2 `StrictUndefined` template → generated Tcl → execution → checked observations. Include safe Tcl value/list encoding, basic workspace ownership, locking, subprocess handling, and failure logs from the first writing path. Review both Python and emitted Tcl before adding operations.
- **M1.3: Components and real project recreation.** Qualify an existing IP library and a tiny source-IP package with owned outputs consumed by two projects. Add named filesets, profiles, native properties, repositories, hooks, and authored/exported BD scripts. Recreate aimbot in an isolated workspace and compare topology, ports, addressing, clocks, constraints, and IP versions. Formal consumer integration/legacy-Make compatibility waits for Phase 5.

**Exit:** `build.sh build --target project`, `build.sh build --target xsa --include-bitstream=0`, and optional `build.sh generate` work with explicit project/label selection for complete project definitions and selected component dependencies. Generated commands are readable and directly rerunnable. Consumer sources remain untouched.

### Phase 2 — Complete clean hardware builds

- **M2.1: Native hardware operations.** Implement synthesis, optimization, placement, optional physical optimization, routing, and bitstream generation. Qualify actual completion states, checkpoints, IP/OOC dependencies, and artifact locations before relying on them.
- **M2.2: Validated hardware handoff.** Export an XSA containing the matching bitstream. Collect timing, utilization, routing, and DRC evidence; enforce quality gates and explicit waivers. Investigate aimbot's DDR warnings or justify narrow waivers. Publish checked artifacts and provenance atomically.

**Exit:** `build.sh build --target hw` produces a validated bitstream and XSA with bitstream for the reference consumer and aimbot. Native and quality failures propagate through the same CLI.

### Phase 3 — Reliable hardware reuse and recovery

- **M3.1: Freshness and stage control.** Implement content-based input identity, dependency invalidation, and reconciliation with native run state. Support unchanged reuse, `--to <stage>`, and qualified `--restart <stage>` boundaries. Preserve valid predecessors; reject unsupported boundaries with a clear explanation.
- **M3.2: Failure and concurrency behavior.** Complete interruption recovery, owned-process cancellation, orphan detection, lock contention, missing/corrupt artifact handling, and safe cleaning. Invalidated or interrupted work cannot remain advertised as current success.
- **M3.3: Usable diagnostics.** Finish `doctor`, `plan`, and `status`, including versioned JSON, stable error categories, log paths, and explanations of reuse/invalidation. Verify multiple projects/labels/profiles, paths containing spaces, and parallel CLI invocations.

**Exit:** the hardware acceptance matrix passes across separate processes. Repeated builds skip valid work; restarting placement preserves valid synthesis. This is the first usable **hardware-only checkpoint**. Complete this phase before starting Vitis implementation.

### Phase 4 — Standalone firmware and combined builds

- **M4.1: Qualified Vitis recipe.** First prove platform, standalone domain, BSP, and hello-world creation using an explicitly supplied XSA. Verify typed return statuses, intentional compile failure, source updates/deletions, linker settings, workspace reopening, and vendor-process cleanup.
- **M4.2: Firmware adapter.** Integrate platform/domain/application configuration through the supported Vitis Python API. Qualify explicit reference and copy source modes; never switch silently. Record exact platform export paths and publish validated ELF artifacts.
- **M4.3: Independent software branch.** Connect `project → xsa(include_bitstream=false) → platform/BSP → app` without synthesis/P&R. Implement `build.sh build --target sw`, application selection, explicit external-XSA mode, and `build.sh build --target all`. Verify common hardware-definition lineage across XSA without bitstream, XSA with bitstream, and firmware.

**Exit:** app edits rebuild the affected app; BSP changes rebuild dependent software; hardware-definition changes invalidate stale XSA/BSPs. `build.sh build --target sw` works without P&R.

### Phase 5 — Aimbot migration and v0.1 acceptance

- **M5.1: Consumer integration.** Add a pinned Dutchman submodule and manifest to aimbot; replace generic build logic with a thin consumer `build.sh` wrapper and optional legacy Make aliases. Preserve existing edits, video code, and simulation targets. Provide documented compatibility aliases; retire duplicate scripts only after equivalent builds pass.
- **M5.2: Clean-checkout qualification.** Exercise documented setup and `build.sh build --target all` from a fresh recursive checkout. Validate an independent reference consumer without modifying Dutchman. Publish the support matrix, troubleshooting instructions, output contract, and migration notes.

**Exit:** both consumers pass the [release acceptance scenarios](requirements.md#acceptance-scenarios) without GUI interaction or machine-specific paths in tracked configuration. Board validation is a later gate.

### Later phases

| Phase | Milestones | Completion gate |
| --- | --- | --- |
| **6 — Board interaction** | **M6.1:** discovery, board locks, qualified PS/DDR initialization, PL programming and ELF execution. **M6.2:** UART capture and bounded smoke tests, including selection/disconnection/mismatch/timeout failures. | One explicit command runs matching firmware on a uniquely selected Zybo and returns pass/fail from UART evidence. |
| **7 — SD boot** | **M7.1:** matching FSBL, explicit BIF, and Bootgen bundle. **M7.2:** power-cycle boot validation. | The bundle boots without a debugger. Generation performs no implicit media writes. |
| **8 — Linux** | **M8.1:** qualify Zynq-7000 backend options and record the decision/release pins. **M8.2:** image construction and serial boot testing. | The minimal reference design reaches Linux serial login. Video drivers and application porting remain aimbot work. |

After v0.1, schedule simulation sets, version constants, CI integration, hierarchy reports, and IP caching separately. They need not wait for Linux.

## Verification and tracking

- Use vendor-free tests for configuration, inventories, planning, encoding, publication, and process ownership. Use real Tcl round trips to verify quoting and injection resistance; mock runners do not establish vendor support.
- Run the native resume/failure matrix on the small reference consumer. Use aimbot for equivalence checks and representative integration tests.
- Require deterministic generated-script fixtures and readable diffs. A manifest setting must be traceable to its native command without a chain of dispatchers. Review both Python and emitted Tcl.
- Retain the existing `Dxxx` task identifiers below. Check off work only with reproducible commands, results, and evidence links; keep durable decisions and artifact references in datashard.
- A task spanning phases stays unchecked until its full scope is verified. Ownership, locking, basic publication, and process handling start in Phase 1; Phase 3 completes their recovery/concurrency behavior. XSA mode `0` starts in Phase 1, XSA with bitstream export in Phase 2, and lineage checks complete in Phase 4.

Agent-driven use is a second high-level use case. Keep the single shell entry point over the same callable engine used by future structured CLI/JSON or agent adapters. Phase 1 supplies basic versioned records/results and inspection; Phase 3 extends recovery and diagnostics, and D093 qualifies the agent workflow later. See [driver requirements](drivers.md).

## Defaults and boundaries

Initial support remains Linux, Vivado/Vitis 2025.2, and Zybo Z7-20. Use focused typed operations and explicit native scripts; a custom build DSL, general scheduler, automatic IP upgrades, and video redesign remain outside the initial scope. Hardware robustness precedes firmware implementation. Board validation is not required for v0.1 build acceptance.

## Task catalog and phase mapping

The original M0–M8 work-package labels are retained below so existing requirement/spec references remain meaningful. They are **work-package identifiers**, not the execution order; the delivery phases above govern scheduling.

| Existing work package | Delivery phase |
| --- | --- |
| M0 — Vendor qualification | Hardware project in Phase 1, clean hardware in Phase 2, resume/reset in Phase 3, Vitis in Phase 4. |
| M1 — Interface/coordinator/generation | First slice in Phase 1, complete hardware reliability/diagnostics in Phase 3, software extension in Phase 4. |
| M2 — Project/BD | Phase 1. |
| M3 — Hardware/handoff | XSA mode `0` begins in Phase 1; clean hardware/XSA with bitstream in Phase 2; resume/recovery in Phase 3. |
| M4 — Firmware | Phase 4; software's runtime dependencies still exclude P&R. |
| M5–M8 — Migration/board/boot/Linux | Corresponding delivery Phases 5–8. |

### P0 — Planning baseline

- [x] Inspect aimbot's current hardware/firmware flow and preserve its existing edits.
- [x] Inspect local 2025.2 tool/API availability and the supplied reference tools.
- [x] Create an independent local Dutchman repository and datashard binding.
- [x] Draft requirements, usage model, technical spec, research notes, and this plan.
- [x] Select the hardware-first phased roadmap with the user; finish hardware reliability before Vitis implementation.
- [ ] Review remaining proposed interface/schema details through concrete phase outputs and qualification evidence.

### Adopted design direction

Python owns configuration, orchestration, and focused Tcl/Vitis generation; narrow runtime helpers handle live tool objects. The [capabilities](capabilities.md) and [spec](spec.md) define the baseline; schema details require implementation evidence.

### M0 — Qualify the two vendor paths

Qualify each vendor operation before implementing a large layer around it. This work package is delivered incrementally: project/XSA mode `0` in Phase 1, clean hardware in Phase 2, continuation/reset in Phase 3, and firmware in Phase 4. The user selected hardware first; firmware qualification is not a prerequisite for the hardware milestones.

- [ ] D001: Capture exact installed Vivado/Vitis builds, host prerequisites, supported ARM compiler, and required licenses. Confirm no-display startup. Record results in a support matrix.
- [x] D002: Recreate a minimal Zybo PS + UART hardware design using authored Tcl in a disposable output directory. Validate BD, wrappers, generated products, PS clocks/DDR/UART configuration, and fixed XSA export.
- [ ] D003: Using the existing aimbot XSA as an explicitly external spike input, create a fresh 2025.2 standalone Cortex-A9 platform/domain, configure UART stdout, build BSP and a hello-world ELF, reopen, and rebuild without GUI. This XSA is not accepted as Dutchman's default handoff.
- [ ] D004: Verify actual Vitis success/failure return values, generated `.xpfm`/ELF paths, source import/update/delete behavior, linker settings, and client/server cleanup. Intentionally break C input to verify nonzero failure propagation.
- [ ] D005: Demonstrate native synth → place → route → bit progression across separate Vivado sessions. Test step reset from place/route, checkpoint preservation, disabled physopt, failed runs, and interruption. Distinguish API existence from supported resume semantics.
- [x] D006: Record the Python-led generation direction and draft the capability inventory and illustrative TOML specimen.
- [ ] D007: Validate the proposed platform/domain/app/fileset schema against aimbot needs and the installed vendor APIs; prove XSA without bitstream → BSP/ELF without P&R in the independent adapter spike.

**Phase 1 evidence:** D002 passes project/products/wrapper and XSA checks without runs. D001 remains partial: the support matrix records the exact Vivado/host build and no-display behavior; Vitis/compiler/license qualification remains Phase 4. D007 software structure is parsed now, but its BSP/ELF recipe is unqualified.

**Qualification gates:** D001/D002 establish the Phase 1 hardware recipe; the clean-build portion of D005 supports Phase 2 and its continuation/reset matrix completes in Phase 3. D003/D004/D007 establish the Phase 4 firmware/XSA-mode-0 recipe. The whole work package need not finish before other implementation starts. Fail unsupported operations clearly rather than building around unproven assumptions; do not rewrite the video design to make a spike pass.

### M1 — Consumer interface and coordinator

Depends on the relevant M0 findings. Covers R01–R02, R12–R13, R24–R27, Q02–Q05, Q07–Q08.

- [ ] D010: Implement the named fileset/source-group/native-property/platform-domain-app schema, effective configuration, manifest-relative/consumer-relative paths, profile/app selection, recorded request overrides and automatic manifest refresh, tool settings discovery, and host/vendor Python separation. Supply a lean pinned bootstrap path.
- [x] D011: Implement one thin `build.sh` launcher, a consumer forwarding wrapper, and Python subcommands for build/generate/list/doctor/plan/status/inspect/clean. Normal builds resolve/generate automatically. Version the basic JSON boundary and exit categories; verify multiple goals and parallel invocations cannot race a label.
- [x] D012: Implement a small dependency planner, ordered input inventory/identity, label ownership, stable locks outside disposable labels, immutable generation records with an atomic current pointer, artifact freshness, atomic publication and safe clean. Native vendor runs remain authoritative; defer a general cache/scheduler.
- [x] D013: Implement local locking and owned subprocess lifecycle, cancellation, orphan detection/adoption policy, and failure preservation. Keep mutation out of plan/status.
- [ ] D014: Add meaningful vendor-free tests for config failures, file additions/deletions, dirty dependency input, graph invalidation, explicit later `--to`/`--restart`, artifact corruption, concurrency, cancellation, and path/symlink safety.

- [ ] D015: Implement deterministic per-operation Tcl/Vitis script/request generation, safe value/list encoding, generated artifact retention and rerun commands. Test rendering without tools and qualify scripts against installed tools. `generate` must not start vendor processes.
- [x] D016: Draft the [concrete generated-Tcl/Python contract](generated-tcl.md) with six reference operation files, two narrow helper candidates, typed context/template examples, result protocol and readability rules. Syntax/helper/escaping and native-property probes are documented; vendor run semantics remain unqualified.
- [x] D017: Review the reference output and Python organization with the user, then implement one typed-context → strict-template → readable-script → native-observation vertical slice before expanding the general generator. Verify quoting and error paths with real Tcl; avoid growing a generic DSL or universal stage dispatcher.
- [x] D018: Define and structurally validate the full project/component model before generation: one hardware image per project, multiple projects per repository, reusable typed components/dependencies, software bindings, and isolated labeled workspace identity. Include ordered source groups, include/define visibility, fixed source conditions, inspectable resolved contexts, exact dependency identities and explicit local component overrides.
- [x] D019: Consume existing IP libraries and package a tiny authored IP into owned complete output using focused native scripts. Verify dependency order, integrity/relocatability, two-project reuse, source immutability, and invalidation before project/catalog creation.

**Phase 1 evidence:** [46 host tests and three native scenarios](evidence/phase-1/qualification.md) cover the completed tasks. D010 is partial (full schema and hardware path implemented; vendor software/app execution later). D014 retains its explicit later-stage control cases; D015 retains Vitis generation. D013 uses conservative orphan refusal, not automatic adoption. Recovery and the full hardware concurrency matrix remain Phase 3.

**Gate:** two fixture consumers work from different directories, including spaces; dry planning does not require vendor tools; failure and parallel invocation cannot publish false success or delete source files.

### M2 — Project and block design recreation

Delivered in Phase 1 alongside the relevant M1 foundation and D002. Covers R03–R04 and the project portion of R14.

- [x] D020: Implement generated focused Vivado scripts plus a small request/result protocol and live-query helpers, controlled batch environment, Tcl exception/nonzero-return handling, and generated workspace ownership.
- [x] D021: Configure declared part, board/IP repositories, HDL/file sets, XDC ordering, top, compile order, and hooks. Fail on missing files, unavailable IPs, or wrong board/part.
- [x] D022: Support both exported and authored BD Tcl, remote/managed BD discovery, validation, output generation, and wrapper path discovery. Publish an inventory/address-map report.
- [x] D023: Recreate aimbot's existing BD unchanged in an isolated directory using its pinned Digilent dependencies. Compare cells, ports, clocks/resets, address map, constraints, and top against a captured baseline.

**Phase 1 evidence:** the authored two-project reference and the unchanged aimbot export pass. Native source/constraint membership, cell/configuration properties, connectivity, addressing, and run states match the independent aimbot baseline with zero normalized differences. See [qualification](evidence/phase-1/qualification.md).

**Gate:** `build.sh build --target project` works headlessly for a minimal independent consumer and the aimbot design. Repeated calls reuse valid state; BD errors fail clearly. No design upgrade occurs implicitly.

### M3 — Hardware stages, restart, and handoff

Delivered across Phases 2–3 after project recreation, with early export of XSA without bitstream beginning in Phase 1. Qualify clean native operations before adapter use; complete D005's resume/reset matrix in Phase 3. Covers R05–R08 and hardware portions of Q01/Q03–Q06.

- [ ] D030: Implement synth, opt, place, optional physopt, route, and bit using the qualified native run mapping. Expose jobs and declared run settings.
- [ ] D031: Implement cross-session continuation, automatic native-state resume, `--to`, and qualified explicit `--restart` stage reset. Reconcile receipts with native state and artifacts after interruption or lost publication.
- [ ] D032: Collect checkpoints, utilization, timing, routing, and DRC evidence; enforce quality policy and explicit waivers. Resolve aimbot's recorded PS DDR warnings before migration acceptance.
- [ ] D033: **Partial: mode `0` implemented and qualified in Phase 1.** Implement one `xsa` operation with `include_bitstream=0|1`, flag-dependent prerequisites, mode-specific identities/outputs, atomic publication, XSA/bit association, hashes/provenance, and a stable handoff. Mode `0` begins in Phase 1; mode `1` is qualified in Phase 2.
- [ ] D034: Execute clean/repeated/interrupted/failed/stale/restarted integration scenarios. Change place settings, XDC, BD/IP inputs, and corrupt outputs to test real invalidation behavior.

**Gate:** `build.sh build --target hw` produces a validated `.bit` and `.xsa`; stop/resume across every advertised stage works in separate processes; no false success or unnecessary synthesis in valid later-stage resumes. A reproducible build here means controlled inputs and traceable outputs, not byte-identical bitstreams.

### M4 — Platform, BSP, and application build

Scheduled in Phase 4 after the hardware reliability checkpoint; D003–D004 qualify the adapter first. This implementation ordering does not make P&R a runtime prerequisite for software. Covers R09–R11 and the software portions of R12/Q01/Q03–Q07.

- [ ] D040: Implement `vitis -s` adapter and typed request/results, explicit generated/external XSA modes, domain validation, BSP settings/libraries/custom driver input, and platform create/reopen/rebuild behavior.
- [ ] D041: Resolve and verify the complete platform export at its valid generated workspace path; avoid arbitrary `.xpfm` discovery. Defer relocatable export packaging. Conservatively recreate workspace after incompatible XSA/platform changes.
- [ ] D042: Implement application source/header/assembly inventory and explicit reference/copy modes, qualifying native reference support and copy synchronization. Add build flags, include/library paths, linker policies, component build, ELF validation, and optional map/size outputs.
- [ ] D043: Implement project → xsa(include_bitstream=false) → platform → selected apps plus the hardware implementation branch and per-app fingerprints. Verify an app edit does not rerun hardware; a BSP edit rebuilds platform/apps; a changed XSA cannot reuse an old BSP.
- [ ] D044: Verify clean build, unchanged repeat, app add/delete/rename, failed compile/link, stale checked-in XSA avoidance, workspace reopen, and vendor process cleanup.

**Gate:** `build.sh build --target all` produces traceable bit/XSA/platform/ELF for the minimal consumer and aimbot firmware without GUI or absolute-path rewriting. Hardware compatibility and application compilation do not yet establish correct HDMI output on the board.

### M5 — Integrate aimbot and publish a usable v0.1

Depends on M4. Covers R14 and complete v0.1 acceptance.

- [ ] D050: Verify private repository/submodule access during release acceptance. The initial planning commit and private remote already exist; no repository creation is pending. Decide a license before any external publication, not as a private v0.1 blocker. Commits and pushes remain separately authorized actions.
- [ ] D051: Add a pinned Dutchman submodule to aimbot, version a project manifest, and preserve existing Make edits. Provide compatibility aliases for `project`, `full`, `vitis_init`, `vitis_build`, `vitis` and document the old `STOP_AFTER` mapping, output directory changes, and any behavior changes.
- [ ] D052: Keep aimbot simulation targets and video-specific design/software in aimbot. Retire hardcoded generic scripts, generated-workspace sanitization, and the checked-in XSA as default firmware input after both paths are compared successfully.
- [ ] D053: Verify a clean recursive checkout, pinned dependencies, tool preflight, reproducible input inventory, no GUI, independent second consumer, and all release acceptance scenarios. Publish a support matrix and troubleshooting guide.

**Gate:** a new user can follow the documented setup and one-shot `build.sh build` invocation; aimbot's build no longer depends on local absolute paths or duplicate generic logic. Publication and commits remain separate user-authorized actions.

### M6 — Board discovery, JTAG, and UART

Depends on M5 and physical board access. Covers R15.

- [ ] D060: Qualify installed hw_server/debugger interfaces and define stable cable/device/UART selection, remote endpoint handling, board locks, and target discovery.
- [ ] D061: Implement explicit PL programming and a Zynq-specific PS reset/clock/DDR initialization procedure associated with the built XSA. Determine the appropriate supported debugger Tcl/Python interface for this release; keep it separate from the Vitis build adapter.
- [ ] D062: Download/start the matching ELF, capture UART before reset/run, and implement configurable marker/timeout smoke checks. Record deployed artifact identities and transcripts.
- [ ] D063: Test ambiguous board selection, disconnected cable/UART, hardware/firmware mismatch, timeout, repeated run, and reset behavior. Prove hello-world first, then aimbot's video app.

**Gate:** one explicit command runs known firmware on a uniquely selected Zybo and returns pass/fail from a bounded UART check. Video functional acceptance is separately defined in aimbot.

### M7 — SD boot packaging

Depends on M4/M6 evidence. Covers R16.

- [ ] D070: Qualify Zynq-7000 FSBL generation from the same hardware handoff and the release's Bootgen/BIF flow. Determine whether automatic platform boot components are suitable or need an explicit FSBL component.
- [ ] D071: Implement deterministic boot input selection and BIF generation; package FSBL + bitstream + application, with provenance. Generate files only; no implicit media writes.
- [ ] D072: Validate cold/power-cycle SD boot and UART result on Zybo; document boot-mode jumper and media requirements.

**Gate:** a matching SD bundle boots without an attached debugger. Flash programming and media writing stay separately scoped.

### M8 — Linux backend selection and first boot

Depends on a stable XSA handoff and board/UART access. Covers R17.

- [ ] D080: Compare release-qualified Zynq-7000 support in available PetaLinux/Yocto/EDF workflows, including host dependencies, headless setup, Zybo board/device-tree support, licensing, and maintenance burden. Do not choose merely because EDF is installed.
- [ ] D081: Record a backend decision and exact release/source pins. Define bootloader, kernel, DT, rootfs, SD packaging, and cache/download contracts separately from Vitis standalone.
- [ ] D082: Implement the selected headless hardware import and image build. Establish a UART boot/login test on the minimal Zybo design before integrating video drivers/userspace.

**Gate:** reproducible image inputs and successful serial Linux boot on the actual board. Video capture/display drivers, DMA memory policy, and application porting belong in subsequent aimbot work.

### Post-core feature backlog

- [ ] D090: Named simulation sets reusing filesets, xsim/pass markers first and cocotb adapters later; coordinate migration of aimbot simulations explicitly.
- [ ] D091: Optional generated RTL/C version constants and stable build/report artifacts without modifying consumer sources.
- [ ] D092: CI-neutral machine results, changed-project planning/templates, hierarchy reports and qualified IP cache/reuse.
- [ ] D093: Qualify an agent-facing driver over the shared build engine with structured requests/results, capability discovery, status, cancellation, artifacts/log references, and actionable failures. Use a versioned CLI/JSON surface first; optional MCP/API adapters reuse it. Agent-specific implementation is outside Phase 1.

### Open decisions and risks

| Item | Proposed default / resolution task |
| --- | --- |
| Initial tool releases | 2025.2 only; qualify installed builds in D001. Do not upgrade for the newer MCP. |
| Native place/route reset fidelity | Require D005/D031 evidence; document coarser fallback explicitly if needed. |
| Vitis source/linker/export behavior | Qualify D004/D041/D042; explicit reference/copy modes, preferred native references only after evidence, synchronized deletions for copies, no silent fallback. |
| Timing/DRC/DDR warnings | Strict explicit policy; investigate or justify narrow waivers in D032, preserving evidence. |
| Board availability and UART mapping | Unknown; required for M6 onward, not for the v0.1 build acceptance gate. |
| Generic board scope | Zybo first, consumer-declared board/IP data; a second minimal consumer proves separation. Other families are future qualifications. |
| Repository license and remote | Private remote and initial planning commit exist. License decision precedes any external publication. |
| Linux backend | Undecided until D080 verifies Zynq-7000 support. |

**Next work:** Phase 2, starting with M2.1: qualify clean synthesis → optimization → placement → routing → bitstream on the minimal consumer before adding adapter operations. Then qualify mode-1 XSA, timing/DRC gates and the aimbot handoff. Fine-grained resume/recovery and Vitis remain Phases 3 and 4.
