# Dutchman

A headless, modular build flow for Xilinx FPGA and SoC projects. Python reads
a `dutchman.toml`, validates the requested inputs and writes a Tcl recipe for
Vivado, a Python recipe for Vitis, or both. Hardware builds are the default.
On Linux, Dutchman supports standalone firmware and combined builds.
Automatic hardware stage skipping, `make status` and simulation remain planned.

## Prerequisites

- Linux, GNU Make, Python 3.11+ (or 3.10 with `tomli`).
- Put `vivado` on `PATH` for hardware and `vitis` for firmware. The consumer
  selects the release. Generation, previews and tests need no Xilinx tools.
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

### Build standalone IP in RTL (`rtl_ip`)

The [standalone IP demo](examples/zybo_demo/rtl_ip/README.md) uses two
Clocking Wizards and AXI GPIO to drive the LEDs. Each IP has its own Tcl
script under `rtl_ip/ip/`. The SystemVerilog top instantiates all three
cores directly. This example needs only Vivado and the FPGA part.

```sh
make -C examples/zybo_demo build PROJECT=rtl_ip
```

The bitstream is `examples/zybo_demo/build/rtl_ip/bit/top.bit`.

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

The [PS GPIO firmware example](examples/zybo_demo/ps_gpio/sw/README.md)
uses the early XSA to build two standalone Cortex-A9 applications. One
prints a UART greeting and the other cycles the four LEDs. You can rebuild
either application independently using the same Vitis workspace.

```sh
make -C examples/zybo_demo build PROJECT=ps_gpio FLOW=all STOP=project
make -C examples/zybo_demo build PROJECT=ps_gpio FLOW=sw APP=uart_hello
```

The first command exports the early XSA and builds both applications before
synthesis. The second rebuilds only the UART app. Use `FLOW=hw` to return
to a hardware build. A plain `make build` repeats the saved selection.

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
