# Dutchman working instructions

Read `/home/george/.llms/AGENTS.md` and the planning documents before substantial work. This repository is currently a planning draft; distinguish proposals from tested behavior.

Use this repository's `.llmwiki.json` binding (`project_id: dutchman`) with the configured datashard memory root. Read `memory://policy`, search before writing, and preserve evidence. The personal namespace is not this project's store.

Keep generic build logic here and video logic in the consumer. Keep generated vendor workspaces, machine paths, and board connection details out of version control. Update `docs/plan.md` as tasks advance. Review this repository and datashard separately. Do not commit or push without the user's explicit instruction.

Adopt Hog features/schema concepts with an independent implementation. Python owns configuration, orchestration, and script generation; generated Tcl and small focused helpers handle live Vivado operations. Do not vendor Hog or make it a runtime backend. See docs/hog-feature-map.md and the revised spec.
