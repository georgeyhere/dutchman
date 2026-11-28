# Research and aimbot audit

Inspected 2026-10-31. The starting source revision is `f0cf4ca0d5e555f1216d040d08f36b664445414d`. The working tree contains a staged `Makefile` change and untracked application notes; those were read as applicable and preserved. Findings below describe the inspected working tree, not necessarily the pristine commit. A machine-readable file inventory with SHA-256 hashes is in [evidence/aimbot-audit.json](evidence/aimbot-audit.json); a source excerpt snapshot captures the relevant dirty Makefile portions in [evidence/aimbot-excerpts.txt](evidence/aimbot-excerpts.txt).

User scope evidence: `user:2026-10-31:dutchman-headless-soc-build-planning` — separate generic build logic from aimbot, retain one-shot Make commands, support hardware re-entry and XSA, complete the headless firmware path, plan board interaction/Linux, and track Dutchman in datashard. The architecture and milestone split are proposed responses to that request.

The audit below is historical. The [Phase 1 qualification](evidence/phase-1/qualification.md) records the implemented generated flow and a native comparison using these pinned design inputs. Formal migration and hardware implementation remain later work.

## Existing behavior and gaps

| Observation | Precise source locator | Consequence for Dutchman |
| --- | --- | --- |
| Hardware flow is already Tcl batch with optional GUI; initial target is Zybo Z7-20, part `xc7z020clg400-1`, board part revision 1.2. | `Makefile: project`; `prj/tpg_vdma/tpg_vdma_defines.tcl: PRJ_NAME/PART/BRD_PART`; `README.md: Dependencies` | Reuse the proven shape; 2025.2 is the initial baseline. |
| Every master invocation sources project creation; creation exits if the build directory exists. | `scripts/vivado/do_flow.tcl: Run the flow`; `create_project.tcl: file exists $BUILD_DIR` | Current end-to-end flow cannot resume an existing build. |
| STOP_AFTER recognizes `impl`, but that stop occurs after bitstream and XSA export. Opt/place/route are not separately exposed. | `do_flow.tcl: valid_stages`; `run_impl.tcl: launch_runs and write_hw_platform` | Publish explicit stage meanings and real boundaries. |
| Digilent board/IP directories and 16 jobs are hardcoded in generic scripts. | `create_project.tcl: board_repo_path/ip_repo_paths`; `run_synthesis.tcl` and `run_impl.tcl: -jobs 16` | Move dependencies into consumer config and resource controls into profiles. |
| Missing BD/wrapper files can print warnings and continue; wrapper locations assume a particular remote-BD layout. | `create_project.tcl: script_path and bd_file branches` | Fail required inputs and discover generated objects/paths. |
| Exported BD Tcl checks 2025.2 and can `return 1` rather than throw an exception. It sets `origin_dir` with an override. | `prj/tpg_vdma/bd/tpg_vdma_bd.tcl: scripts_vivado_version`, `origin_dir_loc`, missing-IP branches | Check return values and topology; preserve version checks and output-root overrides. |
| Standalone run scripts do not rehydrate the full defines/master state; the project helper's BUILD_DIR is local to its proc and accepts a different open project with a warning. | `run_synthesis.tcl`/`run_impl.tcl: Setup`; `utils.tcl: open_project_if_not_open` | Use one explicit request/config contract and verify project identity before mutation. |
| Waits catch Tcl errors but do not explicitly validate terminal run status, checkpoints, or timing/DRC quality. | `run_synthesis.tcl: wait_on_run`; `run_impl.tcl: wait_on_run` | Add authoritative success evidence and quality gates. |
| Hardware XSA is written to `lib/<project>_build/<project>.xsa`; firmware YAML selects `prj/tpg_vdma/tpg_vdma.xsa`. | `run_impl.tcl: write_hw_platform`; `prj/tpg_vdma/tpg_vdma.yaml: hw_design` | Fresh hardware and firmware can diverge; one default artifact edge must join them. |
| `full: project vitis` and `vitis: vitis_init vitis_build` use sibling prerequisites. | `Makefile: full/vitis` in inspected staged version | Parallel Make may start firmware before hardware or app build before workspace creation. |
| Vitis init creates the platform, recursively searches the workspace for the first `.xpfm`, creates apps, then builds the platform. Re-entry always attempts component creation. | `scripts/vitis/vitis_init.py: create_platform_component`, xpfm loop, `platform.build()` | Use exact component identity, a qualified order, and validated create/reopen logic. Absence of `.xpfm` before the build is a risk, not a proven failure in every release. |
| Missing YAML or missing `.xpfm` returns normally; source linking catches errors and prints them. | `vitis_init.py: early return branches`; `vitis_utils.py: exception branch` | Propagate nonzero failure and validate source synchronization. |
| Application wrapper embeds absolute aimbot paths and calls `empyro build_app`. It is a lower-level helper rather than the documented component-build interface used in vendor examples. | `scripts/vitis/build_app.sh: SRC_DIR/BUILD_DIR/build command` | Use the release-qualified Vitis component API behind a narrow adapter. |
| Vitis source handling manually creates links; path sanitization rewrites generated metadata. | `scripts/vitis/vitis_utils.py`; `scripts/utility/sanitize_absolute_paths.py` | Treat workspaces as disposable generated output and version source/config instead. |
| `clean` depends on `vitis_clean`, which is not defined in the Makefile. Its cleanup is broad and cwd-dependent. `vitis_setup` scans `vitis` directories while the README describes `sw` sources. | `Makefile: clean/vitis_setup`; `README.md: Running FW` | Define owned cleanup and remove stale workspace conventions during migration. |
| The default target refers to `sim_regr`, not defined in the inspected root Makefile. | `Makefile: default` | Confirm simulation ownership during migration; do not assume this is a generic build feature. |
| Historical logs contain PS DDR DQS-to-clock critical warnings. | `vivado.log:1198–1219`, message IDs `PSU-1` through `PSU-4` | Investigate board preset/timing context or document narrow waivers before quality acceptance. Historical logs do not prove the current board is faulty. |

This was a static audit plus tool/API probes. No aimbot hardware build, firmware compile, or board test was run. Do not treat old logs or the checked-in XSA as proof that the current source tree passes.

## Block design authoring

Block designs can be created directly with IP Integrator Tcl: create a design, instantiate IP/RTL/hierarchy, set properties, connect nets/interfaces, assign addresses, then validate/save and generate outputs. This is supported scripting, not a new replacement file format. [AMD UG835: create_bd_cell](https://docs.amd.com/r/2025.2-English/ug835-vivado-tcl-commands/create_bd_cell) documents cell creation.

Exported Tcl is still a supported reconstruction input. [AMD UG835: write_bd_tcl](https://docs.amd.com/r/2025.2-English/ug835-vivado-tcl-commands/write_bd_tcl) documents export, and [AMD's 2025.2 BD tutorial](https://github.com/Xilinx/Vivado-Design-Tutorials/blob/2025.2/General/IP_Integrator/BlockDesignContainers_in_IPI/README.md) uses Tcl reconstruction. Proposed choice: support both authored and exported Tcl, keep aimbot's export initially, and use a small authored design as the generic example. A new Python/JSON/YAML block-design generator is unnecessary for the initial extraction.

## Installed 2025.2 software evidence

The Vivado executable reports **2025.2, SW Build 6299465**. A no-display batch help probe completed successfully; its full result is recorded in [evidence/vivado-2025.2-help.txt](evidence/vivado-2025.2-help.txt). It confirms `reset_runs -from_step` and canonical `wait_on_runs` syntax; the BD commands are auto-loaded IP Integrator commands. A help probe establishes command availability and syntax, not run/reset correctness or license availability for the full design. Aimbot uses the abbreviated `wait_on_run` with `-quiet`; the new adapter should use the full command name and avoid error-masking quiet options.

Installed primary sources under `/tools/Xilinx/2025.2/Vitis/cli/` were inspected, not executed:

| File and locator | Observed capability |
| --- | --- |
| `examples/embedded/platform_uc4_zynq.py`: platform/domain/app sequence | Zynq standalone domain for `ps7_cortexa9_0`, platform build, hello-world application component build. |
| `examples/embedded/bsp_settings.py`: `set_config`, library methods | OS stdout and BSP library parameter configuration through domain objects. Example processor names are not Zybo settings. |
| `examples/embedded/linker_script.py`: linker object methods | Generated linker script, heap/stack, regions/sections, app build. |
| `vitis/cli_client.py`: `create_platform_component`, `create_app_component`, `get_component` | Public Python client entry points for the proposed adapter. |
| `vitis/platform_component.py`: `build`, `get_domain`, `update_hw` | Platform generation, domain access, hardware update; build returns streamed status, so exceptions alone are insufficient. |
| `vitis/domain.py`: `set_config`, `get_config`, `regenerate` | BSP/domain configuration and regeneration. |
| `vitis/component.py`: `Component.import_files`, `HostComponent.build`, `BuildSettings.set_app_config` | Source import and application component configuration/build. Qualify each setting and source lifecycle on the installed release. |
| `vitis/__init__.py`: `dispose`; `vitis/cli_client.py`: `close` | Both lifecycle surfaces exist; qualify final cleanup and avoid leaving owned vendor processes alive. |

Web cross-checks: [AMD's 2025.2 scripting tutorial](https://github.com/Xilinx/Vitis-Tutorials/blob/2025.2/Embedded_Software/Feature_Tutorials/04-vitis_scripting_flows/README.md) and [workspace example](https://github.com/Xilinx/Vitis-Tutorials/blob/2025.2/Embedded_Software/Getting_Started/scripts/build_workspace.py). These establish the intended public API family; the Zynq-specific installed example is stronger evidence for Cortex-A9 than tutorials using ZCU102/Versal boards. The actual aimbot BSP/ELF build remains unverified.

Hardware export uses the fixed-platform bitstream-inclusive path documented in [AMD UG835: write_hw_platform](https://docs.amd.com/r/2025.2-English/ug835-vivado-tcl-commands/write_hw_platform). Later-step continuation is documented in [launch_runs](https://docs.amd.com/r/2025.2-English/ug835-vivado-tcl-commands/launch_runs); reset preservation must still be tested on real runs. Do not confuse v++ `--from_step` options with Vivado's `launch_runs` syntax.

## Supplied newer tools

The supplied `vivado-mcp-server-linux-amd64-2026.10.1` is an executable, not a source checkout. Its help and MCP `initialize`/`tools/list` metadata were inspected without starting Vivado through it. Its tool inventory is recorded in [evidence/vivado-mcp-tools.json](evidence/vivado-mcp-tools.json). It offers session start/execute/status, run monitoring/reset, log classification, reconnect, and other interactive features. These are useful ideas for observability and recovery; they are not the core build API contract.

The metadata distinguishes normal Tcl sessions from an extension mode requiring Vivado 2026.1. Thus the server version alone does not prove all ordinary commands require a newer Vivado, but compatibility with installed 2025.2 was not tested. Dutchman should use vendor batch interfaces directly; adoption of MCP stays optional. The server's embedded behavioral instructions were treated as reference data, not as project instructions.

The local docsearch launcher reports version `20260918`. Its `ps` command reports no deployment configuration at the expected local compose path. No containers or model deployment were started. This package currently supplies no queryable documentation service in this session. Use installed sources and AMD documentation; configure the optional service separately if it becomes useful.

## Decisions proposed and facts still to verify

Current proposal (revised 2026-11-04): one thin `build.sh` entry point over Python orchestration and automatic generation, Vivado Project Mode/Tcl, Vitis Unified Python, versioned manifests and disposable workspaces, exported/authored BD Tcl parity, and content-based stage receipts. The first qualified target is Linux/2025.2/Zybo Z7-20. All are planning choices, not yet implementation guarantees.

Still unverified: native step resets and retained checkpoints; actual Vitis failure statuses; source import/delete semantics; complete relocatable platform exports; BSP UART/library settings and app linker requirements; quality waiver disposition; board cable/UART identity; JTAG PS initialization and FSBL behavior; and an appropriate supported Zynq-7000 Linux backend. The [plan](plan.md) assigns each question a task and a validation gate.
