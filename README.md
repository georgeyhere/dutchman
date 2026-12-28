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

Run these commands from the repository root. Adjust the Vivado path for
your installation before running the setup commands.

```sh
cat > setup.env <<'EOF'
source "/path/to/Xilinx/2026.2/Vivado/settings64.sh"
EOF
source ./setup.env               # keep setup.env out of Git
make -C examples/zybo_demo list
```

### Build the default LED demo (`blinky`)

```sh
make -C examples/zybo_demo build DRYRUN=1   # preview, changes nothing
make -C examples/zybo_demo build            # builds the blinky demo
```

The generated script is `examples/zybo_demo/build/blinky/scripts/build.tcl`.

### Build the Zynq PS and AXI GPIO demo (`ps_gpio`)

The block design uses the Digilent Zybo Z7-20 board definition. If you
haven’t already [set up the board files](examples/zybo_demo/README.md#provisioning-board-files-for-ps_gpio),
clone them once into the directory expected by the demo.

```sh
git clone https://github.com/Digilent/vivado-boards.git examples/zybo_demo/deps/vivado-boards
```

Select `ps_gpio` with `PROJECT=` on each command. The preview works without Vivado.

```sh
make -C examples/zybo_demo build PROJECT=ps_gpio DRYRUN=1
make -C examples/zybo_demo build PROJECT=ps_gpio
```

A full build writes these files under `examples/zybo_demo/build/ps_gpio/`.

| File | Contents |
| --- | --- |
| `scripts/build.tcl` | Generated Vivado recipe |
| `xsa/early.xsa` | Hardware platform exported before synthesis |
| `bit/system_wrapper.bit` | FPGA bitstream |
| `bit/ps_gpio.xsa` | Hardware platform including the bitstream |

## Build recipes

Run these examples from `examples/zybo_demo/`. They use `blinky` by default.
Add `PROJECT=ps_gpio` to each command to use the Zynq demo instead.

```sh
make generate STOP=synth          # save without launching Vivado
make build                        # run the saved range
make build START=opt STOP=route   # save and run a new range
make build START=bit              # finish from the routed checkpoint
```

Use `make clean` then `make build STOP=place` for a clean build through placement.
See [Getting started](docs/getting-started.md#build-recipes) for checkpoint
starts and recipe selection.

## Build directories

By default, Dutchman writes to `build/<project>/` beside the consumer
Makefile. Set `BUILD_DIR` to keep independent builds of the same project.
From the repository root, run

```sh
make -C examples/zybo_demo build PROJECT=ps_gpio BUILD_DIR=build/baseline
make -C examples/zybo_demo build PROJECT=ps_gpio BUILD_DIR=build/experiment
```

Relative paths start at Make’s working directory, here `examples/zybo_demo/`
because of `-C`. The builds land in `build/baseline/ps_gpio/` and
`build/experiment/ps_gpio/` under that directory. Absolute paths also work.
Use the same `BUILD_DIR` when generating, resuming, or cleaning that build.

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
