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

## `dutchman.local`

```{eval-rst}
.. automodule:: dutchman.local
   :members: load_local, LocalSettings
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
   :members: Layout, check_attempt
```

## `dutchman.generate`

```{eval-rst}
.. automodule:: dutchman.generate
   :members: StageScript, generate, generate_all, generate_hw, stages_for, write_scripts,
             stage_project, stage_synth, stage_checkpoint_step, stage_bitstream
```

## `dutchman.tcl`

```{eval-rst}
.. automodule:: dutchman.tcl
```

## `dutchman.runner`

```{eval-rst}
.. automodule:: dutchman.runner
   :members: run_stage, failed_stage, rerun_command, ProjectLock, RunResult
```

## `dutchman.errors`

```{eval-rst}
.. automodule:: dutchman.errors
```
