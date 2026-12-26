# Adding a tool version

Dutchman only runs tool versions it has an adapter for. This page walks
through qualifying a new release, using a hypothetical **Vivado 2027.1** as the
example. Read {doc}`adapters` first if you haven't.

A new version is qualified when its adapter is registered, the unit tests
pass, and both example projects build with it. Until then, keep the old
version in your project configs.

## 1. Find out what changed

Install the release next to the existing one, then check the things adapters
care about:

- **Install layout.** Where is the `vivado` binary relative to the install
  root? Is it still `<root>/<version>/Vivado/bin/vivado`?
- **Batch mode.** Does `vivado -mode batch -notrace -nojournal -log <log>
  -source <script>` still work headless with `DISPLAY` unset?
- **Parameters.** Is `general.maxThreads` still limited to 1 to 8 on Linux?
- **The stage commands.** Read the release notes for changes to the commands
  the templates use: `create_project`, `add_files`, `launch_runs` and
  `wait_on_runs`, `open_run`, `write_checkpoint`, `opt_design`,
  `place_design`, `phys_opt_design`, `route_design`, `write_bitstream`,
  `write_hw_platform`, and the block design commands. Check the IP versions in
  your block design scripts too.

The quickest real check is to build the example with the new tool by hand.
`make generate` writes the scripts, and each one starts with its rerun
command:

```sh
make -C examples/zybo_demo generate PROJECT=all
/tools/Xilinx/2027.1/Vivado/bin/vivado -mode batch -notrace \
    -source examples/zybo_demo/build/blinky/scripts/project.tcl
```

The scripts use absolute paths, so they run from any folder. Run each stage
script in order: `project`, `synth`, `opt`, then `default/place`,
`default/phys_opt`, `default/route` and `default/bitstream`. Anything that fails or warns differently is
something the adapter, or the example, has to handle.

## 2. Write the adapter module

Create `dutchman_core/adapters/v2027_1.py`. Subclass the closest existing adapter
if the new release is mostly the same, or `ToolAdapter` if you'd rather start
clean. Override only what differs.

```python
"""Vivado and Vitis 2027.1 (SW Build NNNNNNN), qualified by <how and when>."""

from .v2026_2 import Adapter2026_2


class Adapter2027_1(Adapter2026_2):
    version = "2027.1"
    # Same install layout and batch flags as 2026.2, so nothing else to override.
```

If the install layout changed, override `executable_under()`:

```python
import os

from .base import ToolAdapter


class Adapter2027_1(ToolAdapter):
    version = "2027.1"

    def executable_under(self, tool, tool_root):
        # Implement the new release's offline version check here.
        raise NotImplementedError
```

Keep the docstring accurate. It is the record of which build was qualified and
how.

### When a template needs to differ

If a release needs a different Tcl command or flag in a stage script, don't
put a version check in `generate.py`. Add a method to `ToolAdapter` in
`base.py` that returns the current behaviour, override it in the new adapter,
and call it from the template:

```python
# adapters/base.py
def bitstream_command(self, path):
    return f"write_bitstream -force {path}"

# adapters/v2027_1.py
def bitstream_command(self, path):
    return f"write_bitstream -force -new_flag {path}"   # hypothetical

# generate.py, in stage_bitstream()
adapter = adapter_for(p.vivado_version)
s.add(adapter.bitstream_command(quote(layout.bitstream)))
```

Values still go through `tcl.quote()` in `generate.py` before they reach the
adapter, so quoting stays in one place. Existing versions keep the base
behaviour, so their scripts don't change.

## 3. Register it

Add the adapter to the registry in `dutchman_core/adapters/__init__.py`:

```python
from .v2026_2 import Adapter2026_2
from .v2027_1 import Adapter2027_1

ADAPTERS = {a.version: a for a in (Adapter2026_2(), Adapter2027_1())}
```

The key is the exact string projects write in `[tools] vivado`. That is now
the only change needed for a project to use the version.

## 4. Test it

Add tests to `tests/test_tools.py` next to the 2026.2 ones. At minimum:

```python
def test_2027_1_vendor_root(self):
    exe = make_exe(os.path.join(self.root, "bin", "vivado"))
    env = {"XILINX_VIVADO": vendor_root(exe, version="2027.1")}
    self.assertEqual(adapters.resolve_executable("vivado", "2027.1", env), exe)
```

Test any method you overrode, and any new adapter method with both its base and
overridden behaviour. Then run the whole suite:

```sh
python3 -m unittest discover -s tests -t tests
```

`test_examples_generate_stable_scripts` checks that the example scripts
generate the same text every time. It doesn't compare them with a saved copy,
so if you added an adapter method that changes templates, confirm by hand that
the 2026.2 scripts are byte-for-byte the same as before:

```sh
make -C examples/zybo_demo generate PROJECT=all   # on the old commit
cp -r examples/zybo_demo/build /tmp/before
make -C examples/zybo_demo generate PROJECT=all   # on your branch
diff -r /tmp/before examples/zybo_demo/build
```

## 5. Qualify it on the example

Update the example pins, source the matching `setup.env` and build both.

```sh
sed -i 's/vivado = "2026.2"/vivado = "2027.1"/' examples/zybo_demo/*/dutchman.toml
make -C examples/zybo_demo hw PROJECT=all
```

Check that both reach the bitstream and report route WNS/WHS, that the route
DRC and route status reports exist, that ps_gpio writes both XSAs, and that the logs have no new critical warnings beyond the known
PS7 DDR ones. Then decide whether the example should move to the new version
or stay on the old one. Revert the `sed` if it stays.

## 6. Update the docs

- `README.md`: the "Vivado … qualified" line.
- `docs/adapters.md` and this page, if the version added an adapter method.
- `docs/plan.md`, with the evidence for the qualification.

## Checklist

- [ ] Differences checked: layout, batch flags, parameters, commands
- [ ] `dutchman_core/adapters/v<version>.py` written, with an accurate docstring
- [ ] Registered in `ADAPTERS`
- [ ] Tests added, full suite passes, 2026.2 scripts unchanged
- [ ] Both example projects build, with route slack reported and no new fatal DRCs
- [ ] README, docs and plan updated
