# Module guide

One section per module, in the order a build uses them. Each section says what
the module is for, the main functions you'd call or change, and the behaviour
that matters. The full signatures are in {doc}`api`.
Sections name modules by file; the {doc}`architecture` module map gives each
file's place in the `dutchman/` package.

## `dutchman.mk` and `dutchman.py`: the front door

`dutchman.mk` is the only interface a consumer touches. It defines the targets
(`list check tcl generate project hw synth opt place phys_opt route bit clean`,
plus the reserved `sw all status`) and turns each into one call:

```make
dutchman_run = PYTHONDONTWRITEBYTECODE=1 'python' 'dutchman.py' $(1) \
	--root '<consumer root>' \
	--caller-dir '<make working folder>' \
	$(foreach p,$(DUTCHMAN_PROJECTS),--search '$(p)') \
	--project '$(PROJECT)' --default-project '$(DUTCHMAN_DEFAULT_PROJECT)' \
	[--build-dir …] [--attempt …] [--selector DCP=… ] [--dry-run]
```

`--selector` carries `DCP`, `XSA`, `GOAL` and the simulation selectors, but only
when set on the command line or in a Makefile, so an unrelated environment
variable cannot change a build. `--attempt` is passed whenever `ATTEMPT` is
set, even from the environment, so it can be rejected with migration guidance.
`DRYRUN=1` adds `--dry-run`.

`dutchman.mk` is laid out in labelled sections: path resolution, defaults,
selectors, quoting and invocation. Policy stays in Python; Make only gathers
the request. `DUTCHMAN_DIR` is the folder holding `dutchman.mk`, and the
default `DUTCHMAN_ROOT` is the folder of the first Makefile read, which is the
consumer's. Both are made absolute. `MAKEFILE_LIST` joins entries with spaces
and entries may contain spaces, so each boundary is found by testing which run
of the text names an existing file, taken literally even with glob characters;
a relative include path with spaces resolves too. Exactly one candidate must
remain (for `dutchman.mk`, one with `dutchman.py` beside it); otherwise Make
stops with a diagnostic rather than guessing. Paths containing `|` are
unsupported and are not always diagnosed. Relative `DCP=`, `XSA=` and `DUTCHMAN_BUILD_DIR` resolve from make's
working folder (`--caller-dir`), not from the consumer root.

`dutchman.py` adds its own folder to `sys.path` and calls `cli.main()`. Nothing
needs installing.

## `cli.py`: wiring

`cli.main()` parses arguments and turns any `DutchmanError` into a one-line
`dutchman: error: …` message and exit status 2. A failed stage returns 1.

Start at `cli._run()` to follow the command through these functions.

1. `arguments.parse_command()` validates selectors, resolves paths and
   returns a `BuildCommand` with the selected projects. The CLI handles
   listing and checking directly.
2. `build.build()` checks all selected projects before any writes. A dry
   run shows the scripts, files or hardware stages and exits.
3. Cleanup and Tcl generation check their file lists under the writer lock.
   Hardware builds recheck the installation, stage inputs and any supplied DCP.
4. `vivado/build.py` passes the stages to `vivado.run.run_vivado_session()`.
   A session runs one Vivado process. A build can use several sessions.

## `shared/projects.py`: finding and picking projects

`find_configs(consumer_root, search_paths, exclude)` returns every
`dutchman.toml` under the search paths. A search path may be a plain folder, a
glob such as `prj/*`, or a `dutchman.toml` itself. A plain path that doesn't
exist is an error. Hidden folders, `build/`, `.Xil`, VCS folders and anything
under `exclude` are skipped.

`discover_projects()` reads identities and gathers manifest diagnostics.
`select_manifests()` applies `PROJECT=` before `validate_selection()` checks
the selected projects for the requested operation.

| `PROJECT` | Result |
| --- | --- |
| `all` | Every project |
| a name | That project, or an error listing the projects found |
| empty, one project found | That project |
| empty, several found, default set | The default |
| empty, several found, no default | An error asking for `PROJECT=<name>` |

## `shared/config.py`: the schema

`load_project(path)` is the only way a `dutchman.toml` becomes a `Project`. It
reads the file with `toml.load()`, then walks each table with a small helper
class, `_Table`, which:

- type-checks each value with `get()`, `string()`, `strings()` and `table()`,
  recording problems instead of stopping at the first;
- remembers which keys it has read, so `finish()` can report any key nobody
  asked for as unknown, with a "did you mean" hint from `difflib`;
- labels each problem with where it was found, such as
  `[sources] rtl: 'rtl/*.vhd' matches no files`.

`sources.resolve_files()` resolves file lists by expanding globs relative to the
config's folder, requiring each validated pattern to match a file, and checking
extensions (`.v .sv .vh .svh .vhd .vhdl` for RTL, `.xdc .tcl` for constraints,
`.xci .xcix` for IP, `.tcl` for hooks and block designs). `sources.resolve_dirs()` handles directory lists.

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

## `shared/toml.py` and `shared/errors.py`: small helpers

`toml.load()` uses `tomllib` on Python 3.11+ and falls back to `tomli` on 3.10.
Syntax errors and unreadable files become a `ConfigError`.

`shared/errors.py` defines the two exception types the user ever sees.
`DutchmanError` is any failure the user can act on, and its message is printed
as is. `ConfigError` is a `DutchmanError` that carries a source file and a
list of problems, one per line.

## `vivado/installation.py`: tool installation

`resolve_executable()` verifies that the sourced vendor installation exists
and matches the project's pinned version. `warn_unqualified()` reports
versions outside `QUALIFIED_VERSIONS`. See {doc}`tool-versions`.

## `vivado/paths.py`: the build folder

`VivadoPaths(build_root, project)` knows every path under `build/<project>/`.
Each stage has one folder (`synth/`, `opt/`, `place/`, `phys_opt/`, `route/`,
`bit/`) and one active result. A second set of results needs a second build
root, `DUTCHMAN_BUILD_DIR`. There is no attempt dimension: `ATTEMPT=` is
refused.

It also names the standalone scripts (`scripts/<stage>.tcl`), the scripts that
open a `DCP=` checkpoint (`scripts/dcp/<stage>.tcl`), and the run-specific
drivers and logs (`scripts/<run-id>/`, `logs/<run-id>/`). `new_run_id()` makes
the `<run-id>`.

`stages.previous_stage()` decides what each stage reads locally: route reads
the phys_opt checkpoint when phys_opt is enabled, otherwise the place
checkpoint.

The folder tree is drawn in {ref}`build-folder`.

## Vivado script generation

Each Vivado stage has its own template in `vivado/`.

| Module | Stage function |
| --- | --- |
| `project.py` | `stage_project()` |
| `synth.py` | `stage_synth()` |
| `opt.py` | `stage_opt()` |
| `place.py` | `stage_place()` |
| `phys_opt.py` | `stage_phys_opt()` |
| `route.py` | `stage_route()` |
| `bitstream.py` | `stage_bitstream()` |

Each function returns a `StageScript` with its text, inputs and outputs.
`vivado/script.py` provides the common header, hooks, reports and checkpoint
opening. `vivado/ip.py` provides the Tcl for workspace copies of standalone IP.

`vivado.generate.generate()` selects the stage template.
`generate_all()` renders all enabled stages in build order.
`generate_driver()` writes the Tcl text that sources the selected stages
and emits execution markers. `write_scripts()` publishes changed scripts
through `shared.files.write_if_changed()` using a temporary file and `os.replace()`.

The same config always produces the same standalone script text.
See {doc}`stages` for what each script does.

## `shared/tcl.py`: quoting

`quote(value)` returns one Tcl word whose value is exactly `str(value)`:

- plain words (letters, digits and `_ . , : / + = @ % ^ -`) stay bare, so
  scripts stay readable;
- anything else is brace-quoted, `{like this}`;
- the rare string braces can't hold (unbalanced braces, backslashes) is
  backslash-escaped;
- `True`/`False` become `true`/`false`.

`tcl_list(values)` returns `[list a b c]`. Vivado's file commands need a real
Tcl list as one argument, which a bare space-separated string isn't when a
path contains a space.

Use `quote()` or `tcl_list()` for values in new templates. Use
`quote_message()` for text interpolated inside a double-quoted Tcl message.

## Build directory, session execution and results

`build_directory.workspace_writer()` holds an exclusive project lock and
verifies the ownership marker. Under that lock, `vivado.run.begin_run()`
creates the run directories and `run_vivado_session()` prepares records and
outputs, launches Vivado and checks markers and products. Each stage gets
separate evidence even when several share one process. A failure reports the
stage, log and replay command. `vivado/reports.py` reads route timing metrics.
`vivado/console.py` shows the session's output and stage progress in the terminal.

`shared/results.py` stores the records and retained evidence. Before a standalone
stage can use a prior stage's result, `vivado.result_checks.stage_status()`
checks the record, products and provenance. For explicit `DCP=` input,
`vivado/dcp.py` validates the checkpoint and its provenance.
