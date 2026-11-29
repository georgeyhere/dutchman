# Dutchman

Dutchman is a headless, modular build flow for Xilinx FPGA and SoC projects.
You describe a project in one `dutchman.toml`. Python reads it, checks it, and
writes one plain Tcl script per build stage. Each stage then runs in its own
fresh batch Vivado, and Dutchman checks that it produced what it promised.

```{mermaid}
flowchart LR
    toml["dutchman.toml"] --> py["Dutchman (Python)<br/>validate · generate · run"]
    py --> s1["project.tcl"] & s2["synth.tcl"] & s3["… bitstream.tcl"]
    s1 --> v1["vivado -mode batch"]
    s2 --> v2["vivado -mode batch"]
    s3 --> v3["vivado -mode batch"]
    v1 & v2 & v3 --> out["build/&lt;project&gt;/<br/>checkpoints, reports, .bit, .xsa"]
```

Linux only. Vivado 2025.2 is the one qualified tool version today.

:::{note}
Dutchman is at **Phase 1 (foundation)**. Stage scripts generate and run one at
a time, and `make hw` runs every stage in order. Skipping unchanged stages,
named-attempt status, firmware builds and the later modules arrive in Phases 2
to 4. Pages here describe what the code does now, and say so when something is
planned rather than built. See {doc}`plan` for phase status.
:::

## Where to start

- New to Dutchman: read {doc}`getting-started`, then {doc}`example`.
- Want to know how it works inside: {doc}`architecture`, then {doc}`modules`.
- Adding a Vivado release: {doc}`adapters` and {doc}`new-tool-version`.
- Looking up a config key: {doc}`configuration`.

```{toctree}
:maxdepth: 2
:caption: Using Dutchman

getting-started
example
configuration
```

```{toctree}
:maxdepth: 2
:caption: How it works

architecture
modules
stages
adapters
```

```{toctree}
:maxdepth: 2
:caption: Extending

new-tool-version
contributing
```

```{toctree}
:maxdepth: 1
:caption: Reference

api
plan
```
