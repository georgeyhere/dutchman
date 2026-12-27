# Reference Tcl

The stage scripts Dutchman generates for the two demos, as
`make generate` writes them into `build/<demo>/scripts/<stage>.tcl`. `<repo>` stands for
the repository path. Each script starts with a rerun-by-hand header and uses
full-width `#` section banners to label setup, inputs, main commands,
products, reports, and hook points (including empty hooks), with the stable
generator module and function that emitted each stage and section. They are
here so a reviewer can read exactly what each stage asks Vivado to do. There
is no static `hw.tcl`: a single-session `make hw` writes a run-specific driver
under `scripts/<run-id>/hw.tcl` that sources these stage scripts in one Vivado
session.

After changing the generator or a demo config, refresh them with:

    python3 tools/update_reference_tcl.py

A unit test fails when they are out of date.
