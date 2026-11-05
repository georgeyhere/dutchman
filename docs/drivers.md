# Human and agent drivers

User requirement, 2026-11-02: Dutchman serves both human-driven and agent-driven development. Agent-specific implementation is outside Phase 1, but the architecture must preserve a practical way to drive the flow without scraping human console output. Revised 2026-11-04: one thin `build.sh` entry point and labeled workspaces are the primary human interface.

## One engine, several frontends

```mermaid
flowchart LR
  human[Human: build.sh] --> cli[CLI / application boundary]
  agent[Agent: structured CLI requests] --> cli
  adapter[Later API or MCP adapter] -. optional .-> cli
  cli --> engine[Shared resolver / planner / executor / publisher]
  engine --> vendor[Vivado / Vitis adapters]
```

The shell entry point forwards build/generate/diagnostic subcommands to Python; optional Make wrappers use the same boundary. Project discovery, dependencies, vendor commands, and state belong in the engine. Keep that boundary callable with typed requests and results, independently of shell text. Generated Tcl remains a vendor execution artifact; an agent uses the same operations and validation as a human.

Start machine integration with a versioned CLI/JSON surface. An API or MCP transport can later wrap the same application boundary if useful. Normal builds do not require an AI service, MCP server, or always-running daemon. The transport choice must not create a separate planner or alternate definition of build success.

## Agent-facing capabilities

The eventual driver should let an agent:

- Discover projects, components, supported targets/options, and qualified tool capabilities; distinguish unsupported work from invalid requests and native failures.
- Submit a one-shot build request with project/profile, label, goals, component selections, and XSA options, or reuse/update a recorded label. Resolution/generation happens automatically; offline generation is optional.
- Obtain a plan with dependencies, reuse/invalidation reasons, and expected products before execution. Inspect ordered resolved source groups, effective settings/context, origins, and selection reasons.
- Track an invocation/attempt, read machine status, wait for completion, and cancel owned work. Long native runs need durable identity and inspectable state; a blocking CLI can be the first implementation without committing to an asynchronous service.
- Receive versioned structured results containing outcome/category, failed operation, artifact identities/paths, native log/report references, and relevant recovery information. Preserve native evidence as well as concise diagnostics.
- Resume through the same ordinary ensure/restart semantics after failures or input changes, without guessing progress from console messages or the existence of an old file.

Human console output and machine records are separate presentations of the same result. Stable exit categories remain useful; structured results carry operation/attempt details beyond the process exit status. Do not silently reinterpret a machine request or bypass quality, freshness, locking, or deployment-selection rules.

## Delivery boundary

The initial architecture keeps configuration, typed operation context, planning, execution, and artifact validation separate from the shell frontend. It does not implement an agent SDK, RPC service, MCP server, event-stream protocol, or autonomous repair loop.

Phase 1 supplies basic versioned JSON records/results, input/context inspection, invocation identity, and owned-process cancellation. Phase 3 extends recovery and diagnostics; D093 later qualifies the complete agent workflow. The eventual agent acceptance workflow is: discover → plan → execute → inspect result/log references → change inputs or request recovery → resume. Test malformed requests, unsupported capabilities, native failures, stale artifacts, cancellation, and schema-version handling. The human and agent paths must produce equivalent operations and success evidence for equivalent requests.
