# Phase 1 support matrix

Qualified locally on 2026-11-04. Results and reproducible commands are in [qualification](qualification.md). This is a narrow build-support claim; the broader requirements remain the roadmap.

| Area | Qualified support | Boundary |
| --- | --- | --- |
| Host | Ubuntu 22.04.5 LTS, x86-64; Python 3.10.12; Tcl 8.6.12; Jinja2 3.1.6 | Python packaging declares 3.10+; other interpreter/OS combinations have not been exercised. |
| Vivado | 2025.2 SW Build 6299465, IP Build 6300035, SharedData Build 6298862 | The adapter rejects other releases/SW builds. Version/API presence alone does not qualify an operation. |
| Device/board | `xc7z020clg400-1`, `digilentinc.com:zybo-z7-20:part0:1.2` | Other families and physical board operation remain unqualified. |
| Board data | Digilent vivado-boards `36f34ab687b7fa9c778b779d027f3bce63b3ace9` | Explicitly provisioned input; no automatic fetching, upgrade, or pin changes. |
| Library fixture | Digilent vivado-library `f4613fff005b098065fd5d619a2b88e55720a423` | Existing library is inventoried and consumed read-only. |
| Frontend | One `build.sh`; build/generate/list/doctor/plan/status/inspect/clean; schema-1 JSON | No separate generate shell script, daemon, agent SDK or MCP adapter. |
| Project model | One image per project; multiple projects/profiles/labels; full structural software references | Vitis APIs and software execution are unqualified. Discovery is root + `prj/*/` + `projects/*/`, or explicit manifest path. |
| Sources | Ordered files/globs/exclusions; language/library/usage/properties; include/export paths, string defines and fixed conditions | Directly consumed HDL groups must have compatible effective include/define settings; unsupported scope fails instead of broadening visibility. |
| Components | Selected RTL/IP-library/source-IP closure, explicit local overrides, cycle/name/VLNV checks, content/Git provenance | No remote solver, shared package cache, automatic upgrades or source rewriting. |
| Native project | Batch/no DISPLAY; authored and Vivado-exported BD Tcl; repositories, constraints, top, properties, products/wrapper, inventory | Exactly one declared BD per hardware project in this slice. No synth/implementation launch. |
| Hooks | Ordered required `post_project` Tcl; declared inputs/owned outputs; stale output removal and output hashes | Other hook stages/languages fail as unsupported. |
| Source IP | Complete native package, integrity/save, immutable published root, fresh catalog/instantiation in two projects | Corrupt/occupied package versions fail with owned-clean/new-label guidance. Shared caching and automatic repair are deferred. |
| XSA | Fixed XSA without bitstream; readable ZIP/CRC, expected part/top/PS7 metadata; checked publication | `--include-bitstream=1`, `hw`, `sw`, `all`, `--to`, and `--restart` fail as unsupported. |
| Reuse | Matching content/tool/generator identity and products; native project inspection before accepting unchanged work | Project-input changes may conservatively recreate the Vivado workspace. Fine-grained run recovery is Phase 3. |
| Lifecycle | Stable label lock, owned cleanup, argv/process-group launch, bounded cancellation, failure logs, orphan refusal | Automatic orphan adoption/recovery and the hardware run concurrency matrix are deferred. |
| Quality | Native errors/critical warnings fail; explicit warning-ID waivers with reasons | Examples waive only `PSU-1`–`PSU-4` for pinned negative DDR DQS skew values. Physical DDR, timing/DRC closure and board behavior remain unqualified. |
| Distribution | Editable environment and wheel/package-data use outside the source checkout | Normal builds perform no downloads or environment provisioning. |

`--jobs` is a validated, recorded resource option. Phase 1 creates no hardware runs to schedule; it makes no claim about implementation parallelism or resource sizing.
