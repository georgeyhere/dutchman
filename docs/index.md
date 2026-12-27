# Dutchman

Dutchman is a headless, modular build flow for Xilinx FPGA and SoC projects.
You describe a project in one `dutchman.toml`. Python reads it, checks it, and
writes one plain Tcl script per build stage. `make hw` runs them in order in
one batch Vivado session; a single stage runs in its own fresh batch Vivado.
Either way, Dutchman checks that each stage produced what it promised.

```{mermaid}
flowchart LR
    toml["dutchman.toml"] --> py["Dutchman (Python)<br/>validate · generate · run"]
    py --> s1["project.tcl"] & s2["synth.tcl"] & s3["… bitstream.tcl"]
    s1 & s2 & s3 --> v["vivado -mode batch<br/>(one session for make hw)"]
    v --> out["build/&lt;project&gt;/<br/>checkpoints, reports, .bit, .xsa"]
```

Linux only. Vivado 2026.2 is the one qualified tool version today.

:::{note}
Phases 0 to 2 are complete. Stage scripts generate and run one at a time or in
one `make hw` session, commands preview with `DRYRUN=1`, each stage's result is
verified and recorded, and `DCP=` starts a stage from a checkpoint. Skipping
unchanged stages, `make status`, simulation and firmware builds arrive in
Phases 3 and 4. Pages here describe what the code does now, and say so when
something is planned rather than built. {doc}`usage-model` is the *proposed*
target interface, not a description of current behaviour. See {doc}`plan` for
phase status.
:::

## Where to start

- New to Dutchman: read {doc}`getting-started`, then {doc}`example`.
- Want to know how it works inside: {doc}`architecture`, then {doc}`modules`.
- Adding a Vivado release: {doc}`tool-versions` and {doc}`new-tool-version`.
- Looking up a config key: {doc}`configuration`.

```{toctree}
:maxdepth: 2
:caption: Using Dutchman

getting-started
example
configuration
usage-model
```

```{toctree}
:maxdepth: 2
:caption: How it works

architecture
modules
stages
tool-versions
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
