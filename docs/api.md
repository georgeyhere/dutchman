# API reference

Generated from the docstrings. The {doc}`modules` page explains how these fit
together.

## `dutchman.shared.projects`

```{eval-rst}
.. automodule:: dutchman.shared.projects
```

## `dutchman.shared.config`

```{eval-rst}
.. automodule:: dutchman.shared.config
   :members: load_config, validate_inputs, load_project, Project, Step, Hooks, BlockDesign, Platform, App, SimSet, resolve_files, resolve_hdl_files, resolve_dirs
```

## `dutchman.arguments` and `dutchman.build`

```{eval-rst}
.. automodule:: dutchman.arguments
   :members: Arguments, parse_arguments, validate_arguments, parse_command

.. automodule:: dutchman.build
   :members: Build, prepare_build, preview_build, generate_build, execute_build, clean_build
```

## `dutchman.shared.build_directory` and `dutchman.shared.results`

```{eval-rst}
.. automodule:: dutchman.shared.build_directory
   :members: inspect_workspace, workspace_writer, clean_workspace

.. automodule:: dutchman.shared.results
   :members: Result, load_build_state, save_build_state
```

## Vivado generation and reports

```{eval-rst}
.. automodule:: dutchman.vivado.generate
   :members: generate, resolve_stages, resolve_input, Recipe, Stage

.. automodule:: dutchman.vivado.paths
   :members: VivadoPaths, required_products, project_ip_dirs, standalone_ip_staging_dir

.. automodule:: dutchman.vivado.reports
   :members: parse_timing_summary
```

## Shared Tcl and file helpers

```{eval-rst}
.. automodule:: dutchman.shared.tcl
   :members: quote, quote_message, tcl_list

.. automodule:: dutchman.shared.files
   :members: read_text, write_if_changed, resolve_path, validate_file
```

## `dutchman.vivado.run`

```{eval-rst}
.. automodule:: dutchman.vivado.run
   :members: run, session_progress, SessionResult, stage_status
```

## `dutchman.shared.errors`

```{eval-rst}
.. automodule:: dutchman.shared.errors
```

## `dutchman.vitis`

```{eval-rst}
.. automodule:: dutchman.vitis.generate
   :members: generate, select_apps, resolve_xsa

.. automodule:: dutchman.vitis.template
   :members: build

.. automodule:: dutchman.vitis.run
   :members: run
```

## `dutchman.shared.sim`, `dutchman.verilator` and `dutchman.xsim`

```{eval-rst}
.. automodule:: dutchman.shared.sim
   :members: SimPaths, SimOptions, SelectedCase, SelectedSet, SimRecipe, parse_sim_options, select_sets, group_by_simulator, build_config, render_recipe, run_recipe

.. automodule:: dutchman.verilator.generate
   :members: generate

.. automodule:: dutchman.verilator.template
   :members: run, compile_verilator, run_case, check_verdict

.. automodule:: dutchman.xsim.generate
   :members: generate

.. automodule:: dutchman.xsim.template
   :members: run, compile_xsim, run_case, check_verdict
```
