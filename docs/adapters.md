# Adapters

An **adapter** is the one place where Dutchman keeps everything that differs
between Vivado and Vitis releases. Each qualified tool version has one small
Python module under `dutchman/adapters/` that subclasses `ToolAdapter`. The
rest of Dutchman asks the adapter instead of hard-coding version-specific
behaviour.

## Why adapters exist

Xilinx tools change between releases in ways a build system has to care about:

- **Install layout.** 2025.2 installs as `<root>/2025.2/Vivado/bin/vivado`.
  Older releases used `<root>/Vivado/<version>/bin/vivado`.
- **Command-line flags and environment.** What it takes to run headless and
  never open a GUI.
- **Parameter limits.** For example the range `general.maxThreads` accepts.
- **Quirks found by testing.** Behaviour a spike or a real build showed
  differs from what the docs say.

Without adapters these would end up as `if version == …` branches scattered
through the generator and the runner. With adapters they sit in one module per
version, next to a note on how that version was qualified.

The adapter is also the gate. A project pins its version in `[tools]`, and only
versions with a registered adapter are **qualified**. Any other version fails
before anything runs:

```text
dutchman: error: Tool version '2024.1' is not qualified. Qualified versions: 2025.2.
```

## The pieces

```{mermaid}
classDiagram
    class ToolAdapter {
        version = None
        executable_under(tool, install_root)*
        vivado_batch_command(vivado, script, log)
        child_environment(environ)
        max_threads(jobs)
    }
    class Adapter2025_2 {
        version = "2025.2"
        executable_under(tool, install_root)
    }
    ToolAdapter <|-- Adapter2025_2
```

`adapters/base.py`
: Defines `ToolAdapter`. Everything that is the same across known versions
  has a default here. Only `executable_under()` has no default, because there
  is no layout every version shares.

`adapters/v2025_2.py`
: `Adapter2025_2`, which sets `version = "2025.2"` and supplies the 2025.2
  install layout. It inherits everything else.

`adapters/__init__.py`
: The registry and the two functions the rest of the code calls:

  ```python
  ADAPTERS = {a.version: a for a in (Adapter2025_2(),)}

  def adapter_for(version): ...
  def resolve_executable(tool, version, local, environ=None): ...
  ```

## The adapter interface

Keep it small. A method belongs here only if it really differs, or could
differ, between versions.

| Method | Used by | Default |
| --- | --- | --- |
| `version` | registry | `None`; each adapter sets its version string |
| `executable_under(tool, install_root)` | `resolve_executable()` | none, must be implemented |
| `vivado_batch_command(vivado, script, log)` | `runner.run_stage()` | `[vivado, -mode, batch, -notrace, -nojournal, -log, <log>, -source, <script>]` |
| `child_environment(environ)` | `runner.run_stage()` | a copy of the environment with `DISPLAY` removed, so nothing can open a GUI |
| `max_threads(jobs)` | `generate._Script` header | `jobs` clamped to 1 to 8, the range Vivado on Linux accepts |

## Where adapters are used

```{mermaid}
flowchart LR
    proj["Project.vivado_version<br/>from [tools] vivado"] --> af["adapter_for()"]
    af --> cli["cli.py<br/>checks every chosen project<br/>before anything runs"]
    af --> re["resolve_executable()<br/>executable_under()"]
    af --> gen["generate.py<br/>max_threads()"]
    af --> run["runner.py<br/>vivado_batch_command()<br/>child_environment()"]
```

1. **`cli.py`** calls `adapter_for()` for every chosen project straight after
   selection. This is the "unqualified version" check, and it runs even for
   `make generate` and `make clean`.
2. **`resolve_executable()`** uses `executable_under()` to turn an install
   root into a path.
3. **`generate.py`** uses `max_threads()` in every script header.
4. **`runner.py`** gets the argv and environment for the Vivado process from
   the adapter that `cli.py` passes in.

(finding-the-executable)=
## Finding the executable

`resolve_executable(tool, version, local, environ)` looks in this order and
stops at the first hit:

1. An explicit path for that tool and version: the environment variable
   `DUTCHMAN_<TOOL>_<VERSION>` (for example `DUTCHMAN_VIVADO_2025_2`), then
   `[tools.<tool>] "<version>" = …` in `.dutchman.local.toml`. If an explicit
   path is set but isn't an executable file, that is an error. Dutchman does
   not fall back, because you said exactly where the tool is.
2. The adapter's layout under the install root: `DUTCHMAN_XILINX_ROOT`, then
   `[tools] install_root`, passed to `executable_under()`.

If nothing is found, the error lists every path tried and where each setting
came from, and names the variables you could set:

```text
dutchman: error: Cannot find vivado 2025.2.
  tried: /tools/Xilinx/2025.2/Vivado/bin/vivado (install root from /work/.dutchman.local.toml)
Set install_root in .dutchman.local.toml, or DUTCHMAN_XILINX_ROOT, or DUTCHMAN_VIVADO_2025_2.
```

Because the install root is version-neutral and each adapter knows its own
layout, one `install_root` covers every version installed under it.

## What an adapter should and shouldn't hold

Put in an adapter:

- anything you'd otherwise write as `if version == "…"`;
- tool flags, environment handling and parameter limits;
- workarounds for a specific release, with a comment saying what was observed
  and where.

Keep out of an adapter:

- design logic, which belongs in the consumer's config and hooks;
- stage templates that are the same for every version, which belong in
  `generate.py`;
- machine paths, which belong in `.dutchman.local.toml`.

If a later release needs a template to differ, add a narrow adapter method
that returns the piece that differs (one command, one flag), and call it from
the template. That keeps each script readable top to bottom and keeps the
difference in one named place.

To add a version, see {doc}`new-tool-version`.
