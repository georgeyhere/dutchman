# Reference Tcl

The stage scripts Dutchman generates for the two demos (default attempt), as
`make generate` writes them into `build/<demo>/scripts/`. `<repo>` stands for
the repository path. They are here so a reviewer can read exactly what each
stage asks Vivado to do. `<demo>/default/hw.tcl` is the chained script
`make hw` runs: it sources the stage scripts in one Vivado session.

After changing the generator or a demo config, refresh them with:

    python3 tools/update_reference_tcl.py

A unit test fails when they are out of date.
