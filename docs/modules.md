# Module guide

One section per module, in the order a build uses them. Each section says what
the module is for, the main functions you'd call or change, and the behaviour
that matters. The full signatures are in {doc}`api`.
Sections name modules by file; the {doc}`architecture` module map gives each
file's place in the `dutchman_core/` package.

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
selectors, quoting and dispatch. Policy stays in Python; Make only gathers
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

Start at `cli._run()` and follow the request through these functions.

1. `request.decode_request()` validates command selectors, resolves paths
   and selects projects. The CLI handles listing and checking directly.
2. `ops.resolve_ops()` collects the ordered `Op` records returned by
   `resolve_project_ops()`. Each describes an action, its inputs, outputs,
   reason and blockers. Dry runs call `display_ops()` and stop.
3. `cli.dispatch()` selects cleanup, generation or hardware execution.
   Writers recheck the selected project's ops under its workspace lock.
4. `runner.run_vivado_session()` runs one Vivado process for the selected
   stage scripts. A build can require more than one such process.
## `discovery.py`: finding and picking projects

`find_configs(consumer_root, search_paths, exclude)` returns every
`dutchman.toml` under the search paths. A search path may be a plain folder, a
glob such as `prj/*`, or a `dutchman.toml` itself. A plain path that doesn't
exist is an error. Hidden folders, `build/`, `.Xil`, VCS folders and anything
under `exclude` are skipped.

`load_projects()` loads each one and collects all `ConfigError`s, plus
duplicate project names, into a single `DutchmanError`.

`select(projects, requested, default)` implements `PROJECT=`:

| `PROJECT` | Result |
| --- | --- |
| `all` | Every project |
| a name | That project, or an error listing the projects found |
| empty, one project found | That project |
| empty, several found, default set | The default |
| empty, several found, no default | An error asking for `PROJECT=<name>` |

## `config.py`: the schema

`load_project(path)` is the only way a `dutchman.toml` becomes a `Project`. It
reads the file with `toml.load()`, then walks each table with a small helper
class, `_Table`, which:

- type-checks each value with `get()`, `string()`, `strings()` and `table()`,
  recording problems instead of stopping at the first;
- remembers which keys it has read, so `finish()` can report any key nobody
  asked for as unknown, with a "did you mean" hint from `difflib`;
- labels each problem with where it was found, such as
  `[sources] rtl: 'rtl/*.vhd' matches no files`.

File lists go through `_resolve_files()`, which expands globs relative to the
config's folder, requires every pattern to match at least one file, and checks
extensions (`.v .sv .vh .svh .vhd .vhdl` for RTL, `.xdc .tcl` for constraints,
`.xci .xcix` for IP, `.tcl` for hooks and block designs). Folder lists go
through `_resolve_dirs()`.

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

## `toml.py` and `errors.py`: small helpers

`toml.load()` uses `tomllib` on Python 3.11+ and falls back to `tomli` on 3.10.
Syntax errors and unreadable files become a `ConfigError`.

`errors.py` defines the two exception types the user ever sees.
`DutchmanError` is any failure the user can act on, and its message is printed
as is. `ConfigError` is a `DutchmanError` that carries a source file and a
list of problems, one per line.

## `adapters/`: version-specific behaviour

Covered in full in {doc}`adapters`. In short: `adapter_for(version)` returns
the `ToolAdapter` for a qualified version or fails, and
`resolve_executable()` finds the tool binary using the adapter's install
layout.

## `layout.py`: the build folder

`Layout(build_root, project)` knows every path under `build/<project>/`.
Each stage has one folder (`synth/`, `opt/`, `place/`, `phys_opt/`, `route/`,
`bit/`) and one active result. A second set of results needs a second build
root, `DUTCHMAN_BUILD_DIR`. There is no attempt dimension: `ATTEMPT=` is
refused.

It also names the standalone scripts (`scripts/<stage>.tcl`), the scripts that
open a `DCP=` checkpoint (`scripts/dcp/<stage>.tcl`), and the run-specific
drivers and logs (`scripts/<run-id>/`, `logs/<run-id>/`). `new_run_id()` makes
the `<run-id>`.

`routed_input()` decides what route reads: the phys_opt checkpoint when
phys_opt is enabled, otherwise the place checkpoint.

The folder tree is drawn in {ref}`build-folder`.

## `generate.py`: templates

There is one template function per kind of stage:

| Function | Stage |
| --- | --- |
| `stage_project()` | `project` |
| `stage_synth()` | `synth` |
| `stage_checkpoint_step(layout, stage)` | `opt`, `place`, `phys_opt`, `route` |
| `stage_bitstream()` | `bitstream` |

Each one builds a `_Script`, a list of lines that starts with the standard
header and `set_param general.maxThreads`, and returns the script with its
inputs and outputs. `generate(layout, stage)` wraps the result in a
`StageScript`. `generate_all()` does every enabled stage, and `stages_for()`
returns them in order, leaving out phys_opt unless it is enabled.

`_Script` has helpers for the repeated parts: `hooks()` writes a
`source <file>` per hook file at a hook point, or a comment saying none are
declared; `reports()` writes the `report_*` commands.

`write_scripts()` writes each script through a temporary file and
`os.replace()`, and skips any file whose text is unchanged.

The same config always produces the same text. The tests rely on that, and so
will stage skipping in Phase 3.

What each stage's script contains is described in {doc}`stages`.

## `tcl.py`: quoting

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

Every value from the config reaches Tcl through one of these two functions.
That's a rule, not a convention: if you add a template, use them.
`generate._tcl_msg()` is the one other escape, for text inside a
double-quoted error message.

## `runner.py` and `workspace.py`

`workspace_writer()` holds an exclusive project lock. Within it, `begin_run()`
creates the run directories. `run_vivado_session()` verifies ownership,
prepares records and outputs for the selected stages, launches Vivado and
checks stage markers and required products. Each stage gets separate
evidence even when several share a process. A failure reports the stage,
log and replay command.
