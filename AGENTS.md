# Dutchman working instructions

This branch is the ground-up restart. The requirements and the phased implementation plan live in two shared Claude docs; `docs/plan.md` links them and records phase status. Phases 0 through 2 are complete; distinguish what is tested from what later phases propose.

The first implementation attempt is preserved on the `archive/phase1-attempt` branch and in the commits before the restart. It is historical evidence, not a build contract.

Use this repository's `.llmwiki.json` binding (`project_id: dutchman`) with the configured datashard memory root. Read `memory://policy`, search before writing, and preserve evidence. The personal namespace is not this project's store.

Keep generic build logic here and design logic in the consumer. Keep generated vendor workspaces, machine paths, tool install paths and board connection details out of version control. Update `docs/plan.md` as phases advance. Review this repository and datashard separately. Do not commit or push without the user's explicit instruction.

Python owns config parsing and validation, stage selection, script generation and running the tools. Each stage is one plain, readable Tcl file with the Vivado commands visible and no shared proc library; config values reach Tcl only through `dutchman_core/vivado/tcl.py`. Keep Vivado behaviour in the responsible `dutchman_core/vivado/` module. Validate the sourced installation against the project pin and warn on versions outside the qualified set. `dutchman.mk` is the consumer interface and calls the single entry point `dutchman.py`. Tests run without Xilinx tools: `python3 -m unittest discover -s tests -t tests`.

Follow the Python conventions in [the contributor guide](docs/contributing.md#python-conventions).
Use Ruff with the repository configuration. Format new files and changed
blocks only. Keep read-only op resolution separate from workspace mutations and
tool launches. Preserve lock-time validation and failure evidence.
