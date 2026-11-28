# Dutchman

Headless AMD/Xilinx SoC builds with one `build.sh` entry point, readable generated Tcl, and disposable labeled workspaces. Python owns configuration, resolution, planning, native execution, and validated publication.

The Phase 1 vertical slice creates/reuses Vivado projects and block designs, packages reusable source IP, and exports XSAs **without bitstream**. It also provides offline generation, input/context inspection, plans/status, explicit local component overrides, and owned cleanup. Hardware implementation/bitstream, Vitis firmware, deployment, and Linux remain later phases.

The qualified initial tool is Linux + Vivado **2025.2 SW Build 6299465**, targeting Zybo Z7-20 (`xc7z020clg400-1`). See [qualification evidence](docs/evidence/phase-1/qualification.md) and the [support matrix](docs/evidence/phase-1/support-matrix.md) for tested behavior and boundaries.

## Provision the host

Use Python 3.10+; the initial qualification uses 3.10.12. Provisioning is explicit and may access the package index:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
```

Normal commands never install packages, fetch repositories, or update dependency versions. `DUTCHMAN_PYTHON` can select another provisioned interpreter with Dutchman installed. Host and vendor Python environments remain separate.

Select Vivado through PATH, `DUTCHMAN_VIVADO`, or an ignored `.dutchman.local.toml` in the consumer:

```toml
[tools.vivado]
executable = "/path/to/Vivado/bin/vivado"
# Optional child-only settings activation:
settings = "/path/to/Vivado/settings64.sh"
```

Machine-specific paths stay in local configuration. No shell sourcing is required before every build.

## Build the reference consumer

Provision its board dependency explicitly at the qualified revision:

```sh
git clone https://github.com/Digilent/vivado-boards.git examples/zybo-z7-20-minimal/deps/vivado-boards
git -C examples/zybo-z7-20-minimal/deps/vivado-boards checkout --detach 36f34ab687b7fa9c778b779d027f3bce63b3ace9
```

Put local tool configuration in `examples/zybo-z7-20-minimal/.dutchman.local.toml`, or supply `DUTCHMAN_VIVADO` in the environment. The reference wrapper selects its consumer root independently of caller cwd:

```sh
examples/zybo-z7-20-minimal/build.sh list
examples/zybo-z7-20-minimal/build.sh doctor
examples/zybo-z7-20-minimal/build.sh build --project zybo_minimal --label dev --target xsa
examples/zybo-z7-20-minimal/build.sh build --label dev
```

The design has PS7/DDR, UART1, and four AXI GPIO LEDs. Its pinned board preset contains four DDR-skew critical warnings; the manifests preserve the vendor values with explicit, narrowly identified waivers. Physical DDR and board behavior have not been qualified by project/XSA tests.

To package and instantiate the authored IP fixture:

```sh
examples/zybo-z7-20-minimal/build.sh build --project zybo_ip_reuse --label ip-dev --target xsa
```

Source and manifest edits automatically refresh resolution/generation. Unchanged builds validate the native project and reuse valid products. The XSA is published at `<consumer>/build/<label>/artifacts/hardware/xsa/no-bitstream/design.xsa`, with producing receipts and quality evidence. `--include-bitstream=1` fails as unsupported until Phase 2.

## Inspect and clean

```sh
examples/zybo-z7-20-minimal/build.sh generate --project zybo_minimal --label review --target xsa
examples/zybo-z7-20-minimal/build.sh inspect --label review --kind resolved --json
examples/zybo-z7-20-minimal/build.sh inspect --label review --kind context --operation project --json
examples/zybo-z7-20-minimal/build.sh plan --label review --json
examples/zybo-z7-20-minimal/build.sh status --label dev --json
examples/zybo-z7-20-minimal/build.sh clean --label review
```

Offline generation is optional. Plan/status/inspect do not start vendor tools or mutate workspaces. Generated scripts, contexts, native observations, attempt logs, and receipts remain available for diagnosis. Stable locks live outside disposable label directories; competing or unreconciled orphan writers block mutation.

## Use as a submodule

A consumer owns named project manifests and reusable RTL/IP components. Each project defines one hardware image plus associated software declarations. Dutchman structurally validates software relationships during hardware requests; Vitis execution comes later.

Pin Dutchman under any consumer-chosen path and provide one forwarding `build.sh`. It resolves the consumer directory and executes the submodule launcher with `--consumer-root`. The only integration-specific code is the chosen submodule path; no build policy belongs in the wrapper. See the [usage model](docs/usage-model.md) and runnable reference wrapper. Explicit manifest paths are accepted by `--project` for other source layouts.

## Test and develop

```sh
.venv/bin/python -m pytest -q
DUTCHMAN_NATIVE=1 .venv/bin/python -m pytest -v tests/integration
```

Native tests require explicitly provisioned Vivado/board dependencies. `DUTCHMAN_NATIVE_BOARD_REPO` can select the existing pinned board checkout. The optional aimbot equivalence test uses `DUTCHMAN_AIMBOT_ROOT` or an adjacent checkout; all generated state stays in a separate snapshot. Skipped tests do not establish native support.

[Phase 1](docs/phase-1.md) gives module/script/record responsibilities and acceptance slices. [The plan](docs/plan.md) owns task status. [Requirements](docs/requirements.md), [spec](docs/spec.md), [project/component model](docs/project-model.md), [generated-script contract](docs/generated-tcl.md), and [driver requirements](docs/drivers.md) describe the broader architecture. The older [manifest specimen](examples/zybo-z7-20/dutchman.toml) still contains placeholder inputs.

Project memory is bound by `.llmwiki.json` to `dutchman` in the separate datashard repository. Memory and AI services are not build dependencies.
