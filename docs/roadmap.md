# Roadmap

The Phase 2 qualification below describes the earlier stage-script implementation.
The current flow renders `scripts/build.tcl` from `vivado/template.tcl`
and launches one Vivado process. Active stage results live in `build.json`.
Vivado 2026.2 built all three Zybo bitstreams with the template, including
the Tcl-created standalone cores in `rtl_ip`. It also exported the early
and final XSAs for `ps_gpio`. The Tcl harness checks all 49 contiguous
ranges across the two physical optimization settings.
See [Getting started](getting-started.md).

Dutchman is built in phases, each backed by native hardware qualification on
the Zybo Z7-20 example designs and a tool-free unit test suite.
{doc}`usage-model` describes the target consumer interface across all phases.

## Phase status

| Phase | Scope | Status |
| --- | --- | --- |
| **Phase 0 — Vendor spikes** | Linked synthesis checkpoints, non-project checkpoint P&R, early/final XSA exports, Vitis Python build failure detection | Complete |
| **Phase 1 — Foundation** | Config validation, project discovery, plain per-stage Tcl generation, single-session and per-stage `make hw` on Vivado 2026.2 | Complete |
| **Phase 2 — Safe commands & verified results** | Workspace ownership markers and locking, `DRYRUN=1` previews, scoped validation, flat stage paths, explicit `DCP=` entry, standalone `.xci`/`.xcix` isolation, atomic per-stage result records, timing reporting without Dutchman gates | Complete |
| **Phase 3 — Re-entry & inspection** | Content- and producer-based incremental reuse, partial single-session chains, hook indirect-input tracking, BD-referenced RTL tracking, offline `make status` | Planned |
| **Simulation** | Named `[sim.*]` sets and regressions, `.f` filelists, `make test`, standalone Verilator (`dutchman/verilator/`) and Vivado XSim (`dutchman/xsim/`) recipes | In progress |
| **Phase 4 — Firmware & combined builds** | Vitis 2026.2 Python API for platform, BSP and applications, `FLOW=sw XSA=`, combined `FLOW=all` | In progress |

## Phase 2 qualification baseline

- **Guarded commands and workspaces:** Ownership markers (`.dutchman-workspace`),
  per-project `flock` locks, symlink-escape refusal, source-overlap checks
  (including glob-matched files under paths with brackets or spaces), and
  non-mutating `DRYRUN=1` previews.
- **Scoped discovery and validation:** `make list` discovers manifests without
  requiring external board folders; `DRYRUN=1` previews and single-stage
  commands validate only the inputs they need.
- **Flat re-entrant hardware layout:** One active result per stage under
  `build/<project>/`, atomic per-stage evidence records under `evidence/`,
  run-scoped drivers and logs under `<run-id>/`, and explicit read-only `DCP=`
  entry with offline metadata checks and native Vivado part/state guards.
- **Read-only consumer sources:** Standalone `.xci` and `.xcix` files are
  staged into the build workspace before `import_ip` so Vivado never modifies
  consumer directories; stale workspace IP folders are cleared before
  `project.pre`.
- **Timing visibility without policy gates:** Route WNS and WHS are parsed and
  reported alongside timing, route status and DRC reports. Negative slack alone
  permits `write_bitstream`; Vivado enforces fatal bitstream DRCs natively.

### Vivado 2026.2 qualification summary

Both `blinky` (RTL only) and `ps_gpio` (Zynq PS7 block design) passed native
qualification on Vivado 2026.2 in both `single` and `per_stage` session modes,
alongside external `DCP=` entry, crash recovery, custom packaged IP, authored
and exported block designs, and standalone `.xci`/`.xcix` isolation.

Clean `make hw` baseline comparison on the Zybo demos (identical route timing
in both modes: `blinky` WNS 5.436 ns / WHS 0.252 ns, `ps_gpio` WNS 3.671 ns /
WHS 0.098 ns):

| Demo | `per_stage` | `single` | Saved |
| --- | --- | --- | --- |
| `blinky` | 250 s | 127 s | 49% |
| `ps_gpio` | 330 s | 234 s | 29% |

## Upcoming phases

### Phase 3 — re-entry and inspection

- Content and producer evidence to explain every rebuild and achieve zero
  vendor launches (including version probes) on unchanged repeats.
- Partial single-session chains starting from the first stale or missing stage.
- Aggregate `make hw` / `make build FLOW=all` requiring verified local ancestry even after
  an explicit `DCP=` run.
- Hook indirect-input declarations and BD-referenced RTL tracking at the
  project boundary.
- Offline `make status` showing stage states, slack, handoff provenance and
  reasons.

### Simulation — independent of combined builds

- Project-owned RTL simulation sets (requiring no FPGA part or Vivado install)
  and project/BD integration tests (`design = "project"`).
- Named regressions, `SIMULATOR=` selection, per-run log preservation for
  repeated seeds, and explicit blocking on missing verdicts, timeouts or
  unsupported models.

### Phase 4 — firmware and combined builds

- Vitis 2026.2 Python API integration tracking the shared platform with its BSP and each
  application independently, removing stale ELFs before compiling and checking
  `app.build()` return values explicitly.
- Local `early.xsa` handoff for `make build FLOW=sw` and `make build FLOW=all`, plus one-call
  `make build FLOW=sw XSA=<file>` for external hardware handoffs.
- Hardware-first fail-fast execution in `make build FLOW=all`, with no Vitis required for
  RTL-only projects.

## Deferred beyond core phases

Strategy sweeps, dedicated GUI launch targets, post-route simulation, remote
builds, JTAG/UART deployment, boot image packaging (`BOOT.BIN`) and Embedded
Linux (Yocto) remain out of scope for the core phases.
