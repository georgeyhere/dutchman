# Architecture

A hardware recipe contains one standalone Tcl script and a list of the
products expected from each stage. Python resolves the stage order and
inputs in `dutchman/vivado/generate.py`. The `::dutchman::build` procedure
in `dutchman/vivado/template.tcl` runs those stages in order.

## From the XSA to applications

`build.py` selects the hardware and software recipes before taking the
project lock. It checks both again under that lock. In a combined build,
Vivado must succeed before Vitis starts. The project stage supplies
`xsa/early.xsa`. Software-only builds can take an external handoff.

The generated `scripts/build.py` contains the Vitis template and plain
configuration values. Only the running script imports the vendor API.
The shared platform and BSP have one result in `build.json`. Each
`app:<name>` result refers to that platform run. Logs go to `logs/vitis.log`.

## From Make to Vivado

1. `dutchman.mk` calls `dutchman.py`. Python selects and validates the projects.
2. `resolve_stages()` expands the inclusive bounds. A plain build reads the
   workspace’s saved selection when present. Explicit bounds replace it.
3. `generate()` fills the template with settings for the selected range.
   Hooks and block design sources remain consumer files. Config values enter
   Tcl through `shared/tcl.py`.
4. `build.py` checks every selected project before writing. A preview ends
   here. Writers take a per-project lock and repeat the checks.
5. `make generate` publishes `scripts/build.tcl` and `scripts/recipe.json`.
   `make build` also runs the script using `vivado` on the consumer’s `PATH`.
6. `run.py` marks selected stages as running in `build.json`, replaces
   the active logs and products and launches one process. Matching ordered markers,
   product checks and the exit status determine each stage’s outcome.
   A failure during routing can leave placement available for another run.

## Re-entry

A later start requires a current local predecessor or an explicit external
checkpoint. Local results retain output sizes and upstream run IDs.
An external start has no local predecessor. Dutchman checks readability and
workspace safety before launch. Vivado checks the open design’s device and
required physical state. Dutchman does not inspect external checkpoint
archives or track their provenance.

See {doc}`stages` for the hardware sequence and {doc}`modules` for the module map.
