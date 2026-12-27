# Adding a new simulator or synthesis tool

Dutchman keeps tool-independent logic under `dutchman/shared/` (manifests,
source globs, workspace locking, atomic result records and `BuildStep`
planning) and isolates each vendor or open-source tool in its own package
under `dutchman/<tool>/`.

This guide outlines how to add a new tool backend—for example, an RTL
simulator under `dutchman/icarus/` or an open-source synthesis tool under
`dutchman/yosys/`—following the same boundaries established by
`dutchman/vivado/`.

## Package layout to follow

Keep every tool's logic inside `dutchman/<tool>/` with small, single-purpose
modules mirroring `dutchman/vivado/`:

```text
dutchman/<tool>/
  __init__.py         package docstring (no eager subprocess or build imports)
  installation.py     locate and verify the executable without launching it
  paths.py            output layout under build/<project>/<tool>/
  build.py            plan() -> list[BuildStep] and execute under lock
  run.py              launch the subprocess, capture logs, verify outputs/verdict
```

Reuse the shared infrastructure instead of reimplementing it:

- **`dutchman/shared/config.py` and `sources.py`:** manifest parsing, type
  checking, unknown-key hints, and path/glob resolution.
- **`dutchman/shared/build_directory.py`:** `inspect_workspace()`,
  `workspace_writer()`, `owned_path()` and `remove_owned()`.
- **`dutchman/shared/results.py`:** `ResultStore`, `store()`, `file_identity()`
  and `record_problem()` for atomic per-run records.
- **`dutchman/shared/files.py`, `git.py`, `process.py` and `tcl.py`:** atomic
  text-file writes, consumer Git context, shell-safe replay commands and Tcl
  quoting (when a tool uses Tcl).
- **`dutchman/build.py`:** `BuildStep` for uniform `DRYRUN=1` previews and
  locked rechecks.

## Step 1: design the TOML config schema

Add the new table or keys in `dutchman/shared/config.py` using `_Table` and
`sources.resolve_files()` / `resolve_dirs()`.

For example, a simulation set for Icarus Verilog:

```toml
[sim.counter]
simulator = "iverilog"
top = "tb_counter"
rtl = ["rtl/counter.sv"]
testbench = ["sim/tb_counter.sv"]
tests = ["reset", "wrap"]
timeout_s = 30
```

Or a synthesis backend pin for Yosys:

```toml
[tools]
yosys = "0.45"
```

Keep scoped validation intact: an RTL simulation command (`operation = "sim"`)
must not require a Vivado pin, FPGA part or board repository, and a hardware
build (`operation = "hw"`) must not fail if a simulator testbench is missing.

## Step 2: implement `installation.py` and `paths.py`

In `dutchman/<tool>/installation.py`:

- Validate the tool executable cleanly (via explicit environment root or
  `shutil.which`, matching the tool's conventions) and raise `DutchmanError`
  with actionable setup guidance when unavailable.
- Keep `DRYRUN=1` previews and `make check` free of unexpected writes. If the
  tool is outside the qualified version set, emit one warning via
  `sys.stderr` rather than guessing or silently falling back to another tool.

In `dutchman/<tool>/paths.py`:

- Bind the workspace root through `canonical_root(build_root, project.name)`
  from `dutchman/shared/build_directory.py`.
- Keep outputs in their own subdirectory under `build/<project>/` (for example
  `build/<project>/sim/<set>/<test>/<simulator>/<seed>/<run-id>/` for
  simulation runs, or `build/<project>/yosys/` for synthesis) so independent
  tools never overwrite each other's checkpoints, logs or evidence.

## Step 3: implement read-only `plan()` and locked execution

In `dutchman/<tool>/build.py`:

1. **`plan(command, project, refused, new_workspace, environ) -> list[BuildStep]`**
   must be strictly read-only:
   - Never create directories, locks, scripts or subprocesses.
   - Populate `BuildStep` with `scope`, `result`, `action`, `reason`, `inputs`,
     `outputs`, `tool` and `blocked`.
   - When `refused` is non-empty, return blocked steps without reading through
     the workspace.
2. **`run.py`** executes under `workspace_writer()` held by `dutchman/build.py`:
   - Verify every output path with `owned_path(ws, path)` and check
     `record_problem()` before modifying anything.
   - Start a `ResultStore` run record, remove stale outputs for that step,
     invoke the tool with `subprocess.run(..., stdin=subprocess.DEVNULL)`, and
     record a `SUCCESS` or `FAILED` terminal state.
   - For simulators, require clean compile/elaboration, exit status 0, an
     explicit pass verdict from this run, and no timeout; print the seed, log
     path and shell-safe replay command on failure.
   - For synthesis tools, verify every declared output (such as netlist JSON /
     EDIF and reports) is a nonempty regular file before marking `SUCCESS`.

## Step 4: wire top-level CLI, dispatch and `dutchman.mk`

1. **`dutchman/arguments.py`:** register the command, check `GOAL` and any
   selectors in `_check_applicability()`, and move the command out of `LATER`
   once implemented.
2. **`dutchman/cli.py`:** include the new tool in `_selected_tools()` so
   `make check` and unqualified-version warnings cover it automatically.
3. **`dutchman/build.py`:** route `plan_project()` and `execute_build()` to
   `dutchman.<tool>.build` based on `command.target` (keeping `workspace_writer`
   and `_recheck()` at the boundary so the plan is always revalidated under
   lock).
4. **`dutchman.mk`:** add the Make target to `DUTCHMAN_TARGETS` **only when
   the backend is implemented**. Do not add placeholder targets ahead of time,
   because they would override existing recipes in consumer Makefiles.

## Step 5: test without installing the external tool

Follow the same tool-free testing contract used for Vivado:

- Create a throwaway shell script standing in for the tool executable in your
  unit tests (`tests/test_<tool>.py`).
- Test **both success and refusal**:
  - `DRYRUN=1` creates no directories, locks, `__pycache__` or subprocesses
    and exits nonzero when blocked.
  - Missing tool, unsupported model/input, nonzero exit, timeout and missing
    declared outputs/verdicts all fail loudly and record `FAILED`.
  - Workspace safety checks (unowned folder, symlink escape, source overlap,
    held lock) block execution before any write.
- Run the full suite and strict docs build:

  ```sh
  python3 -m unittest discover -s tests -t tests
  sphinx-build -W -b html docs docs/_build/html
  ```

- Update {doc}`architecture`, {doc}`modules`, {doc}`api`, {doc}`configuration`
  and {doc}`roadmap` once the backend is qualified on real tool binaries.
