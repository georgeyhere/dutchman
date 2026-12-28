# Customizing generated Tcl

Use {doc}`hooks` for project-specific Tcl. To add a generic Vivado operation,
define a function returning Tcl lines in `dutchman/vivado/ops.py`. For example,
`open_dcp()` returns a single command.

```python
def open_dcp(path: str) -> list[str]:
    return [f"open_checkpoint {quote(path)}"]
```

Call it from `generate()` in `dutchman/vivado/generate.py` where the build
needs the operation. Keep decisions about stage order in Python. Use Tcl
conditions for values available only inside Vivado, such as the part of an
open design.

For a new option, validate it in `shared/config.py`. For a required output,
add its path and product declaration in `vivado/paths.py`. The runner uses
these declarations before launch and when verifying results.

Exercise new commands in `tests/fake_vivado.tcl` and `tests/test_generate.py`.
Run `python3 tools/update_reference_tcl.py` and review both demo scripts.
