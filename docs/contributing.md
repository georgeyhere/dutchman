# Working on Dutchman

## Ground rules

These come from `AGENTS.md` and the {doc}`architecture` page:

- Python owns config, selection, generation and running. Tcl only runs what
  Python wrote.
- Each stage is one plain, readable Tcl file. No shared proc library.
- Config values reach Tcl only through `dutchman/shared/tcl.py`.
- Keep Vivado behaviour in the responsible module under `dutchman/vivado/`.
- Generic build logic lives here; design logic lives in the consumer.
- No machine paths, install paths or generated workspaces in version control.
- Update the roadmap ({doc}`roadmap` and `docs/plan.md`) as phases advance.

## Python conventions

Write the main path so a maintainer can follow a command from input to result.
Use a small function for each distinct responsibility. For example, a
manifest reader can delegate each TOML section to a named reader while
collecting validation errors in one place. Keep the order of checks, locks,
writes and cleanup visible in the calling function.

- Use descriptive names such as `stage_script`, `project_steps` and
  `predecessor`. Short loop variables are fine when the meaning is local.
- Annotate parameters and return values on new or substantially changed
  public functions. Use existing domain types for requests and results.
- Start each module with a short docstring explaining its responsibility.
  Document side effects and failure behavior at public boundaries. Use
  comments for vendor quirks, ordering constraints and safety invariants.
- Keep the runtime free of development dependencies. Prefer existing
  helpers and direct control flow. Add abstractions when they remove
  repeated behavior or isolate a real variation between tools.
- Test both success and refusal. For a preview, assert that no subprocess
  starts and no workspace files change. For execution, preserve checks
  under lock even when the same inputs were checked before taking the lock.

### Vocabulary

- **Parse** a `BuildCommand` with `arguments.parse_command()`.
- **Validate** inputs for every selected project before writing. A preview
  must use the same checks and stop before acquiring a lock.
- **Run** the selected command with `build.build()`. Recheck files and
  hardware inputs under the project lock before writing.
- **Stage** means one build operation, such as placement or routing.
- **Vivado session** means one Vivado process. It can execute several stage
  scripts in sequence. A **run** can span several sessions, for example
  when `hw_session = "per_stage"`. Explicit stage commands start a fresh
  process. Keep stage results separate even in a shared process.

### Formatting and lint

Use Ruff with the root `ruff.toml` and a 100-column target. Preserve
readable Tcl strings when wrapping would obscure the generated command.
Install Ruff in a development environment and run from the repository root.

```sh
python3 -m pip install ruff==0.17.8
ruff check dutchman.py dutchman tests tools
ruff format --check path/to/new_file.py
```

Format new files with `ruff format`. For existing files, format the edited
region in your editor or use `ruff format --range START-END file.py` with
line numbers. Review the diff and keep unrelated reformatting separate.
Run the tool-free suite below after changes.

## Adding a config key

1. Read it in `config.load_project()` with the matching `_Table` method, so it
   gets type checking and unknown-key detection for free. If the table passes
   an explicit list to `finish()`, add the key there.
2. Add the field to the right dataclass.
3. Use it in the matching stage template in `vivado/`, always through `quote()` or
   `tcl_list()`.
4. Add tests: one for a valid value, one for an invalid one.
5. Document it in {doc}`configuration`.

## Adding or changing a stage template

Keep the script readable top to bottom: the Vivado commands written out, a
short comment where the reason isn't obvious, and hook points marked even when
empty. Declare every file the stage must produce in its outputs, since the
runner uses them to decide success.

(testing-without-vivado)=
## Testing without Vivado

```sh
python3 -m unittest discover -s tests -t tests
```

The suite needs no Xilinx tools:

| File | Covers |
| --- | --- |
| `test_config.py` | Schema, scoped validation, glob expansion, error reporting |
| `test_discovery.py` | Search paths, exclusions, `PROJECT=` selection |
| `test_requests.py` | Command parsing, selectors, `ATTEMPT=` refusal, `DRYRUN=1` |
| `test_ops.py` | Read-only planning (`BuildStep` actions, reasons and blockers) |
| `test_workspace_guard.py`, `test_workspace_safety.py` | Ownership markers, `flock` locking, symlink escapes, source overlap, guarded `clean` |
| `test_checkpoints.py` | `DCP=` validation, offline metadata, native guards and TOCTOU rechecks |
| `test_results.py` | Atomic result history, corruption/schema refusal, provenance fields |
| `test_tcl.py` | Quoting, with a round trip through real `tclsh` when installed |
| `test_generate.py` | Script content, banners, determinism, hooks, `fake_vivado.tcl`, reference Tcl |
| `test_project_replay.py` | Standalone `.xci`/`.xcix` staging/import isolation and BD replay |
| `test_runner.py` | Session execution with fake `vivado`, stage markers, timing summary, CLI and Make targets |
| `test_tools.py` | Installation validation, version warnings, timing report parsing, `setup.env` |
| `test_make_bootstrap.py`, `test_consumer_commands.py`, `test_example_makefile.py` | GNU Make bootstrap under spaces/apostrophes, consumer command contracts |
| `test_no_bytecode.py` | Preview runs write no `__pycache__` beside Dutchman sources |

`tests/fake_vivado.tcl` stands in for Vivado under plain `tclsh`. It defines
every Vivado command the templates use as a proc that prints its arguments, so
tests can check exactly what a script would ask Vivado to do, and that paths
with spaces and brackets reach each command intact. Tests that need it skip
when `tclsh` isn't installed.

`test_runner.py` writes a small shell script called `vivado` that writes its
log, touches the files named in `FAKE_TOUCH` and exits with `FAKE_RC`, so the
success, failure and missing-output paths can all be tested.

Some tests use the example projects. `make list` discovers both demos without
requiring board files; `test_checked_in_reference_tcl_is_current` skips unless
the Digilent board files are present in `examples/zybo_demo/deps/vivado-boards`.

## Building these docs

```sh
pip install -r docs/requirements.txt
sphinx-build -W -b html docs docs/_build/html
```

Read the Docs builds the same way, from `.readthedocs.yaml` at the repository
root, with warnings treated as errors. Pages are Markdown, read by
[MyST](https://myst-parser.readthedocs.io/). Diagrams are
[Mermaid](https://mermaid.js.org/) blocks. The {doc}`api` page is generated
from the docstrings.
