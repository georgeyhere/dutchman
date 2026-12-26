# API reference

Generated from the docstrings. The {doc}`modules` page explains how these fit
together.

## `dutchman.cli`

```{eval-rst}
.. automodule:: dutchman.cli
   :members: main
```

## `dutchman.discovery`

```{eval-rst}
.. automodule:: dutchman.discovery
```

## `dutchman.config`

```{eval-rst}
.. automodule:: dutchman.config
   :members: load_project, Project, Step, Hooks, BlockDesign, Platform, App
```

## `dutchman.request` and `dutchman.ops`

```{eval-rst}
.. automodule:: dutchman.request
   :members: Request, decode_request

.. automodule:: dutchman.ops
   :members: Op, resolve_ops, resolve_project_ops, display_ops
```

## `dutchman.adapters`

```{eval-rst}
.. automodule:: dutchman.adapters
   :members: adapter_for, resolve_executable

.. autoclass:: dutchman.adapters.base.ToolAdapter
   :members:

.. autoclass:: dutchman.adapters.v2026_2.Adapter2026_2
   :members:
```

## `dutchman.layout`

```{eval-rst}
.. automodule:: dutchman.layout
   :members: Layout
```

## `dutchman.generate`

```{eval-rst}
.. automodule:: dutchman.generate
   :members: StageScript, generate, generate_all, generate_driver, stages_for, write_scripts,
             stage_project, stage_synth, stage_checkpoint_step, stage_bitstream
```

## `dutchman.tcl`

```{eval-rst}
.. automodule:: dutchman.tcl
```

## `dutchman.runner`

```{eval-rst}
.. automodule:: dutchman.runner
   :members: run_vivado_session, session_progress, replay_command, SessionResult
```

## `dutchman.errors`

```{eval-rst}
.. automodule:: dutchman.errors
```
