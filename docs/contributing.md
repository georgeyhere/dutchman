# Working on Dutchman

## Ground rules

These come from `AGENTS.md` and the {doc}`architecture` page:

- Python owns config, selection, generation and running. Tcl only runs what
  Python wrote.
- Each stage is one plain, readable Tcl file. No shared proc library.
- Config values reach Tcl only through `dutchman/tcl.py`.
- Version-specific behaviour lives in `dutchman/adapters/`.
- Generic build logic lives here; design logic lives in the consumer.
- No machine paths, install paths or generated workspaces in version control.
- Update `docs/plan.md` as phases advance.

## Adding a config key

1. Read it in `config.load_project()` with the matching `_Table` method, so it
   gets type checking and unknown-key detection for free. If the table passes
   an explicit list to `finish()`, add the key there.
2. Add the field to the right dataclass.
3. Use it in the stage template in `generate.py`, always through `quote()` or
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
| `test_config.py` | Schema, validation messages, path resolution |
| `test_discovery.py` | Search paths, exclusions, `PROJECT=` selection |
| `test_tcl.py` | Quoting, with a round trip through real `tclsh` when installed |
| `test_generate.py` | Script content, determinism, hook order, and running every script under `tests/fake_vivado.tcl` |
| `test_runner.py` | The runner with a fake `vivado` shell script, the lock, and the CLI and Make targets |
| `test_tools.py` | Adapters, executable lookup, `.dutchman.local.toml` |

`tests/fake_vivado.tcl` stands in for Vivado under plain `tclsh`. It defines
every Vivado command the templates use as a proc that prints its arguments, so
tests can check exactly what a script would ask Vivado to do, and that paths
with spaces and brackets reach each command intact. Tests that need it skip
when `tclsh` isn't installed.

`test_runner.py` writes a small shell script called `vivado` that writes its
log, touches the files named in `FAKE_TOUCH` and exits with `FAKE_RC`, so the
success, failure and missing-output paths can all be tested.

Some tests use the example projects. ps_gpio's need the Digilent board files
in `examples/zybo_demo/deps/vivado-boards`; without them,
`test_make_list_from_another_folder` fails, because `make list` validates
every config.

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
