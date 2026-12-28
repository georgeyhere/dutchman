# Dutchman engineering roadmap

The Phase 2 qualification below describes the earlier stage-script implementation.
The current flow renders `scripts/build.tcl` from `vivado/template.tcl`
and launches one Vivado process. Active stage results live in `build.json`.
Vivado 2026.2 built all three Zybo bitstreams with the template, including
the Tcl-created standalone cores in `rtl_ip`. It also exported the early
and final XSAs for `ps_gpio`. The Tcl harness checks all 49 contiguous
ranges across the two physical optimization settings.
See [Getting started](getting-started.md).

[Usage model draft 3](usage-model.md) describes the target consumer interface.
This roadmap records engineering constraints, phase exits and qualification
evidence. Orca owns assignments, dependencies, worker reports and task status.

**Phase 2 is complete.** 2A–2J, 2G1 and 2N are integrated and reviewed
(the guarded CLI honours previews, stages use flat paths with checkpoint
inputs, required products are declared per stage, evidence is persisted
atomically and verified per stage in both session modes, timing is reported
with no Dutchman gate, and Vivado 2026.2 qualification passed both demos in
both modes, external `DCP=` entry, crash recovery, custom IP/BD forms and
standalone-IP isolation for both container formats). Phase 2 follow-ups
(F1–F11, Orca run `run_7b8467621797`) are integrated and reviewed: the
shipped example works from paths with spaces and documents clean-checkout
runs, the Sphinx docs match the Phase 2 contracts, generated Tcl carries
section banners with generator traceability, manifest parsing, session
preparation/verification and op building are refactored without behaviour
change, `dutchman.mk` uses a one-line consumer bootstrap with an
ambiguity-diagnosing path resolver, and the internal package is renamed to
grouped `dutchman_core` with `required_products` decoupled into layout.
Explicitly pending for
later phases: native standalone `.xci` refresh and GUI copy-back, native Make
runs from space-containing paths, candidate Dutchman provenance promotion,
and staging relative sibling files (such as `.coe`) beside a container. The
Phase 1 baseline at `ce261df`
passed 82 tool-free tests. Use disposable consumers for safety tests.

## Phase 2 — safe commands and verified hardware results

**Queue revised for draft 3 (2026-12-25).** Orca run `run_feb1cf0275f2`
(parent `task_879890b7b427`) keeps 2A–2D. New tasks replace 2E–2J: 2F
covers flat paths and checkpoint inputs, 2G1 IP isolation, 2H1/2H
history and session ownership, 2I timing reporting with the existing
check removed, and 2J the exit tests below. A new native task, 2N,
records Vivado 2026.2 checkpoint-state, timing-report and fatal-DRC
evidence before 2F and 2I. Gates sit on 2E, 2F, 2H1 and the parent exit.
Inspect the queue with

```sh
orca orchestration task-list --environment local --run run_feb1cf0275f2 --brief
```

Give each worker an isolated worktree containing both documents and the
reviewed prerequisites. Reproduce unsafe writes and discovery failures
first. Review ownership and command contracts before CLI integration,
record fixtures before persistence, and native evidence before accepting
checkpoint compatibility checks or vendor-specific reporting.

Protect consumer paths before any write. Reject unverified workspaces,
symlink escapes and input overlap. Serialize writers per project. Validate
selected inputs before starting work. Test Make from paths containing
spaces via both `-C` and external `-f`. Previews must create no files,
locks or tool processes.

### Engineering contracts

* **BuildCommand.** Resolve command, selected projects, build root, explicit
  inputs, simulation selectors and dry-run mode once. Resolve relative CLI
  path overrides (`DCP=`, `XSA=` and `BUILD_DIR`) consistently
  from the caller's working directory. Validate only the inputs needed for
  that operation. No plan or check target; use `DRYRUN=1` for previews.
* **Validation and execution.** Preview and execution use the same read-only
  checks. Validate all selected projects before any writes. Recheck inputs and
  file changes under lock. Only execution starts tools.
* **Evidence.** Key by canonical build root, project, stage and result name.
  Include schema version, run identity, state, effective inputs, producer
  identity, upstream run IDs, output identities, reported metrics, Git
  context and evidence paths. Distinguish the latest run from the last
  success.
  Publish records atomically. Missing, corrupt or unknown records cannot
  authorize reuse or deletion.
* **Example.** With current place and disabled phys_opt, an explicit route
  requests route alone. A stale place blocks it without mutation. A crash
  after route starts leaves place current, route failed and bit ineligible.
  In Phase 3 the next hardware build requests route and bit. With phys_opt enabled,
  substitute its verified result for place.

### Hardware changes

* Replace Phase 1's `ATTEMPT` paths and selectors with [one active result
  per stage](usage-model.md#2-how-do-i-resume-a-build). Reject obsolete
  selectors with migration guidance, especially on cleanup. Use separate
  roots for comparisons. Keep historical records, metrics, logs and reports
  without archiving every DCP, bitstream or ELF.
* Support compatible read-only [checkpoint inputs](usage-model.md#supply-an-existing-checkpoint)
  for individual stages. Verify path safety, matching `[device] part` and
  minimum physical state (`opt`/`place` unplaced; `phys_opt`/`route`
  placed; `bit` routed), rejecting mismatched parts or states rather than
  guessing. Record Dutchman provenance when present, or external ancestry
  and content hash otherwise, through downstream operations. External
  inputs cannot certify local upstream work.
* Import standalone `.xci` and `.xcix` into the workspace before output
  generation. Treat packaged repositories as immutable dependencies.
  Test BD replay, missing cores, source refresh and explicit GUI copy-back.
* Remove `[quality] require_timing_met` from config, examples and generated
  Tcl. Report WNS/WHS and retain timing, route-status and DRC reports.
  Negative slack alone permits bit generation. Propagate native Vivado
  errors, including fatal bitstream DRCs. Failed hooks or missing required
  reports fail their producer. No Dutchman waiver mechanism.
* Keep Python in charge of stage selection. Preserve standalone stage Tcl,
  serialization via `dutchman/shared/tcl.py` and offline checks of the
  pinned tool installation.
  Give each session a unique log and driver, and verify stage completion
  independently inside the chain. Refresh compile order at synthesis.

**Phase 2 exit.** Run blinky and ps_gpio on Vivado 2026.2 in both session
modes. Compare stage evidence, linked synth checkpoint, route timing and
deliverables. Replay a standalone stage. Exercise custom packaged IP and
both BD forms in a disposable consumer. Verify file contents and directory
membership remain unchanged around both standalone IP formats. Test
external DCP entry, incompatible inputs and a route crash after DCP creation.
Demonstrate that negative slack reaches `write_bitstream` and a native fatal
DRC returns failure. Retain the existing opt checkpoint reopen behavior.

## Phase 3 — re-entry and inspection

Use [content and producer evidence](usage-model.md#evidence-required-for-reuse)
to explain every rebuild. Unknown dependencies prevent reuse. Define hook
input declarations and track BD-referenced RTL at the project boundary.
Generate partial chains from the first required checkpoint. Aggregate builds
must establish local ancestry even after an external DCP run. Show reasons,
handoff provenance and slack offline. Clean only the selected owned tree.

**Exit.** Exercise the [change matrix](usage-model.md#which-changes-matter)
and resume from each enabled predecessor in both session modes. Match
previews against observed work. Demonstrate zero vendor launches on repeat,
forced reroute, failed rerun recovery and cleanup that preserves a second
build root. Verify executable identity without a live probe on a no-op.

## Simulation — independent of combined builds

Support [project and module tests](usage-model.md#simulate-and-test-a-design),
named regressions and simulator selection from the beginning. Qualify
Icarus RTL and XSim project workflows separately. No backend is qualified yet.
Run RTL simulations without a part or hardware toolchain. Unit-test cores
in the authoring project before packaging. Consumers test their own RTL
and exercise published IP through integration. Qualify case selection,
verdict detection, seed handling and waves per backend. Preserve repeated
seeds in separate run directories.

**Exit.** Run the two-case subset and all ten RTL cases, switch simulator,
reproduce a seeded failure and run project smoke with explicit models.
Reject missing verdicts and timeouts. Block unsupported models without
fallback. Keep hardware evidence intact.

## Phase 4 — firmware and combined builds

**In progress.** Dutchman renders a standalone Vitis Python recipe from
the manifest. The [Zybo PS GPIO example](../examples/zybo_demo/ps_gpio/sw/README.md)
passed a combined `FLOW=all STOP=project` build with Vivado and Vitis 2026.2.
Both Cortex-A9 apps built against one early XSA. Cleaning and rebuilding
`uart_hello` preserved the BSP library and `led_chase` sizes and timestamps.
A separate `generate FLOW=sw XSA=...` followed by a plain build also produced
both executables. The external override cleared after that invocation.

The tool-free suite covers hardware failure, missing products, application
failure, XSA changes and targeted cleanup. The platform and BSP share a
result. Each selected app runs its Vitis build and must produce a fresh ELF.
Native header dependency checks, broader release qualification and board
testing remain open.

**Exit.** Pass the release scenarios below and document migration from
legacy workspaces, timing configuration and persistent XSA settings.

## Release evidence

Use a fresh Linux consumer checkout with submodules, a PS/UART example
and an independent second project against one Dutchman revision. Capture
revision, dirty state, tool versions, command, actual stages, exit status,
artifact checks and sanitized log references for each row. Record failures
and pending checks explicitly. Do not check in generated workspaces.

| Scenario | Expected observation |
| --- | --- |
| 1. Fresh `make all` | Headless bitstream, bit-inclusive XSA, BSP and ELF from the local early handoff |
| 2. Repeat unchanged | No vendor invocation, including version probes |
| 3. Edit one app | Only that app rebuilds. A subsequent sw needs no Vivado |
| 4. Change placement directive | Place through bit in the selected root. Opt and firmware remain current |
| 5. Force route | One fresh route process from the enabled predecessor |
| 6. Compare two roots | Reuse an explicit opt checkpoint for experimental placement. Verify both roots retain independent outputs and accurate provenance |
| 7. Break BD, then separately break C | Nonzero Make result, named failure, preserved evidence, replay command and intact unrelated results |
| 8. Switch consumers | Both build unchanged from another directory and a path containing spaces |

Deferred work includes strategy sweeps, GUI launch,
post-route simulation, remote builds, deployment, boot packaging and Linux.

## Baseline evidence

The original shared documents are linked below. The working plan uses the
2026-11-27 restart requirements snapshot in Dutchman Datashard
(`src-a85f23bdbc660fc7d409620115aa148e353079fa52e0b396fb18912862f04fb1`)
and the subsequent usage review. The live documents were unavailable for
comparison. The older archived implementation is historical evidence.

- [Dutchman requirements (restart draft)](https://claude.ai/artifact/6RYQVL5v4jfJkCwXZNPbL9)
- [Dutchman implementation plan](https://claude.ai/artifact/Lk8FcvUKL8LgvPtQu6wiob)

| Phase | Status | Evidence |
| --- | --- | --- |
| 0 Vendor spikes | Done 2026-11-27, all four passed on Vivado/Vitis 2025.2 | Results table in the plan doc; datashard page mem-8a1953e1897c48b7a51374e0265a079c |
| 1 Foundation | Done 2026-11-28: exit gate met | 73 tool-free unit tests; `make hw` built both example projects natively, timing met; datashard page mem-3ef104500f694d54a6ed85842277a25b |

### Phase 0 corrections carried into the code

- The synth stage ends with `open_run synth_1` and `write_checkpoint`; the
  project run's own checkpoint has the IP as black boxes.
- Firmware (Phase 4) must check the Vitis `app.build()` return value and
  remove the old ELF first: a failed build returns 1, Vitis exits 0 and the
  old ELF stays.

### Retarget to Vivado 2026.2 and single-session `make hw` (2026-11-29)

- Phase 1 qualified Vivado 2026.2 on the-closet using the then-current
  `v2026_2` adapter. The Phase 0 results above were on 2025.2.
- `make hw` runs `scripts/<attempt>/hw.tcl`, which sources every stage script
  in one Vivado session. Stages still write their checkpoints. The project
  stays open from project to synth, and the routed/placed design stays open
  from opt to bitstream; opt always reopens synth.dcp, because in project
  mode `write_hw_platform -include_bit` looks for impl_1's bitstream and
  fails. `[build] hw_session = "per_stage"` restores one process per stage;
  single-stage targets always use a fresh process.
- Measured on the-closet (20 threads, clean build, `make hw`):

  | Demo | per_stage | single | Saved |
  | --- | --- | --- | --- |
  | blinky | 250 s | 127 s | 49% |
  | ps_gpio | 330 s | 234 s | 29% |

  Both modes met timing with identical route WNS/WHS (blinky 5.436/0.252 ns,
  ps_gpio 3.671/0.098 ns). A bare Vivado start is about 4 s here, so most of
  the saving is per-process design and part loading, not launch.

### Phase 1 notes for Phase 2

- `make hw` runs every stage in order each time; skipping unchanged stages is
  Phase 3.
- The runner deletes a stage's declared outputs before it runs, and success
  needs exit status 0 plus every output present.
- The PS7 example shows the Digilent preset's PSU-1 to PSU-4 DDR DQS
  critical warnings. At this baseline the Tcl timing check is enabled by
  default. Phase 2 removes that check and retains report generation.
