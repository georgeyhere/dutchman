# Dutchman working instructions

Read `/home/george/.llms/AGENTS.md` and the planning documents before substantial work. Phase 1 project/IP generation and XSA export without bitstream are implemented and native-qualified. Distinguish that supported slice from later-phase proposals; consult docs/evidence/phase-1/ for exact limits.

Use this repository's `.llmwiki.json` binding (`project_id: dutchman`) with the configured datashard memory root. Read `memory://policy`, search before writing, and preserve evidence. The personal namespace is not this project's store.

Use active memory for current implementation context. For planning proposals, search draft status explicitly; archived/superseded research is historical evidence, not a build contract. The current documents define the implementation requirements.

Keep generic build logic here and video logic in the consumer. Keep generated vendor workspaces, machine paths, and board connection details out of version control. Update `docs/plan.md` as tasks advance. Review this repository and datashard separately. Do not commit or push without the user's explicit instruction.

Python owns configuration, orchestration, and readable script generation; small focused Tcl helpers handle live Vivado operations. Use the self-contained project/component, capability, and vendor contracts in docs/. One thin `build.sh` entry point calls the Python application boundary; normal builds resolve/generate automatically, with offline generation available as a subcommand. The build engine serves human and agent frontends; agent-specific implementation is outside Phase 1.
