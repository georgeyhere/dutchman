# Reference Tcl

The stage scripts Dutchman generates for the two demos (default attempt), as
`make generate` writes them into `build/<demo>/scripts/`. `<repo>` stands for
the repository path. They are here so a reviewer can read exactly what each
stage asks Vivado to do. There is no static `hw.tcl`: a single-session
`make hw` writes a run-specific driver under `scripts/<run-id>/hw.tcl` that
sources these stage scripts in one Vivado session.

After changing the generator or a demo config, refresh them with:

    python3 tools/update_reference_tcl.py

A unit test fails when they are out of date.
