# Dutchman

Dutchman is a headless, modular build flow for Xilinx FPGA and SoC projects.
You describe a project in one `dutchman.toml`. Python reads it, checks it, and
writes `scripts/build.tcl` for Vivado and `scripts/build.py` for Vitis.
Run `make generate` to inspect the selected recipes or `make build` to run
them. Choose `FLOW=hw`, `FLOW=sw` or `FLOW=all`.

Linux is supported. The consumer selects tools through `PATH`. Use
`DRYRUN=1` to preview without vendor tools. Automatic hardware stage skipping
and simulation remain future work. See {doc}`roadmap`.

## Where to start

- New to Dutchman: read {doc}`getting-started`, then {doc}`example`.
- Adding custom Tcl to a build: {doc}`hooks`.
- Looking up a config key: {doc}`configuration`.
- Want to know how it works inside: {doc}`architecture`, then {doc}`modules`.
- Customising Tcl templates or adding a new tool: {doc}`customizing-tcl`,
  {doc}`new-tool-version` and {doc}`adding-a-tool`.

```{toctree}
:maxdepth: 2
:caption: Using Dutchman

getting-started
example
configuration
stages
hooks
```

```{toctree}
:maxdepth: 2
:caption: How it works

architecture
modules
tool-versions
```

```{toctree}
:maxdepth: 2
:caption: Extending

customizing-tcl
new-tool-version
adding-a-tool
contributing
```

```{toctree}
:maxdepth: 1
:caption: Reference & roadmap

api
usage-model
roadmap
```
