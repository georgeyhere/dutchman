# API reference

Generated from the docstrings. The {doc}`modules` page explains how these fit
together.

## `dutchman_core.execution.cli`

```{eval-rst}
.. automodule:: dutchman_core.execution.cli
   :members: main
```

## `dutchman_core.configuration.discovery`

```{eval-rst}
.. automodule:: dutchman_core.configuration.discovery
```

## `dutchman_core.configuration.config`

```{eval-rst}
.. automodule:: dutchman_core.configuration.config
   :members: load_project, Project, Step, Hooks, BlockDesign, Platform, App
```

## `dutchman_core.execution.request` and `dutchman_core.execution.ops`

```{eval-rst}
.. automodule:: dutchman_core.execution.request
   :members: Request, decode_request

.. automodule:: dutchman_core.execution.ops
   :members: Op, resolve_ops, resolve_project_ops, display_ops
```

## `dutchman_core.adapters`

```{eval-rst}
.. automodule:: dutchman_core.adapters
   :members: adapter_for, resolve_executable

.. autoclass:: dutchman_core.adapters.base.ToolAdapter
   :members:

.. autoclass:: dutchman_core.adapters.v2026_2.Adapter2026_2
   :members:
```

## `dutchman_core.artifacts.layout`

```{eval-rst}
.. automodule:: dutchman_core.artifacts.layout
   :members: Layout
```

## `dutchman_core.vivado.generate`

```{eval-rst}
.. automodule:: dutchman_core.vivado.generate
   :members: StageScript, generate, generate_all, generate_driver, stages_for, write_scripts,
             stage_project, stage_synth, stage_checkpoint_step, stage_bitstream
```

## `dutchman_core.vivado.tcl`

```{eval-rst}
.. automodule:: dutchman_core.vivado.tcl
```

## `dutchman_core.execution.runner`

```{eval-rst}
.. automodule:: dutchman_core.execution.runner
   :members: run_vivado_session, session_progress, replay_command, SessionResult
```

## `dutchman_core.errors`

```{eval-rst}
.. automodule:: dutchman_core.errors
```
