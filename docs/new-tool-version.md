# Qualifying a tool version

A project can try a new release by changing its `[tools]` pin and sourcing the
matching installation through `setup.env`. Dutchman warns about unqualified
versions. See {doc}`tool-versions` for the installation checks.

## 1. Check the installation and behavior

Install the new release alongside the qualified one. Confirm that the
sourced root points to the installation containing `data/version.sh` and
`bin/vivado`. Check batch mode with `DISPLAY` unset and confirm the supported
range for `general.maxThreads`.

Review any changes to the Tcl commands used by the Vivado stage modules.
Check board and IP availability for each example, including block design
scripts. Verify that imported standalone IP keeps its sources and products
inside the build workspace.

## 2. Build both examples

Using Vivado 2027.1 as an example, set `[tools] vivado = "2027.1"` in both
example manifests and source the matching installation. Use a separate
build root to keep the baseline evidence available.

```sh
make -C examples/zybo_demo check GOAL=hw PROJECT=all
make -C examples/zybo_demo hw PROJECT=all DUTCHMAN_BUILD_DIR=build-2027.1
```

Verify that both designs reach bitstream, Dutchman reports route WNS and WHS,
route DRC and route status reports are present, and `ps_gpio` writes both
XSAs. Inspect new warnings and repeat the hardware runs with
`hw_session = "per_stage"`. Verify checkpoint validation with both a valid
input and a checkpoint for the wrong part or implementation state.

## 3. Address differences

Keep a release-specific change in the Vivado module responsible for the
behavior. For example, update timing report parsing in `vivado/reports.py`
or a checkpoint check in `vivado/dcp.py`. Keep shared Tcl visible in the
stage scripts, and serialize inserted values through `shared/tcl.py`.

Cover changed behavior with the tool-free suite and rerun the relevant native
builds on the new and previously qualified releases.

```sh
python3 -m unittest discover -s tests -t tests
```

## 4. Record qualification

After both examples pass, add the release to `QUALIFIED_VERSIONS` in
`dutchman/vivado/installation.py`. Record the tool build and test evidence
in {doc}`roadmap` (and `docs/plan.md`) and update the supported versions in
`README.md` and {doc}`tool-versions`. Keep the example pins on the release
that the examples are intended to use.
