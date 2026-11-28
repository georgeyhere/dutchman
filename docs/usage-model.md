# Usage model

CLI revised 2026-11-04. Phase 1 implements all subcommands below for `project` and `xsa --include-bitstream=0`; aggregate hardware/software goals and stage controls remain planned. One `build.sh` entry point serves normal builds, optional offline generation, and diagnostics. [Phase 1](phase-1.md) defines the initial files and implementation slices.

## Consumer integration

A consumer pins Dutchman as a submodule and supplies a small `build.sh` forwarding wrapper. Dutchman's own `build.sh` locates its provisioned host Python and forwards to `python -m dutchman`. Both layers preserve arguments and exit status. All build policy lives in Python. Optional legacy Make aliases call this same interface.

```text
consumer/
  build.sh
  tools/dutchman/                 pinned submodule
  prj/hdmi_tpg/dutchman.toml       one hardware image plus software
  prj/camera_to_hdmi/dutchman.toml
  components/
  build/.dutchman/locks/          stable per-label writer locks
  build/<label>/                 ignored, disposable workspace
```

Phase 1 discovers `dutchman.toml` at the consumer root, `prj/*/`, and `projects/*/`. `--project` also accepts a consumer-relative manifest path for other layouts. Project/component paths resolve relative to their manifests. The wrapper selects the consumer root from its own location, so another caller cwd cannot select a different consumer accidentally. Direct use of Dutchman's launcher accepts global `--consumer-root` before the subcommand.

## One-shot builds and repeated work

```sh
# Resolve, generate, execute, and publish in one invocation.
./build.sh build --project hdmi_tpg --label hdmi-dev --target project

# Reuse the saved request and check current source/configuration.
./build.sh build --label hdmi-dev

# Update goals/options and build under the same label.
./build.sh build --label hdmi-dev --target xsa --include-bitstream=0

# Optional preparation for reviewing the generated scripts without tools.
./build.sh generate --project hdmi_tpg --label review --target xsa
./build.sh inspect --label review --kind resolved --json
./build.sh build --label review
```

A label binds one project, profile, goal set, explicit overrides, and owned workspace. It is distinct from the versioned project definition, retained generation revision, and execution attempt. Several labels can build one project independently. A label cannot switch projects; use another label for a different system.

A new label requires `--project` and at least one `--target`; profile defaults to `dev`. Existing labels reuse their recorded selectors and explicit overrides. Explicit options replace corresponding request fields; repeat `--target` for multiple goals, replacing the previous goal list as a whole. Switching profile recomputes manifest inheritance. `--reset-overrides` clears recorded explicit option/component overrides before applying the new flags; it retains project, selected profile, and goals unless those selectors are explicitly changed.

Source files and manifests remain authoritative. After RTL, BD Tcl, constraint, header, C/C++, or manifest edits, use the same build command. Python re-resolves inputs, updates generated packages when needed, and invalidates only affected work. Updating a request or running `generate` preserves valid completed state/history. No separate generation invocation is required for daily changes.

## Commands and initial delivery

Canonical form is `./build.sh <command> [options]`. Use `--help` at the top level or on a subcommand. Select a nondefault output root with `--build-root` on each workspace command; relative build roots resolve against the consumer root.

| Command | Contract | Delivery |
| --- | --- | --- |
| `build` | Ensure the selected label's goals; resolve/generate automatically. | Phase 1: project and XSA mode 0. |
| `generate` | Record request, resolved inputs, plan, contexts, and readable scripts; no vendor execution. | Phase 1 supported goals. |
| `list` | Discover named projects and descriptions; no native tools. | Phase 1. |
| `doctor` | Probe configured host/tool/dependency readiness; no design build. | Phase 1 Vivado checks; later Vitis/board checks. |
| `plan` | Resolve a new request or existing label and explain prerequisites/reuse; no workspace writes or vendor tools. | Phase 1 core; deeper recovery in Phase 3. |
| `status` | Report saved attempts/artifacts plus current file checks; mark native state as unconfirmed. | Phase 1 core; richer diagnostics in Phase 3. |
| `inspect` | Read a label's saved resolved data or an operation context with its generation identity. | Phase 1. |
| `clean` | Remove only the selected owned label after writer/process checks; retain stable lock infrastructure. | Phase 1 core; broader recovery in Phase 3. |

Build/generate/plan take request selectors; status/inspect/clean require an existing `--label`. Planning a new label needs project/target but does not create it. `inspect --kind context --operation project` selects the saved typed rendering context. Supported inspection/status/plan results have a versioned `--json` form; invalid input and failures use stable categories. JSON support does not imply a dedicated agent service.

Labels/project/component names use letters, digits, underscores, and hyphens, starting with a letter. Initial controls include `--profile`, positive `--jobs`, `--include-bitstream=0|1`, and explicit named local `--component-override name=path` selections. Override paths resolve against the consumer root. `--jobs` is validated and recorded; Phase 1 launches no synthesis/implementation runs to schedule. Exact project native settings remain in versioned manifests. Unsupported goals/options fail clearly before execution; later stage controls use `--to` and `--restart` at qualified boundaries.

## Goals and XSA

| Goal | Intended outcome (only `project` and XSA mode `0` execute in Phase 1) |
| --- | --- |
| `project` | Selected component packages, Vivado project, BD/products/wrapper. |
| `xsa` | One export operation, controlled by bitstream inclusion. |
| `hw` | Bitstream and XSA including it. |
| `sw` | XSA without bitstream, platform/domain/BSP, selected/default apps; no P&R. |
| `all` | Compatible hardware and selected/default software products. |

`include_bitstream` defaults to `0` for explicit XSA requests and changes prerequisites and archive contents. Mode `0` needs project preparation; mode `1` needs a matching completed bitstream. The full design permits both exports with separate receipts/products; mode `1` arrives in Phase 2. There is no separate metadata-export goal.

Aggregate goals derive their modes: `sw` consumes mode `0`, `hw` requires mode `1`, and `all` ensures both declared branches with compatible hardware lineage. Contradictory overrides fail. Hardware-only projects may use `all` without applications. An explicit external XSA is a hashed software-only input. Building never implies deployment.

Multiple goals form a dependency union. Requesting XSA already includes project preparation; users do not list a manual sequence. Phase 1 rejects synthesis/P&R/bitstream, XSA mode `1`, and software execution until those adapters are qualified.

## Workspace, inputs, and setup

The default root is `build/`, configurable to `lib/` or another owned root. Workspaces retain request/resolved data, generated packages, native state, attempts/receipts, logs/reports, and products. Stable locks live outside label directories to serialize cleanup and recreation. Native workspaces and source-IP products are isolated per label.

```text
build/<label>/artifacts/
  ip/<component-name>/<package-id>/       immutable complete package
  hardware/design.bit
  hardware/xsa/no-bitstream/design.xsa
  hardware/xsa/with-bitstream/design.xsa
  software/<app>/<app>.elf
  manifest.json
```

Phase 1 creates only the IP and no-bitstream XSA entries above. `artifacts/manifest.json` is the single authoritative current-success pointer map; immutable receipts retain producing identities and hashes. Status prints exact product paths and generation identity. Planned Vitis platforms initially remain at their valid generated workspace paths, with exact `.xpfm` locations recorded. Disposable means recreatable from source definitions and provisioned dependencies; retaining the workspace enables incremental reuse/resume.

Inspect resolved component graphs, ordered source groups, include precedence/private/exported headers, macro definitions, effective conditions, origins, and selection reasons. Native adapters reject unsupported scoping or conflicts. Dependency intent, exact pinned/path selection, and dirty working content remain separate. Local overrides are explicit recorded request fields. Normal builds do not fetch dependencies or update versions.

Explicit setup provisions an ignored host environment and pinned dependencies. Ignored local tool configuration supplies vendor executable/settings paths; `DUTCHMAN_PYTHON` may select an already provisioned host interpreter. The launcher never installs packages. Host and vendor Python remain separate. GUI edits are retained only by exporting them into versioned inputs.

## Result and exit contract

`--json` emits one schema-1 result or failure object on stdout. Build progress goes to stderr; complete native output remains in per-attempt logs. Successful builds return operation actions, receipt paths, and product paths. Errors include `category`, `message`, and available operation/attempt/log context.

| Exit | Category |
| --- | --- |
| 0 | Success |
| 2 | `invalid-request` |
| 3 | `tool-unavailable` |
| 4 | `unsupported-capability` |
| 5 | `native-failure` |
| 6 | `quality-failure` |
| 7 | `invalid-artifact` |
| 8 | `workspace-busy` |
| 9 | `stale-input` |
| 130 | `interrupted` |

## Later workflows

Simulation reuses declared source sets and selection contexts. Board operations explicitly select a target, initialize PS/DDR, program hardware, run a matching ELF, and capture UART. SD boot adds matching FSBL/BIF/Bootgen collateral; Linux has a separate backend and serial-boot gate. Dedicated agent adapters reuse the same callable engine and structured records.
