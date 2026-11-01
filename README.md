# Dutchman

Headless, resumable AMD/Xilinx SoC builds, reusable as a Git submodule. Hog-inspired features/schema with an independent Python-led script-generation implementation.

**Status: planning draft, 2026-10-31.** This repository contains requirements and a proposed design; the commands below are the intended interface, not an implemented build system.

The first target is a Digilent Zybo Z7-20 (`xc7z020clg400-1`) with Vivado and Vitis 2025.2 on Linux. Dutchman will recreate a Vivado project and block design, build hardware, export an XSA, generate a standalone platform/BSP, and build firmware through Make commands. Later milestones add JTAG/UART interaction, SD boot packaging, and Linux integration.

The consuming project owns its RTL, block-design Tcl, constraints, firmware, board/IP dependencies, and configuration. Dutchman owns orchestration, vendor-tool adapters, build state, and artifact contracts. Aimbot is the first migration target; video behavior stays there.

Read these documents in order:

1. [Requirements](docs/requirements.md): scope, priorities, and acceptance criteria.
2. [Usage model](docs/usage-model.md): submodule integration and intended commands.
3. [Technical specification](docs/spec.md): configuration, stage graph, resume semantics, and adapters.
4. [Implementation plan](docs/plan.md): ordered work packages and verification gates.
5. [Research and aimbot audit](docs/research.md): observed issues, evidence, and open questions.
6. [Hog feature/schema map](docs/hog-feature-map.md): capabilities adopted as design concepts and the illustrative [manifest](examples/zybo-z7-20/dutchman.toml).
7. [Historical Hog review](docs/hog-review.md): source evidence, caveats, and the superseded backend-adoption recommendation.
8. [Generated Tcl and Python organization](docs/generated-tcl.md): concrete output examples, proposed source/template layout, and readability criteria for both languages.

The proposed core uses a thin Make interface, Python orchestration/generation, focused Vivado runtime Tcl, and the Vitis Unified Python API. Generated scripts are readable, retained, and directly rerunnable. Software uses a fresh metadata-only XSA so BSP/application builds do not require P&R. Exported block-design Tcl remains supported; hand-authored Tcl is an equal input option. Vivado Project Mode supplies the initial run/checkpoint mechanism.

Project memory is bound by `.llmwiki.json` to the `dutchman` namespace in the separate datashard repository. Implementation task status belongs in [the plan](docs/plan.md). No toolchain build or board validation has been performed for Dutchman yet.
