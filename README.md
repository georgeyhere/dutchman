# Dutchman

A headless, modular build flow for Xilinx FPGA and SoC projects. Python reads
a `dutchman.toml`, validates it and writes one plain Tcl script for the selected stages,
then runs it in batch Vivado.

**Scope (Phase 2):** hardware builds only, from project creation to
bitstream, with each stage's result verified and recorded. Incremental reuse,
`make status`, simulation and firmware are future work. Linux only.

## Prerequisites

- Linux, GNU Make, Python 3.11+ (or 3.10 with `tomli`).
- For execution, put `vivado` on `PATH`. The consumer selects the release.
  Listing, generating Tcl, previews and the tests need no Xilinx tools.
- For the `ps_gpio` demo, the
  [Digilent board files](https://github.com/Digilent/vivado-boards).

## Quick start

From a checkout of this repository, with Vivado 2026.2 installed:

```sh
cat > setup.env <<'EOF'
source "/path/to/Xilinx/2026.2/Vivado/settings64.sh"
EOF
source ./setup.env               # keep setup.env out of Git
make -C examples/zybo_demo list
make -C examples/zybo_demo build DRYRUN=1   # preview, changes nothing
make -C examples/zybo_demo build            # builds the blinky demo
```

The generated script is `examples/zybo_demo/build/blinky/scripts/build.tcl`.

## Build recipes

```sh
make generate STOP=synth          # save without launching Vivado
make build                        # run the saved range
make build START=opt STOP=route   # save and run a new range
make build START=bit              # finish from the routed checkpoint
```

Use `make clean` then `make build STOP=place` for a clean build through placement.
For independent builds, pass a different `DUTCHMAN_BUILD_DIR` to each.
See [Getting started](docs/getting-started.md#build-recipes) for checkpoint
starts and recipe selection.

## Documentation

- [Zybo demo README](examples/zybo_demo/README.md): the two demos, board file
  setup and how to run them.
- [Documentation](docs/index.md): getting started, configuration, stages,
  architecture and how to add a tool version. It builds with Sphinx for Read
  the Docs: `pip install -r docs/requirements.txt && sphinx-build docs
  docs/_build/html`.

## Tests

```sh
python3 -m unittest discover -s tests -t tests
```

Install Tcl (`tclsh`) as well to run the Tcl quoting and script checks
against a real Tcl interpreter; without it those checks skip.
