# Phase 1 vertical-slice qualification

Qualified 2026-11-04 against the installed Vivado 2025.2 SW Build 6299465. The working path is request → complete project/component resolution → typed operation context → strict Jinja template → readable Tcl → native execution → checked observations/products → receipt/publication. The [support matrix](support-matrix.md) states the exact boundaries.

## Reproduce

Provision the host and pinned board dependency using [README](../../../README.md). Supply the vendor executable through PATH, `DUTCHMAN_VIVADO`, or ignored consumer-local settings; no machine path is part of the tracked configuration.

```sh
.venv/bin/python -m pytest -q tests/unit
DUTCHMAN_NATIVE=1 .venv/bin/python -m pytest -q tests/integration \
  --basetemp build/qualification/phase-1 \
  --junitxml build/qualification/phase-1.xml
```

The native matrix requires the explicitly available aimbot checkout and its pinned dependencies, selected by `DUTCHMAN_AIMBOT_ROOT` or an adjacent checkout. Board input can be selected with `DUTCHMAN_NATIVE_BOARD_REPO`. The qualification run executed every native scenario; skips do not establish support.

A direct user build is:

```sh
examples/zybo-z7-20-minimal/build.sh build \
  --project zybo_minimal --label dev --target xsa
examples/zybo-z7-20-minimal/build.sh build --label dev
examples/zybo-z7-20-minimal/build.sh build \
  --project zybo_ip_reuse --label ip-dev --target xsa
```

The host environment was Python 3.10.12 on Ubuntu 22.04.5 LTS, with Tcl 8.6.12 and Jinja2 3.1.6. Native journals identify IP Build 6300035 and SharedData Build 6298862. Host dependencies are pinned in `requirements.lock`; a normal build performs no downloads. `DISPLAY` is removed from the native child environment.

## Results

The host suite passes **46 tests**. The native suite passes **three scenarios**, with multiple actual Vivado sessions per scenario. [qualification.json](qualification.json) retains final counts, source hashes, product hashes and comparison counts without machine paths. Full native logs/workspaces remain ignored under `build/qualification/`.

| Scenario | Evidence established |
| --- | --- |
| [Project/XSA](../../../tests/integration/test_vivado_project.py) | One-shot project + XSA, saved-label native inspection/reuse, software-only edit preserving hardware, XDC edit forcing recreation/export, intentional native hook failure, historical output withdrawn from current success, safe clean retaining the lock inode. |
| [Reusable source IP](../../../tests/integration/test_vivado_ip.py) | Two projects/profiles and independent labels package/consume the same authored source. Complete published packages validate and instantiate in fresh catalogs. Unchanged stages reuse; a shared source edit creates a new package/project/XSA and makes the other consumer stale. Shared inputs are never modified by packaging. |
| [Aimbot equivalence](../../../tests/integration/test_aimbot_equivalence.py) | Ordinary Dutchman library/exported-BD flow compared against an independent native recipe using unchanged versioned design inputs. **Zero normalized inventory differences**; sources and existing Git status remain unchanged. |

The minimal native inventory verifies UART1 MIO 48–49 at 115200, a 100 MHz fabric clock, reset polarity `C_EXT_RESET_HIGH=0`, and GPIO at `0x41200000` with 64 KiB range. All native synthesis/implementation runs remain `Not started`. XSA ZIP/CRC checks verify the expected part/top, PS7 handoff metadata and absence of bitstream. These are project/handoff tests, not execution on a board.

The aimbot input is commit `f0cf4ca0d5e555f1216d040d08f36b664445414d`; board and library pins are those in the support matrix. The comparison includes part/board/top, ordered source and constraint membership/properties, cells/VLNVs/all configuration properties, ports, net/interface endpoints, address offsets/ranges and native run states. Generated BD directory prefixes are normalized; semantic properties are compared exactly. The independent [baseline recipe](../../../tests/integration/aimbot_baseline.tcl) specifies the intended versioned design rather than claiming the original legacy project-creation recipe works unchanged. No video logic, staged Makefile edits, untracked firmware notes, or dependency pins were changed.

## Host and failure contracts

The [unit suite](../../../tests/unit) checks complete hardware/software structure and references, selected dependency closure/cycles/VLNV conflicts, ordered source selection/visibility, overrides, exact dependency revisions and relevant dirty/ignored input provenance. Input membership/content and effective configuration changes affect identity; unrelated software metadata does not invalidate hardware.

Real Tcl interpreter round trips exercise empty strings, nested lists, whitespace, Unicode, metacharacters and all non-NUL ASCII controls. Missing rendering fields fail through `StrictUndefined`; invalid values are rejected. Tests exercise exported BD `1`/`3`/unknown outcomes, while authored tail values remain data. These tests establish adapter/encoder behavior; the native matrix separately establishes vendor behavior.

Ownership tests cover competing writers, stable lock identity through cleanup/recreation, wrong owners, escaping/symlinked outputs, and uncertain starting/running orphan records. A real subprocess test cancels an owned process group and grandchild and waits for exit. Unrelated processes are never selected by name. Packaging tests build/install a wheel offline into a temporary target and generate outside the checkout, verifying templates/helpers are distributed.

Publication tests reject nonzero native exits, malformed observations, invalid archives/part/top, external package file references, failed warning policy, stale hook outputs, mid-operation input edits and removed inputs. A later export that discovers changed inputs withdraws an already accepted stale project. A failed tool probe also cannot leave known-stale advertisements current. Products and historical receipts remain available for diagnosis; the single current-success map is `artifacts/manifest.json`.

## Native findings incorporated

- Vivado single-path `add_files`/`get_files` arguments still require a Tcl list; a safely quoted scalar is insufficient for spaces. The generated adapter emits explicit lists.
- Set board repositories before reopening the saved project in inspection/export sessions, or Vivado can unset the board association.
- Match native property names case-insensitively, then verify applied values against live objects. Reject protected identity conflicts in host validation.
- Copy native file names into ordinary strings before `close_project`. Retaining vendor file objects across close caused a native `UpdateStringOfFsPath` crash; the collector now serializes wrapper names before closing.
- Source BD Tcl in an isolated namespace and restore cwd/origin state. Recognize the qualified exported-script results without interpreting authored values as process status.
- The reset input polarity is native-inferred; assigning the read-only `C_EXT_RESET_HIGH` property failed. The fixture now leaves it inferred and verifies the resulting `0` in the native inventory.

The pinned Digilent board preset produces `PSU-1` through `PSU-4` critical warnings for negative DDR DQS skew values. Both the independent baseline and generated flow preserve the vendor values and record four explicit ID/reason waivers. No global warning suppression is used. Physical DDR validation and implementation timing/DRC remain later gates.

## Retained local evidence and next boundary

`build/qualification/phase-1.xml` records the final native suite. Within its pytest workspace, the project scenario retains `evidence/project-inventory.json`, `evidence/results.json`, and failed-hook logs before cleaning its label. The source-IP scenario retains versioned packages, receipts and native logs. The aimbot scenario retains baseline/generated inventories, an empty `inventory-diff.json`, XSA files and native logs. Generation packages retain resolved data, contexts, script/helper hashes and a stable current pointer; invocation and receipt records retain producing identities.

Phase 1 is complete for this support matrix. Phase 2 starts clean synthesis/P&R/bitstream and XSA mode `1`. Stage restart/recovery, Vitis/BSP/ELF, formal consumer migration, board deployment and Linux remain unimplemented. No native qualification here claims those behaviors.
