# Usage model

Revised proposal, 2026-10-31. These targets are not implemented yet. Hog supplies feature/schema ideas; Dutchman uses its own Python generation/execution flow and small vendor-side scripts. See [spec](spec.md) and [feature map](hog-feature-map.md).

## Consumer model

The consumer owns source/BD/constraints/firmware, pinned board/IP dependencies, and `prj/<project>/dutchman.toml`. Dutchman is a pinned submodule included through a small Make fragment. Python discovers manifests/default apps so project names are not duplicated in a Make registry. A consumer can configure a discovery directory; no mandatory `Hog`, `Top`, or `Projects` layout is inherited.

With one project/app, omit selectors. With several, use `PROJECT=...` and `APP=...` consistently. `PROFILE=dev` is the default; resource overrides such as `JOBS=8` are recorded. The [example manifest](../examples/zybo-z7-20/dutchman.toml) shows the proposed data model with placeholder inputs, not a runnable design.

## Everyday targets

| Command | Intended behavior |
| --- | --- |
| `make help` | Discover projects/apps and controls; default target. |
| `make project` | Recreate/reuse project, BD, products and wrapper for inspection. |
| `make hw` | Build bitstream and final fixed XSA including bitstream. |
| `make sw APP=demo` | Prepare current hardware metadata, platform/BSP and ELF without requiring P&R. |
| `make all` | Ensure compatible hardware and selected/default software artifacts. |
| `make status` | Show validity, failure/interruption, native state last observed, and exact paths. |
| `make clean` | Remove only this owned project/profile output root. |

Repeated commands naturally resume/reuse valid work. Source/configuration changes invalidate the appropriate operations and explain why. Hardware-only projects can use `all` with no apps. Build targets never imply deployment.

## Stage control and generated scripts

```sh
make hw TO=place
make hw                       # continue from valid native state
make hw RESTART=place          # explicitly rerun placement and descendants
make generate TARGET=sw        # emit scripts/requests without vendor execution
make plan TARGET=all
make doctor
```

Expert aliases `synth`, `opt`, `place`, `physopt`, `route`, `bit`, `metadata`, `xsa`, `platform`, and `app` expose individual boundaries. `metadata` is an early fixed XSA without bitstream; `xsa` is final export with bitstream. `app` selects an application through the software branch. The revised interface has no strict `FROM` flag. Invalid restart/target combinations fail clearly.

Python generates readable per-operation Tcl/Vitis scripts or requests under `generated/`, with effective configuration and vendor rerun commands. Inspect or rerun them directly when debugging. Generation validates host-side configuration/rendering; installed-tool preflight and execution establish native property support and actual build correctness.

Software defaults to fresh project metadata, never an arbitrary old checked-in XSA. `make sw XSA=/path/to/handoff.xsa` explicitly selects external hardware, records its hash/origin, and bypasses local hardware only for the software branch. `all` rejects this override until an explicit external/local bundle contract is defined. Packaging verifies hardware lineage rather than assuming matching filenames imply compatibility.

## Local setup and outputs

Ignored `.dutchman.local.toml` or documented environment settings provide tool settings-script/executable paths and later hw_server/cable/UART details. The runner activates child environments; no repository-specific shell sourcing is required. An already-activated tool environment also works. Host Python and vendor Python remain separate.

Output root is `build/dutchman/<project>/<profile>/`, containing generated scripts, workspaces, logs, reports, and artifacts. Stable products include `hardware/metadata.xsa`, `hardware/design.bit`, `hardware/design.xsa`, `software/<app>/<app>.elf`, and a provenance manifest. Platform exports initially remain in their valid generated workspace; `status` prints exact `.xpfm` paths. Logs survive failure. Generated workspaces are disposable; consumer source/configuration remains authoritative.

Optional GUI inspection opens generated workspaces. Deliberately export GUI changes into versioned inputs to preserve them. Authored and exported BD Tcl are equally supported source artifacts.

## Later workflows

`sim` selects declared simulation sets. `boot` produces matching FSBL/BIF/Bootgen SD collateral. `targets`, `program`, `run`, `uart`, and bounded `smoke` operate on explicitly selected boards; PS/DDR initialization precedes downloading an ELF to DDR. Linux has a separately qualified backend and UART boot test; a Vitis Linux domain alone does not build an OS image. These features have separate milestones.
