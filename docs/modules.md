# Module guide

One section per module, in the order a build uses them. Each section says what
the module is for, the main functions you'd call or change, and the behaviour
that matters. The full signatures are in {doc}`api`.
Sections name modules by file; the {doc}`architecture` module map gives each
file's place in the `dutchman/` package.

## `dutchman.mk` and `dutchman.py`: the front door

`dutchman.mk` is the only interface a consumer touches. It defines the targets
(`list generate build test clean help`) and turns
each into one call. `make help` prints its text without calling Python:

```make
dutchman_run = PYTHONDONTWRITEBYTECODE=1 'python' 'dutchman.py' $(1) \
	--root '<consumer root>' \
	--caller-dir '<make working folder>' \
	$(foreach p,$(PROJECTS),--search '$(p)') \
	--project '$(PROJECT)' --default-project '$(DEFAULT_PROJECT)' \
	[--build-dir …] [--attempt …] [--selector DCP=… ] [--dry-run]
```

`--selector` carries `START`, `STOP`, `DCP`, `XSA` and the simulation selectors, but only
when set on the command line or in a Makefile, so an unrelated environment
variable cannot change a build. `--attempt` is passed whenever `ATTEMPT` is
set, even from the environment, so it can be rejected with migration guidance.
`DRYRUN=1` adds `--dry-run`.

`dutchman.mk` is laid out in labelled sections: path resolution, defaults,
selectors, quoting and invocation. Policy stays in Python; Make only gathers
the request. `dutchman_dir` is the folder holding `dutchman.mk`, and the
default `ROOT` is the folder of the first Makefile read, which is the
consumer's. Both are made absolute. `MAKEFILE_LIST` joins entries with spaces
and entries may contain spaces, so each boundary is found by testing which run
of the text names an existing file, taken literally even with glob characters;
a relative include path with spaces resolves too. Exactly one candidate must
remain (for `dutchman.mk`, one with `dutchman.py` beside it); otherwise Make
stops with a diagnostic rather than guessing. Paths containing `|` are
unsupported and are not always diagnosed. Relative `DCP=`, `XSA=` and `BUILD_DIR` resolve from make's
working folder (`--caller-dir`), not from the consumer root.

## Command flow

`dutchman.py` calls `arguments.parse_arguments()` and passes the resulting
`Arguments` to `run_command()`. A failed tool returns 1. A refused command
returns 2.

1. Discover projects and handle `list` or select the requested projects.
2. Call `build.prepare_build()` for each selection. A dry run prints the
   plan with `preview_build()`. Errors across projects are reported together.
3. Call `execute_build()` for each project. Recheck the manifest, inputs,
   existing scripts and active results under the writer lock before writing.
4. Clean the selected workspace, publish the recipe, or publish it and run
   one Vivado process.

## `shared/projects.py`: finding and picking projects

`find_configs(consumer_root, search_paths, exclude)` returns every
`dutchman.toml` under the search paths. A search path may be a plain folder, a
glob such as `prj/*`, or a `dutchman.toml` itself. A plain path that doesn't
exist is an error. Hidden folders, `build/`, `.Xil`, VCS folders and anything
under `exclude` are skipped.

`discover_projects()` reads identities and gathers manifest diagnostics.
`select_projects()` applies `PROJECT=` before checking stage dependencies.

| `PROJECT` | Result |
| --- | --- |
| `all` | Every project |
| a name | That project, or an error listing the projects found |
| empty, one project found | That project |
| empty, several found, default set | The default |
| empty, several found, no default | An error asking for `PROJECT=<name>` |

## `shared/config.py`: the schema

`read_manifest()` reads TOML. `load_config()` expands input paths for workspace
protection. Once the stage range is known, `validate_inputs()` checks the
files that those stages require. Both use `_Table`, which

- type-checks each value with `get()`, `string()`, `strings()` and `table()`,
  recording problems instead of stopping at the first;
- remembers which keys it has read, so `finish()` can report any key nobody
  asked for as unknown, with a "did you mean" hint from `difflib`;
- labels each problem with where it was found, such as
  `[sources] rtl: 'rtl/*.vhd' matches no files`.

`resolve_files()` resolves file lists by expanding globs relative to the
config's folder, requiring each validated pattern to match a file, and checking
extensions (`.v .sv .vh .svh .vhd .vhdl` for RTL, `.xdc .tcl` for constraints,
`.tcl .xci .xcix` for IP, `.tcl` for hooks and block designs). `resolve_dirs()` handles directory lists.

A few rules worth knowing:

- `[synth]` keys are mapped through `SYNTH_ARGS` to Vivado's run properties
  (`flatten_hierarchy` becomes `STEPS.SYNTH_DESIGN.ARGS.FLATTEN_HIERARCHY`).
  Synthesis runs as a project run, so it takes these properties rather than a
  `synth_design` command line.
- `enabled` is only allowed on `[phys_opt]`, which defaults to off. opt, place
  and route always run.
- A block design entry is either a path or a table with `script` and
  `format`. `format = "exported"` (the default) means a `write_bd_tcl` script,
  whose nonzero integer result means failure. `"authored"` means a
  hand-written script whose result is ignored.
- `[apps.*]` require a `[platform]` table.

If any problem was recorded, `load_project()` raises one `ConfigError` that
lists them all.

## Shared files and results

`shared/files.py` reads and atomically replaces generated text files.
`shared/results.py` loads and saves one active result per stage in
`build.json`. Each result contains the status, run ID, local predecessor
if applicable, and product sizes. See {doc}`stages` for the reuse checks.

`shared/errors.py` defines the two exception types the user ever sees.
`DutchmanError` is any failure the user can act on, and its message is printed
as is. `ConfigError` is a `DutchmanError` that carries a source file and a
list of problems, one per line.

## Vivado modules

| Module | Responsibility |
| --- | --- |
| `generate.py` | Resolve the range, select inputs and populate the Tcl template. |
| `template.tcl` | Execute the selected Vivado stages, including IP staging, block designs, hooks, checkpoint guards and reports. |
| `paths.py` | Name the workspace files and enumerate required products per stage. |
| `run.py` | Invoke Vivado, verify markers and products, update active results and check local predecessors. |
| `reports.py` | Parse setup and hold slack from the timing summary. |

`generate.py` serializes configuration values with `quote()` and `tcl_list()`
from `shared/tcl.py`. The generated script includes the complete template.
See {doc}`customizing-tcl` for an example.

## `vitis/`

- `paths.py` names the workspace, script, log, platform, BSP and ELF files.
- `generate.py` selects apps, resolves the XSA and appends the configuration
  to the template as Python literals.
- `template.py` contains the Vitis operations. It checks the XSA digest and
  platform settings before reusing a workspace. It imports sources by
  reference and removes the previous ELF before each app build.
- `run.py` launches `vitis -s`, streams the log and verifies completion
  messages and products before recording success.

## Simulation: `shared/sim.py`, `verilator/` and `xsim/`

- `shared/sim.py` owns `SimPaths`, selector parsing and validation,
  per-simulator grouping (`group_by_simulator`), standalone recipe rendering
  (`render_recipe`) and locked execution with `build.json` result recording
  (`run_recipe`).
- `verilator/` validates that no VHDL sources are selected (including during
  `DRYRUN=1`) and renders `scripts/sim_verilator.py` from `verilator/template.py`.
- `xsim/` renders `scripts/sim_xsim.py` from `xsim/template.py`, driving
  `xvlog`, `xvhdl`, `xelab` and `xsim`. Each generated script is standalone
  and contains only the commands for its own simulator.
