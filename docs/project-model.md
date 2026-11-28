# Projects, components, and hardware handoff

User decisions recorded 2026-11-02: one hardware image per Dutchman project; multiple projects may live in one repository; reusable IP can live outside projects and can be third-party packaged libraries or locally authored IP. XSA export has one command, with an explicit bitstream-inclusion flag. The 2026-11-04 revision uses one `build.sh` entry point with automatic resolution/generation, labeled workspaces, and ordered inspectable source inputs. Schema fragments below remain illustrative. The Phase 1 parser, source/component resolver, project generation, source-IP packaging, and XSA export without bitstream are implemented; the runnable reference consumer supplies complete manifests. Software relationships are structurally validated, with execution reserved for Phase 4. See the [spec](spec.md) and [Phase 1 implementation detail](phase-1.md) for current contracts.

## Ownership and hierarchy

```text
aimbot/                              consumer repository
  build.sh                          single thin CLI entry point
  tools/dutchman/                    pinned build-flow submodule
  prj/
    hdmi_tpg/
      dutchman.toml                  one complete SoC project definition
      bd/  constr/  sw/
    camera_to_hdmi/
      dutchman.toml                  another hardware/software system
      bd/  constr/  sw/
  components/
    digilent/component.toml          wrapper around an existing IP library
    skid_buffer/component.toml       reusable authored IP definition
    skid_buffer/rtl/                 component-owned sources
    skid_buffer/package.tcl          optional native IP customization
  digilent/vivado-library/            pinned third-party source dependency
```

These paths are an example layout, not mandatory directory names. Phase 1 discovery checks the consumer root, `prj/*/`, and `projects/*/` for `dutchman.toml`; an explicit consumer-relative manifest path can also be selected with `--project`. Component manifests are reached by explicit references, not mistaken for projects. An extra workspace manifest is not required initially. Project names are unique within the selected consumer; the build request selects the project and records it under a workspace label.

| Entity | Meaning and owner |
| --- | --- |
| Consumer repository | Owns project manifests, sources, dependencies, and reusable component declarations. It may contain several milestone/prototype projects. |
| Dutchman project | A versioned SoC system definition: one hardware design plus its software platforms/domains/apps and component references. The request selects this unit. |
| Hardware design | The project's part/board/top, HDL/XDC/BD inputs, IP dependencies, native properties, and run settings. It produces one hardware image per selected configuration/profile. |
| Generated Vivado project | Disposable `.xpr` workspace derived from the hardware definition. It is a build artifact, not another source definition. IP packaging may use separate temporary Vivado workspaces. |
| Reusable component | A project-independent RTL unit, existing packaged-IP library, or source IP to package. It can be used by multiple projects or depend on other components. |
| Vitis platform/domain/application | Software definitions within the same Dutchman project. The platform consumes an XSA; a domain owns processor/OS/BSP configuration; apps consume a domain and source inputs. |
| Label | A recorded request and owned `build/<label>/` workspace for one project/configuration. Several labels can instantiate the same project independently. |
| Profile | A configuration of the same project. Independent systems such as HDMI/TPG and camera-to-HDMI are separate projects, even if they share components. |

The project manifest is the source of truth. It declares both hardware and software; generated Tcl never defines a separate project model. The engine parses and structurally validates the whole definition and its named relationships, then executes only supported goals. A hardware command must work with software sections present. Vendor-specific software checks/builds run only when the software branch executes.

Multiple platforms/domains/apps are views of that project's one hardware definition. An explicit external-XSA software build selects one external hardware handoff; unrelated hardware images belong in separate projects.

## How a Vivado project is defined

The existing `[hardware]` section remains singular. A project resolves its filesets, referenced components, part/board/top, BD scripts, repositories, generics, native settings, and selected profile into a typed hardware model. Python prepares a small operation context from that model; generated Tcl creates/configures the native project and checks live objects.

Project-local RTL and BD topology remain ordinary source files. Authored and exported BD Tcl are equally supported. Dutchman does not replace IP Integrator Tcl with another design language or infer the system architecture from a directory walk.

For example, a project may declare:

```toml
schema = 1
name = "hdmi_tpg"
consumer_root = "../.."
default_apps = ["demo"]

[components.digilent]
manifest = "../../components/digilent/component.toml"

[components.skid_buffer]
manifest = "../../components/skid_buffer/component.toml"

[hardware]
part = "xc7z020clg400-1"
board_part = "digilentinc.com:zybo-z7-20:part0:1.2"
top = "system_wrapper"
components = ["digilent", "skid_buffer"]
source_sets = ["rtl"]
constraint_sets = ["constraints"]
block_designs = [{ name = "system", format = "authored", script = "bd/system.tcl", inputs = [] }]

[software.platforms.zybo]
# Uses this project's current XSA without bitstream for software builds.

[software.domains.standalone]
platform = "zybo"
cpu = "ps7_cortexa9_0"
os = "standalone"

[software.apps.demo]
domain = "standalone"
source_sets = ["firmware"]
source_mode = "reference"
```

Fileset definitions and tool settings are omitted from this fragment; see the [broader specimen](../examples/zybo-z7-20/dutchman.toml). Project component aliases select reusable declarations; component paths resolve relative to the project manifest. Paths inside a component resolve relative to that component's own manifest, so moving a consuming project does not change the component's interpretation.

## Reusable component declarations

Use small typed component manifests rather than arbitrary build plugins. Initial kinds are `rtl`, `ip-library`, and `ip`. A component has `schema`, `name`, `kind`, and optional `requires`, a list of other component-manifest paths relative to its own manifest.

- `rtl`: owns named filesets and lists the source/constraint sets exported to consuming hardware. This supports a skid buffer or crossbar used directly as HDL without requiring IP packaging.
- `ip-library`: references an existing packaged-IP repository. Dutchman validates/inventories it and adds it to the consuming project's native catalog; it does not repackage or modify the library.
- `ip`: owns HDL/constraints, a top and VLNV, and optional versioned Tcl customization for native packaging. Dutchman produces a complete package under owned build output before project creation/catalog update.

An existing third-party library can be described without editing that library:

```toml
schema = 1
name = "digilent"
kind = "ip-library"
requires = []

[repository]
path = "../../digilent/vivado-library"
```

An authored IP component can be described as:

```toml
schema = 1
name = "skid_buffer"
kind = "ip"
requires = []

[filesets.rtl]
files = [{ path = "rtl/skid_buffer.sv", type = "SystemVerilog" }]

[ip]
vlnv = "george:user:skid_buffer:1.0"
top = "skid_buffer"
source_sets = ["rtl"]
constraint_sets = []

[packaging]
script = "package.tcl"
inputs = []
```

The generated packaging driver owns project/source setup, the initial native package, integrity checks, saving, and output validation. The optional authored script customizes interfaces, parameters, clocks/resets, or other IP-specific metadata on the current core. Its inputs are explicit; it is not an alternate scheduler. Native IP packager behavior and accepted top/interface forms must be qualified on 2025.2 with a small fixture before claiming packaging support. Creating a component declaration does not implement a CSI D-PHY, buffer, or crossbar design.

Resolve only the selected hardware component closure, in deterministic dependency order. Canonical manifest identity deduplicates repeated references; reject cycles, duplicate names for distinct components within a closure, conflicting file metadata, and conflicting supplied VLNVs. Native/tool IPs referenced by a BD are checked against Vivado's installed catalog; they do not require a redundant Dutchman component declaration.

Dependencies provide the inputs/catalog required by their consuming operation; they do not implicitly instantiate hardware or replace the BD. Keep packaging-source inputs distinct from sources added directly to the final Vivado project, so an IP's internal RTL is not also flattened into that project by dependency traversal.

Package authored IP under `work/ip/<component-name>/` and publish the complete relocatable repository under `artifacts/ip/<component-name>/<package-id>/`. Include all referenced HDL, constraints, metadata, and required package assets. Validate the package from its published location in a fresh catalog, rather than relying on the temporary packaging workspace. Project creation waits for its component packages, adds their repositories plus selected existing libraries, then sources the BD.

Mutable package workspaces and products are scoped to the selected label's owned build root. Two projects can consume the same component sources concurrently without writing shared source directories or each other's package workspaces. Shared package caching is a later optimization. Component fingerprints include source membership/content, declared packaging inputs/dependencies, target/tool settings, and packaging driver/runtime identity. A component change invalidates its consuming hardware projects; an unrelated project's app change does not.

## Source resolution and labeled instances

The [source-resolution contract](spec.md#component-and-source-resolution) and [initial schema slice](phase-1.md#initial-source-schema-slice) define ordered source groups, include precedence, private/exported header visibility, explicit definitions, and source-selection conditions distinct from requested goals. Retain effective context, component origins, and inclusion reasons in inspectable resolved data and rendering contexts. Native adapters must reject conflicts or unsupported scope; component boundaries do not imply compilation isolation.

Separate declared dependencies, exact selected paths/revisions, and current source content. Existing pins/paths suffice initially. Named local component overrides are explicit recorded request inputs; build commands do not update versions or fetch dependencies.

A label records project/profile, goals/options, and component selection. Ordinary source edits rebuild through that label and refresh inventories/scripts as needed. Manifest/configuration changes and explicit request updates trigger automatic resolution/generation in a normal build. Preserve compatible state/history and retain the actual producing identity per attempt. Offline generation is an optional subcommand of the same entry point.

## One XSA export operation

Proposed single-entry commands:

```sh
./build.sh build --project hdmi_tpg --label hdmi-dev --target xsa --include-bitstream=0
./build.sh build --label hdmi-dev --include-bitstream=1

# Optional offline generation, through the same entry point.
./build.sh generate --project hdmi_tpg --label review --target xsa
```

The inclusion option accepts `0` or `1`, default `0`, keeping plain export independent of synthesis/P&R. There is one XSA goal and no separate metadata-export goal. The option is part of the request, export identity, prerequisites, generation context, observations, and receipt.

| Export request | Prerequisites | Archive expectation |
| --- | --- | --- |
| `xsa(include_bitstream=false)` | Selected components, project/BD/products/wrapper. | Current hardware description, no bitstream. |
| `xsa(include_bitstream=true)` | Same hardware definition and a current completed bitstream. | Hardware description plus the matching bitstream. |

The flag controls prerequisites as well as export arguments; mode `1` cannot accidentally package an old `.bit`, and mode `0` cannot silently run implementation. Both exports describe the same project hardware image. Their software-visible hardware lineage must match when they belong to the same build configuration.

Keep mode-specific output locations so exporting without a bitstream cannot overwrite a deployment archive:

```text
artifacts/hardware/design.bit
artifacts/hardware/xsa/no-bitstream/design.xsa
artifacts/hardware/xsa/with-bitstream/design.xsa
```

The artifact manifest/status report identifies the mode and exact path. These are alternative packages of one hardware definition, not two hardware targets. Never infer mode or producing stage solely from a filename or the archive's `platformState` label; check archive contents, receipts, and the actual producing run/inputs.

Aggregate targets request explicit export modes: `sw` uses mode `0`; `hw` builds the bitstream and mode `1`; `all` ensures the software and hardware branches and compatible lineage. The flag configures an explicit `xsa` target (or its `generate`/`plan` request), not those aggregate contracts. Reject contradictory explicit aggregate overrides rather than silently changing their meaning. An explicit external XSA remains a software-only input with recorded origin/hash.

The prior delivery sequence starts with project preparation and XSA mode `0`, then qualifies hardware and mode `1`. The plan and Phase 1 detail use the single-entry lifecycle; unsupported modes fail rather than silently changing the request.

## Dependency model and acceptance

```mermaid
flowchart LR
  components[Resolved shared components] --> project[Generated Vivado project]
  project --> xsa0[XSA: include_bitstream=false]
  xsa0 --> platform[Platform / domains / BSP]
  platform --> apps[Applications]
  project --> synth[Synthesis / implementation]
  synth --> bit[Bitstream]
  bit --> xsa1[XSA: include_bitstream=true]
```

The model is parsed before the generator slice. Phase 1 acceptance must cover two project manifests sharing a component, a packaged third-party library, a tiny source IP packaged into owned output, and a complete manifest whose software sections are structurally valid while only its hardware target executes. Check component cycles/missing references, package integrity/relocatability, source immutability, project selection/isolation, and flag-dependent XSA prerequisites/content. Implement typed dependencies needed by these operations; a general cache/plugin/build-language framework is unnecessary.

The [AMD 2025.2 export reference](https://docs.amd.com/r/2025.2-English/ug835-vivado-tcl-commands/write_hw_platform) documents the native bitstream-inclusion option. Its [embedded export guide](https://docs.amd.com/r/2025.2-English/ug1209-embedded-design-tutorial/Exporting-Hardware) explains using either an embedded or separate matching bitstream. Those references establish intended interfaces, not qualification of Dutchman's adapters.
