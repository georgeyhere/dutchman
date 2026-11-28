# Reference Tcl checks

Checked 2026-10-31. The files under `docs/examples/generated-tcl/` are hand-prepared reference output candidates for the design review, not output from an implemented Dutchman generator. Their `/work/video` paths and extra RTL files are illustrative.

Completed:

- All six operation candidates and both helper candidates are complete Tcl commands according to a real `tclsh` interpreter's `info complete` check. This is structural parsing, not full command execution or vendor validation.
- Both helper files load successfully. Stubbed native objects exercise project/part mismatch, empty/ambiguous object lists, stale runs, failed terminal status, successful exact placement status, empty output directories, and observation non-overwrite behavior.
- The flat JSON observation writer round-trips quotes, backslashes, Tcl metacharacters, Windows-style paths, every ASCII control character, and Unicode including non-BMP text through Tcl output and Python's JSON reader.
- All six complete operation scripts exit nonzero with a usage error when no attempt-results argument is supplied, before accessing the illustrative project paths.
- Native Vivado 2025.2 SW Build 6299465 creates a fresh disposable disk-backed project with `synth_1` and `impl_1`. Both expose `NAME`, `STATUS`, `PROGRESS`, `NEEDS_REFRESH`, and `DIRECTORY`; initial status is `Not started`, progress `0%`, refresh `0`.
- Installed `help make_wrapper` confirms `-top` and `-add`. Its documented return is wrapper-creation information, so the sample uses `-add` instead of treating the return as a filename list.

The native probe initially used an in-memory project, which had no default runs; it was corrected to a disk-backed temporary project before checking run properties. The successful probe is preserved in [vivado-run-property-probe.txt](vivado-run-property-probe.txt). No synthesis, implementation, real BD/wrapper generation, metadata export, or bitstream/XSA generation was performed.

The check harness is [reference-tcl-checks.tcl](reference-tcl-checks.tcl). It takes the reference sample directory, an empty temporary results directory, and a UTF-8 payload file. Stubbed object checks establish helper behavior only. Native terminal-status spellings, runtime stale-state changes, cross-session continuation, precise reset preservation, required checkpoints, source return contracts, metadata readiness, quality gates, and final archive/bit association require installed-tool integration tests.

No template renderer or Tcl-word/list encoder is implemented by these checks. The JSON string-escaping check does **not** establish safe Python-to-Tcl code generation; the latter has its own required round-trip/no-injection tests in the spec.

## Unified XSA reference revision — 2026-11-02

The two export candidates are now `export_xsa_no_bitstream.tcl` and `export_xsa_with_bitstream.tcl`. Both report operation `xsa` with an explicit `include_bitstream` observation. They illustrate modes of one public operation; a generator is still not implemented.

After this revision, the existing real-Tcl syntax/assertion/observation harness passed, including JSON round trips for ASCII control characters, Tcl metacharacters, and Unicode. All six operation candidates still fail with a usage error when the required attempt-results argument is absent. Markdown link/fence and TOML parsing/reference checks also passed for the project/component specimens. These checks do not qualify native XSA export, IP packaging, synthesis, or implementation. Existing task completion states were retained; D018/D019/D093 record new project/component and later agent-driver work.

## Single-entry and labeled-path revision — 2026-11-04

The six illustrative operation files now use `/work/video/build/tpg-dev/`, matching the labeled workspace contract. This revision changes only their path literals. The existing real-Tcl syntax/assertion/observation harness passed again, including a JSON round trip with ASCII controls, Tcl metacharacters, and Unicode. All six missing-argument guards still fail with a usage error before accessing example project paths.

The documentation review checks relative links and section anchors, Markdown fences, TOML/shell snippets, stable requirement/task IDs, and removal of obsolete frontend/workspace conventions from current design documents. No vendor tools were invoked. The single `build.sh` interface, Python modules, and new Phase 1 source-schema fields remain proposals; these checks do not establish a working generator or native build.

## Implemented Phase 1 slice — 2026-11-04

The earlier entries record historical reference-only checks. The working Python/Jinja generator now emits project, native inspection, IP packaging and no-bitstream XSA operations. Its Tcl encoder passes real interpreter round trips; authored/exported BD adapters have separate result contracts. The reference project check now also rejects `3` and unknown exported results. Actual native project/IP/XSA and aimbot comparison evidence is in [Phase 1 qualification](phase-1/qualification.md). Synthesis, placement, restart and XSA-with-bitstream reference candidates remain unqualified.
