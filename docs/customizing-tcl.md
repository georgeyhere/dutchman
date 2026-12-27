# Editing Tcl generation

Each Vivado stage is rendered by a plain Python function under
`dutchman/vivado/`. Every generated script stays readable top to bottom with
explicit Vivado commands, 80-column section banners and `# Generator:` comments
naming the Python function that emitted each block.

This guide walks through adding a new generated Tcl block to a stage—using an
optional debug-probes output (`write_debug_probes`) in the bitstream stage as a
concrete example.

## Where stage templates live

| Stage | Module | Entry function |
| --- | --- | --- |
| `project` | `dutchman/vivado/project.py` | `stage_project()` |
| `synth` | `dutchman/vivado/synth.py` | `stage_synth()` |
| `opt` | `dutchman/vivado/opt.py` | `stage_opt()` |
| `place` | `dutchman/vivado/place.py` | `stage_place()` |
| `phys_opt` | `dutchman/vivado/phys_opt.py` | `stage_phys_opt()` |
| `route` | `dutchman/vivado/route.py` | `stage_route()` |
| `bitstream` | `dutchman/vivado/bitstream.py` | `stage_bitstream()` |

Shared script helpers (`Script`, `open_input`, `open_explicit`, `board_repos`)
live in `dutchman/vivado/script.py`. Every config value or path inserted into
Tcl **must** go through `quote()`, `tcl_list()` or `quote_message()` in
`dutchman/shared/tcl.py`.

## Step 1: add a config key (if the block is configurable)

In `dutchman/shared/config.py`, read the new key through `_Table` so it gets
type checking and unknown-key hints automatically, add it to the table's
`finish([...])` allowlist, and store it on the `Project` dataclass:

```python
# dutchman/shared/config.py (inside _read_steps)
bit = top.table("bitstream")
write_ltx = bit.get("write_debug_probes", bool, False)
bitstream_hooks = _hooks(
    bit, root, full or aggregate_hw or operation in {"bit", "bitstream"}, expand=expand
)
bit.finish(["hooks", "write_debug_probes"])
```

If the new block needs no config key (it always runs), skip this step.

## Step 2: declare any new required product in `paths.py`

If the new block writes a file that Dutchman must clean before the stage runs
and verify as a nonempty regular file afterward, add its path property to
`VivadoPaths` and include it in `required_products()` in
`dutchman/vivado/paths.py`:

```python
# dutchman/vivado/paths.py
@property
def debug_probes(self):
    return os.path.join(self.stage_dir("bitstream"), f"{self.project.top}.ltx")
```

```python
# inside required_products(paths, stage)
if stage == "bitstream":
    found = [("bitstream", paths.bitstream)]
    if project.block_designs:
        found.append(("final_xsa", paths.final_xsa))
    if project.write_debug_probes:
        found.append(("debug_probes", paths.debug_probes))
    return tuple(found)
```

`Script.finish()` reads `required_products()` automatically, so script
outputs, pre-run cleanup, post-run verification and evidence recording all stay
in sync from one source of truth.

## Step 3: emit the new block in the stage template

Open `dutchman/vivado/bitstream.py` and add a labelled section using
`script.section(...)` and `quote()`:

```python
# dutchman/vivado/bitstream.py
if project.write_debug_probes:
    script.blank()
    script.section("Debug probes", source)
    script.add(
        "# Write ILA/VIO probe definitions beside the bitstream.",
        f"write_debug_probes -force {quote(paths.debug_probes)}",
    )
```

Keep these rules in mind:

- **Use `script.section(label, source)`** so the 80-column rule and
  `# Generator: dutchman.vivado.<stage>.<function>` banner stay uniform.
  Labels and sources must be single-line strings without a trailing backslash.
- **Quote every value with `dutchman/shared/tcl.py`:** `quote()` for single
  words/paths, `tcl_list()` for file lists passed to Vivado commands, and
  `quote_message()` when interpolating inside double-quoted Tcl error strings.
  Use `shlex.quote()` only for shell comments (such as the rerun header).
- **Keep Tcl plain and deterministic:** no shared Tcl proc library, and the
  same config must always produce byte-identical script text.

## Step 4: stub new Vivado commands and add tests

1. If your block introduces a Vivado command not yet mocked in
   `tests/fake_vivado.tcl`, add it to the command list there so `tclsh`-based
   tests can execute the generated script end to end (including paths with
   spaces, brackets and `$` signs).
2. Add tests in `tests/test_generate.py` (and `tests/test_config.py` if you
   added a TOML key):
   - verify the generated section banner and exact Vivado command;
   - verify `required_products()` and `StageScript.outputs` when enabled vs.
     disabled;
   - verify script determinism and execution under `tests/fake_vivado.tcl`.
3. If your change alters the default scripts for `blinky` or `ps_gpio`,
   regenerate the checked-in reference Tcl:

   ```sh
   python3 tools/update_reference_tcl.py
   python3 tools/update_reference_tcl.py --check
   ```

4. Run the full tool-free test suite and strict docs check:

   ```sh
   python3 -m unittest discover -s tests -t tests
   sphinx-build -W -b html docs docs/_build/html
   ```

5. Document any new TOML key in {doc}`configuration` and stage behaviour in
   {doc}`stages`.
