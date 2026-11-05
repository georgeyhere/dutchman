# Dutchman

Headless, resumable AMD/Xilinx SoC builds, reusable as a Git submodule. Python owns configuration, orchestration, and readable vendor-script generation.

**Status: planning draft, revised 2026-11-04.** This repository contains requirements and a proposed design. The shell commands and workspaces described here are intended interfaces, not an implemented build system.

The first target is a Digilent Zybo Z7-20 (`xc7z020clg400-1`) with Vivado and Vitis 2025.2 on Linux. Dutchman will recreate a Vivado project and block design, build hardware, export XSA, create a standalone platform/BSP, and build firmware headlessly. Later milestones add JTAG/UART interaction, SD boot packaging, and Linux integration.

A consumer repository can contain multiple named projects, each defining one hardware image and its firmware/software. Shared components supply RTL, existing packaged-IP libraries, or authored IP to package. The consumer owns sources and declarations; Dutchman owns generic build logic, native adapters, state, and artifact contracts. Aimbot is the first migration target.

The proposed workflow uses one thin shell entry point:

```sh
./build.sh build --project hdmi_tpg --label hdmi-dev --target xsa --include-bitstream=0
./build.sh build --label hdmi-dev
```

A normal build resolves current inputs/configuration, generates readable scripts when needed, executes the request, and publishes validated products. A label names its disposable `build/<label>/` workspace and retained history. An optional `build.sh generate` subcommand stops before vendor execution for offline review. Make wrappers are optional.

Read these documents in order:

1. [Requirements](docs/requirements.md): scope and acceptance criteria.
2. [Usage model](docs/usage-model.md): the single entry point, labels, daily edits, and outputs.
3. [Technical specification](docs/spec.md): ownership, resolution, lifecycle, reuse, and publication.
4. [Project/component and XSA model](docs/project-model.md): system boundaries and illustrative manifests.
5. [Generated Tcl and Python organization](docs/generated-tcl.md): readable output and implementation boundaries.
6. [Capabilities](docs/capabilities.md) and [human/agent drivers](docs/drivers.md): supported concepts and shared engine.
7. [Research and aimbot audit](docs/research.md): evidence and qualification limits.

The [implementation plan](docs/plan.md) tracks the hardware-first milestones. [Phase 1 detail](docs/phase-1.md) specifies the proposed file tree, CLI, module boundaries, generated scripts, workspace records, and review/acceptance slices. The [manifest specimen](examples/zybo-z7-20/dutchman.toml) contains placeholder design inputs and does not yet include the [Phase 1 source-group fields](docs/phase-1.md#initial-source-schema-slice).

One XSA goal uses `include_bitstream=0|1`, default `0`. Software uses mode `0` without P&R; hardware bundles use mode `1` with a matching bitstream. Exported and authored BD Tcl are supported inputs. Vivado Project Mode supplies the initial native run/checkpoint mechanism.

Human and structured agent interfaces share one callable engine. Normal builds require no AI or MCP service. Project memory is bound by `.llmwiki.json` to the `dutchman` namespace in the separate datashard repository. Task status remains in the plan. Dutchman has no qualified end-to-end vendor build or board validation yet.
