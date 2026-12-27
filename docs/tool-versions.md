# Tool versions

A project pins its Vivado version in `[tools]`. Dutchman checks the sourced
installation against that pin before running the tool. Vivado 2026.2 is the
qualified release. A different pinned version can run when the installation
matches it. Dutchman prints one warning to standard error per unqualified
tool and version in an invocation, including for `make tcl`, `make check`
and dry runs. Listing and cleaning operate independently of qualification.

(finding-the-executable)=
## Finding the executable

`resolve_executable(tool, version, environ)` in
`dutchman/vivado/installation.py` requires an absolute
`XILINX_VIVADO` or `XILINX_VITIS` root. It reads `data/version.sh` as text,
compares the version to the manifest and checks that `bin/vivado` or
`bin/vitis` is executable. The lookup runs no vendor process. Missing,
ambiguous or mismatched metadata blocks the request.

## Qualification

`QUALIFIED_VERSIONS` in `dutchman/vivado/installation.py` records the releases
that Dutchman has tested. Today only **Vivado 2026.2** is qualified; Vitis
firmware qualification arrives in Phase 4. Installation validation applies to
every pinned release. See {doc}`new-tool-version` for the qualification
procedure and {doc}`roadmap` for the existing Vivado evidence.

Vivado behavior lives with the code that uses it. Session launch is in
`vivado/run.py`, checkpoint inspection and guards are in `vivado/dcp.py`,
timing report parsing is in `vivado/reports.py`, and workspace IP handling is
in `vivado/ip.py`. Stage Tcl commands are visible in the corresponding stage
modules.
