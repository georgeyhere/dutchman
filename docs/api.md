# API reference

Generated from the docstrings. The {doc}`modules` page explains how these fit
together.

## `dutchman.cli`

```{eval-rst}
.. automodule:: dutchman.cli
   :members: main
```

## `dutchman.shared.projects`

```{eval-rst}
.. automodule:: dutchman.shared.projects
```

## `dutchman.shared.config` and `dutchman.shared.sources`

```{eval-rst}
.. automodule:: dutchman.shared.config
   :members: load_project, Project, Step, Hooks, BlockDesign, Platform, App

.. automodule:: dutchman.shared.sources
   :members: resolve_files, resolve_dirs
```

## `dutchman.arguments` and `dutchman.build`

```{eval-rst}
.. automodule:: dutchman.arguments
   :members: BuildCommand, parse_command

.. automodule:: dutchman.build
   :members: build
```

## `dutchman.shared.build_directory` and `dutchman.shared.results`

```{eval-rst}
.. automodule:: dutchman.shared.build_directory
   :members: inspect_workspace, workspace_writer, clean_workspace

.. automodule:: dutchman.shared.results
   :members: ResultStore, store
```

## Vendor installation and reports

```{eval-rst}
.. automodule:: dutchman.vivado.installation
   :members: resolve_executable, warn_unqualified

.. automodule:: dutchman.vivado.reports
   :members: parse_timing_summary
```

## `dutchman.vivado.build` and `dutchman.vivado.result_checks`

```{eval-rst}
.. automodule:: dutchman.vivado.build
   :members: VivadoInputs, check_inputs, run_stages

.. automodule:: dutchman.vivado.result_checks
   :members: Status, stage_status
```

## `dutchman.vivado.paths`, `dutchman.vivado.dcp` and `dutchman.vivado.ip`

```{eval-rst}
.. automodule:: dutchman.vivado.paths
   :members: VivadoPaths, required_products, new_run_id

.. automodule:: dutchman.vivado.dcp
   :members: CheckpointInput, CheckpointFacts, Provenance, check_input, checkpoint_facts, checkpoint_guard

.. automodule:: dutchman.vivado.ip
   :members: project_ip_dirs, standalone_ip_staging_dir, standalone_ip_cleanup_lines, standalone_ip_import_lines, standalone_ip_generate_lines
```

## `dutchman.vivado.generate`

```{eval-rst}
.. automodule:: dutchman.vivado.generate
   :members: generate, generate_all, generate_driver, write_scripts

.. automodule:: dutchman.vivado.stages
   :members: stages_for, previous_stage

.. automodule:: dutchman.vivado.script
   :members: StageScript
```

## Shared Tcl, file and process helpers

```{eval-rst}
.. automodule:: dutchman.shared.tcl
   :members: quote, quote_message, tcl_list

.. automodule:: dutchman.shared.files
   :members: differs, write_if_changed

.. automodule:: dutchman.shared.git
   :members: git_context

.. automodule:: dutchman.shared.process
   :members: replay_command
```

## `dutchman.vivado.run`

```{eval-rst}
.. automodule:: dutchman.vivado.run
   :members: run_vivado_session, session_progress, SessionResult
```

## `dutchman.shared.errors`

```{eval-rst}
.. automodule:: dutchman.shared.errors
```
