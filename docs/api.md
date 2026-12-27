# API reference

Generated from the docstrings. The {doc}`modules` page explains how these fit
together.

## `dutchman_core.cli`

```{eval-rst}
.. automodule:: dutchman_core.cli
   :members: main
```

## `dutchman_core.shared.projects`

```{eval-rst}
.. automodule:: dutchman_core.shared.projects
```

## `dutchman_core.shared.config`

```{eval-rst}
.. automodule:: dutchman_core.shared.config
   :members: load_project, Project, Step, Hooks, BlockDesign, Platform, App
```

## `dutchman_core.arguments` and `dutchman_core.build`

```{eval-rst}
.. automodule:: dutchman_core.arguments
   :members: BuildCommand, parse_command

.. automodule:: dutchman_core.build
   :members: plan_build, plan_project, show_plan, execute_build

.. automodule:: dutchman_core.shared.build_steps
   :members: BuildStep
```

## `dutchman_core.shared.build_directory` and `dutchman_core.shared.results`

```{eval-rst}
.. automodule:: dutchman_core.shared.build_directory
   :members: inspect_workspace, workspace_writer, clean_workspace

.. automodule:: dutchman_core.shared.results
   :members: ResultStore, store
```

## Vendor installation and reports

```{eval-rst}
.. automodule:: dutchman_core.vivado.installation
   :members: resolve_executable, warn_unqualified

.. automodule:: dutchman_core.vivado.reports
   :members: parse_timing_summary
```

## `dutchman_core.vivado.build` and `dutchman_core.vivado.result_checks`

```{eval-rst}
.. automodule:: dutchman_core.vivado.build
   :members: plan, write_tcl, run_stages

.. automodule:: dutchman_core.vivado.result_checks
   :members: Status, stage_status
```

## `dutchman_core.vivado.paths`

```{eval-rst}
.. automodule:: dutchman_core.vivado.paths
   :members: VivadoPaths
```

## `dutchman_core.vivado.generate`

```{eval-rst}
.. automodule:: dutchman_core.vivado.generate
   :members: generate, generate_all, generate_driver, write_scripts

.. automodule:: dutchman_core.vivado.stages
   :members: stages_for, previous_stage

.. automodule:: dutchman_core.vivado.script
   :members: StageScript
```

## `dutchman_core.vivado.tcl`

```{eval-rst}
.. automodule:: dutchman_core.vivado.tcl
```

## `dutchman_core.vivado.run`

```{eval-rst}
.. automodule:: dutchman_core.vivado.run
   :members: run_vivado_session, session_progress, replay_command, SessionResult
```

## `dutchman_core.shared.errors`

```{eval-rst}
.. automodule:: dutchman_core.shared.errors
```
