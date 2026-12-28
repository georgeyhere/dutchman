# Module guide

One section per module, in the order a build uses them. Each section says what
the module is for, the main functions you'd call or change, and the behaviour
that matters. The full signatures are in {doc}`api`.
Sections name modules by file; the {doc}`architecture` module map gives each
file's place in the `dutchman/` package.

## `dutchman.mk` and `dutchman.py`: the front door

`dutchman.mk` is the only interface a consumer touches. It defines the targets
(`list generate build clean help`) and turns
each into one call. `make help` prints its text without calling Python:

```make
dutchman_run = PYTHONDONTWRITEBYTECODE=1 'python' 'dutchman.py' $(1) \
	--root '<consumer root>' \
	--caller-dir '<make working folder>' \
	$(foreach p,$(DUTCHMAN_PROJECTS),--search '$(p)') \
	--project '$(PROJECT)' --default-project '$(DUTCHMAN_DEFAULT_PROJECT)' \
	[--build-dir …] [--attempt …] [--selector DCP=… ] [--dry-run]
```

`--selector` carries `START`, `STOP`, `DCP`, `XSA` and the simulation selectors, but only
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
   listing directly.
2. `build.build()` checks all selected projects before any writes. A dry
   run shows the scripts, files or hardware stages and exits.
3. Cleanup and Tcl generation check their file lists under the writer lock.
   Hardware builds recheck stage inputs and any supplied DCP.
4. `build.py` publishes the script and calls `vivado.run.run()`.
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

## Vivado modules

| Module | Responsibility |
| --- | --- |
| `generate.py` | Resolve the range, select the first input and assemble the Tcl in execution order. |
| `ops.py` | Render Vivado commands, including IP staging, block designs, hooks, checkpoint guards and reports. |
| `paths.py` | Name the workspace files and enumerate required products per stage. |
| `run.py` | Invoke Vivado, verify markers and products, preserve evidence and check local predecessors. |
| `reports.py` | Parse setup and hold slack from the timing summary. |

Only `generate.py` and `ops.py` produce Tcl. Use `quote()`, `tcl_list()` and
`quote_message()` from `shared/tcl.py` for configuration values. See
{doc}`customizing-tcl` for an example.
