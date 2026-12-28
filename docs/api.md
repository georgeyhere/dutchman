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

## Vivado generation and reports

```{eval-rst}
.. automodule:: dutchman.vivado.generate
   :members: generate, resolve_stages, resolve_input, Recipe, Stage

.. automodule:: dutchman.vivado.ops
   :members:

.. automodule:: dutchman.vivado.paths
   :members: VivadoPaths, required_products

.. automodule:: dutchman.vivado.reports
   :members: parse_timing_summary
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
   :members: run, session_progress, SessionResult, stage_status
```

## `dutchman.shared.errors`

```{eval-rst}
.. automodule:: dutchman.shared.errors
```
