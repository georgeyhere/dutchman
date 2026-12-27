# Dutchman

A headless, modular build flow for Xilinx FPGA and SoC projects. Python reads
a `dutchman.toml`, validates it and writes one plain Tcl script per stage,
then runs them in batch Vivado.

**Scope (Phase 2):** hardware builds only, from project creation to
bitstream, with each stage's result verified and recorded. Incremental reuse,
`make status`, simulation and firmware are future work. Linux only; Vivado
2026.2 is the qualified release.

## Prerequisites

- Linux, GNU Make, Python 3.11+ (or 3.10 with `tomli`).
- A sourced Vivado installation matching the version in `[tools]` for hardware
  builds and hardware previews. Other releases such as 2025.1 trigger a
  warning and can run if the installed version matches the project.
  A `DRYRUN=1` preview checks the installation without launching
  Vivado. Listing projects, generating Tcl and running the tests need no
  Xilinx tools.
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
make -C examples/zybo_demo check GOAL=hw
make -C examples/zybo_demo hw DRYRUN=1   # preview, changes nothing
make -C examples/zybo_demo hw            # builds the blinky demo
```

Results appear under `examples/zybo_demo/build/blinky/`.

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
