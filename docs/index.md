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
Phases 3 and 4. Pages under **Using Dutchman** describe what the code does now.
{doc}`usage-model` is the *proposed* target interface, not a description of
current behaviour. See {doc}`roadmap` for phase status.
:::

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
