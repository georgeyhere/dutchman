# Module guide

One section per module, in the order a build uses them. Each section says what
the module is for, the main functions you'd call or change, and the behaviour
that matters. The full signatures are in {doc}`api`.

## `dutchman.mk` and `dutchman.py`: the front door

`dutchman.mk` is the only interface a consumer touches. It defines the targets
(`list generate project hw synth opt place phys_opt route bit clean`, plus the
reserved `sw all status`) and turns each into one call:

```make
dutchman_run = "$(DUTCHMAN_PYTHON)" "$(DUTCHMAN_DIR)/dutchman.py" $(1) \
	--root "$(DUTCHMAN_ROOT)" \
	$(foreach p,$(DUTCHMAN_PROJECTS),--search "$(p)") \
	--project "$(PROJECT)" --attempt "$(ATTEMPT)" \
	--default-project "$(DUTCHMAN_DEFAULT_PROJECT)" \
	$(if $(DUTCHMAN_BUILD_DIR),--build-dir "$(abspath $(DUTCHMAN_BUILD_DIR))")
```

`DUTCHMAN_DIR` is the folder holding `dutchman.mk`, and `DUTCHMAN_ROOT` is the
folder of the first Makefile read, which is the consumer's. Both are made
absolute, so the build doesn't depend on where you ran `make` from.

`dutchman.py` adds its own folder to `sys.path` and calls `cli.main()`. Nothing
needs installing.

## `cli.py`: wiring

`cli.main()` parses arguments and turns any `DutchmanError` into a one-line
`dutchman: error: …` message and exit status 2. A failed stage returns 1.

`_run()` is the whole program in one function, and it's worth reading first.
It:

1. rejects reserved commands (`sw`, `all`, `status`) with the phase that
   brings them, and unknown commands with the list of known ones;
2. loads every project with `discovery.load_projects()`, excluding the
   Dutchman checkout and the build folder from the search;
3. answers `list` straight away;
4. selects projects, and checks each project's tool version with
   `adapters.adapter_for()`;
5. handles `clean` and `generate`, which need no tools;
6. for stage commands and `hw`: resolves the `vivado` executable, takes the
   project lock, writes all scripts, then runs them through
   `runner.run_stage()`. A stage command runs its one script. `hw` runs
   `hw.tcl` (from `generate.generate_hw()`) as one script, or with
   `hw_session = "per_stage"` each stage script in turn, stopping at the first
   failure.

`STAGE_TARGETS` maps Make target names to stage names. The only difference is
`bit`, which runs the `bitstream` stage.

`_clean()` removes everything in `build/<project>/` except the `.lock` file,
and does it while holding the lock, so it can't pull files out from under a
running build.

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

`local.py` reuses `_Table` for `.dutchman.local.toml`, so the machine file gets
the same unknown-key and type checks.

## `toml.py` and `errors.py`: small helpers

`toml.load()` uses `tomllib` on Python 3.11+ and falls back to `tomli` on 3.10.
Syntax errors and unreadable files become a `ConfigError`.

`errors.py` defines the two exception types the user ever sees.
`DutchmanError` is any failure the user can act on, and its message is printed
as is. `ConfigError` is a `DutchmanError` that carries a source file and a
list of problems, one per line.

## `local.py`: machine settings

`load_local(consumer_root)` reads the optional `.dutchman.local.toml` into a
`LocalSettings`. Its two methods answer the adapter's questions, with
environment variables taking priority:

- `explicit(tool, version)` returns an explicit executable path from
  `DUTCHMAN_<TOOL>_<VERSION>` (for example `DUTCHMAN_VIVADO_2026_2`) or from
  `[tools.<tool>]` in the file.
- `root()` returns the install root from `DUTCHMAN_XILINX_ROOT` or
  `[tools] install_root`.

Each answer comes with where it came from, so error messages can say which
setting pointed at the wrong place.

## `adapters/`: version-specific behaviour

Covered in full in {doc}`adapters`. In short: `adapter_for(version)` returns
the `ToolAdapter` for a qualified version or fails, and
`resolve_executable()` finds the tool binary using the adapter's install
layout.

## `layout.py`: the build folder

`Layout(build_root, project, attempt)` knows every path under
`build/<project>/`. Stages fall into two groups:

- `SHARED_STAGES`: `project`, `synth`, `opt`. One copy per project.
- `ATTEMPT_STAGES`: `place`, `phys_opt`, `route`, `bitstream`. One copy per
  attempt, under `attempts/<attempt>/`.

This split is what makes `ATTEMPT=` work. You can try a different place
directive under `ATTEMPT=explore` and keep the default attempt's results
beside it, both reading the same opt checkpoint.

`routed_input()` decides what route reads: the phys_opt checkpoint when
phys_opt is enabled, otherwise the place checkpoint.

`check_attempt()` limits attempt names to letters, digits, `.`, `_` and `-`,
starting with a letter or digit, since they become folder names.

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

## `runner.py`: running a stage

`run_stage(script, layout, vivado, adapter)` runs one `StageScript`, which is
one stage or the chained `hw.tcl` (whose outputs are every stage's outputs):

1. Deletes the stage's declared outputs, after checking each is inside the
   build folder. A failed run can never leave an older result looking
   current.
2. Builds the command line with `adapter.vivado_batch_command()` and the
   environment with `adapter.child_environment()`.
3. Runs Vivado from the log folder, with stdin closed and the console output
   saved to `<log>.stdout`. Vivado's own log goes to `<log>`.
4. Checks every declared output exists. The result is `ok` only with exit
   status 0 and nothing missing. Vivado sometimes exits 0 after a failure, so
   the output check matters.
5. On failure, prints why, the log path, and a `rerun:` line you can paste.
   For `hw.tcl` it also prints the stage that was running, which
   `failed_stage(log)` reads from the `DUTCHMAN: <stage> starting` and
   `finished` markers.

`ProjectLock` is a context manager around an exclusive, non-blocking `flock`
on `build/<project>/.lock`. A second build of the same project fails at once
with a clear message. The kernel releases the lock if the process dies, so a
crashed build never leaves a stale lock behind.
