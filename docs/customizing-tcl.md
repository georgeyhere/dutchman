# Customizing generated Tcl

Use {doc}`hooks` for design-specific commands. For generic Vivado behavior,
edit `dutchman/vivado/template.tcl`. The generated `scripts/build.tcl`
contains the configuration, procedures and build loop in one file.

## Follow a placement request

Run `make generate START=place STOP=place`. The first settings in the
generated script include the selected stages. Placement also has its own
input checkpoint, hooks, directive and output paths.

```tcl
set ::dutchman::cfg(stages) [list place]
```

Follow `::dutchman::build` at the bottom of the script. When placement
starts the range, the procedure opens the input checkpoint and validates
the design. When placement follows optimization, it uses the open design.
Both paths execute the same placement command between the hooks.

## Change an operation

1. Validate any new manifest option in `shared/config.py`.
2. Add its value to `config` in `vivado/generate.py` for the relevant stages.
   The renderer uses `shared/tcl.py` to quote scalar values and lists.
3. Read the setting in `vivado/template.tcl`. Keep Vivado commands visible.
   Source consumer scripts at global scope.
4. Declare required products in `vivado/paths.py` so generation and output
   verification agree on the filenames.

Exercise new commands in `tests/fake_vivado.tcl` and `tests/test_generate.py`.
Check the recorded command order for the affected stages. Run
`python3 tools/update_reference_tcl.py` and review the three demo scripts.
