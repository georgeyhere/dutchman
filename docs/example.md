# The Zybo demo example

`examples/zybo_demo/` is laid out exactly like a consumer repository. It holds
four projects for the Digilent Zybo Z7-20 (`xc7z020clg400-1`) that share one
constraints file:

| Project | What it builds | What it shows |
| --- | --- | --- |
| `blinky` | An RTL-only LED counter on the 125 MHz clock | Globs, shared constraints, synth options, directives, a hook, phys_opt, route slack and DRC reports |
| `rtl_ip` | Two Clocking Wizards and AXI GPIO in SystemVerilog | Standalone IP customizations created by Tcl scripts |
| `ps_gpio` | A block design: Zynq PS7 with UART1 and an AXI GPIO driving the LEDs | Board files, a board part, block designs, early and final XSA, two standalone apps |
| `ps_custom_ip` | Hybrid PS7 BD (AXI GPIO switches) + custom pure-SV AXI4-Lite LED IP | `.f` filelists, packed SV structs + BD port macro, Verilator/XSim `make test` with regressions, Vitis BSP + custom register header |

All three designs have produced bitstreams with Vivado 2026.2.
See {doc}`roadmap` for the scope of the native checks.

## Layout

```text
examples/zybo_demo/
  Makefile                       the consumer Makefile
  common/constr/zybo_leds.xdc    LED pins, used by all three projects
  deps/vivado-boards/            Digilent board files (you provide; git-ignored)
  blinky/
    dutchman.toml
    rtl/blinky.sv
    constr/clock.xdc
    timing/report_before_place.tcl
  rtl_ip/
    dutchman.toml
    rtl/                         top, reset synchronizer, heartbeat and AXI writer
    ip/                          clk_wiz_0.tcl, clk_wiz_1.tcl and axi_gpio_0.tcl
    constr/top.xdc
    sim/axi_lite_master_tb.sv
  ps_gpio/
    dutchman.toml
    bd/system.tcl
  ps_custom_ip/
    dutchman.toml
    bd/ps_soc.tcl                hybrid PS7 + AXI GPIO switches + external m_axil
    rtl/                         common.f, led_ctrl/led_ctrl.f, fpga_core.sv, top.sv
    sim/                         tb_led_ctrl.sv, tb_fpga_core.sv, axil_bfm.svh
    sw/                          led_ctrl_regs.h + switch_leds Vitis app
  build/                         created by Dutchman; git-ignored (or any
                                 BUILD_DIR)
```

## The Makefile

```make
include $(subst |,\ ,$(dir $(patsubst |%,%,$(subst $() ,|,$(MAKEFILE_LIST)))))../../dutchman.mk
PROJECTS := blinky ps_gpio rtl_ip ps_custom_ip
DEFAULT_PROJECT := blinky
```

The first line is the consumer bootstrap from the dutchman.mk header. It
includes `dutchman.mk` relative to the Makefile's own folder. Make's path
functions split words on spaces, so the Makefile's path is read from
`MAKEFILE_LIST` with spaces encoded as `|` and the include escapes them, so
consumer paths with spaces work through both `make -C` and `make -f`. In a
real repository Dutchman would be a submodule and the line would end in
`dutchman/dutchman.mk`. Here the example sits inside the Dutchman repository,
so it includes `../../dutchman.mk`.

`PROJECTS` lists the three project folders. Dutchman searches each for
a `dutchman.toml`. `DEFAULT_PROJECT` makes plain `make build` build
blinky. Use `PROJECT=rtl_ip` or `PROJECT=ps_gpio` to select another demo.

The project names come from each `dutchman.toml`'s `name`, not from the folder.

## Running it

```sh
# needs no Xilinx tools
make -C examples/zybo_demo list
make -C examples/zybo_demo generate PROJECT=all

make -C examples/zybo_demo build DRYRUN=1            # preview without Vivado

# Put vivado on PATH before executing
make -C examples/zybo_demo build                     # blinky, the default
make -C examples/zybo_demo build PROJECT=rtl_ip
make -C examples/zybo_demo build PROJECT=ps_gpio
# A second set of results needs its own build root (ATTEMPT= is refused):
make -C examples/zybo_demo build BUILD_DIR=build/explore
# Or reuse a baseline opt checkpoint in a second root without re-synthesising:
make -C examples/zybo_demo build START=place DCP=build/blinky/opt/opt.dcp BUILD_DIR=build/explore
make -C examples/zybo_demo clean DRYRUN=1         # list what clean would remove
```

ps_gpio needs the [Digilent board files](https://github.com/Digilent/vivado-boards)
at `examples/zybo_demo/deps/vivado-boards`. Clone or symlink them there:

```sh
git clone https://github.com/Digilent/vivado-boards examples/zybo_demo/deps/vivado-boards
```

Without them, `make list` still succeeds (discovery reads manifest
identities and schema without checking external folders) and both `blinky` and `rtl_ip`
work normally. ps_gpio and `PROJECT=all` commands that validate
inputs stop with `[repositories] boards: folder not found:
../deps/vivado-boards/new/board_files`.

## blinky: RTL only

```toml
name = "blinky"
description = "Zybo Z7-20: RTL-only LED counter, with a hook and phys_opt"

[tools]
vivado = "2026.2"

[device]
part = "xc7z020clg400-1"

[sources]
top = "blinky"
rtl = ["rtl/*.sv"]
constraints = ["constr/clock.xdc", "../common/constr/zybo_leds.xdc"]

[build]
jobs = 4

[synth]
directive = "Default"
flatten_hierarchy = "rebuilt"

[place]
directive = "ExtraNetDelay_high"
hooks.pre = ["timing/report_before_place.tcl"]

[phys_opt]
enabled = true
directive = "Explore"
```

What each part does:

- **`rtl = ["rtl/*.sv"]`** is a glob, expanded relative to the
  `dutchman.toml`. It must match at least one file. Today it matches
  `blinky.sv`, a 27-bit counter whose top four bits drive the LEDs.
- **`constraints`** are added in the order listed. `clock.xdc` puts the
  125 MHz clock on pin K17 and creates the 8 ns `sysclk`.
  `../common/constr/zybo_leds.xdc` is the shared file with the four LED pins.
  Paths may leave the project folder, which is how projects share files.
- **`[synth]`** keys become synthesis run properties. `flatten_hierarchy =
  "rebuilt"` adds `FLATTEN_HIERARCHY rebuilt` to `cfg(synth_args)` in
  `scripts/build.tcl`. The template applies that property to `synth_1`
  before the synthesis hooks run.
- **`[place]`** sets a directive and one pre hook. The hook,
  `timing/report_before_place.tcl`, is `source`d inside the placement section just
  before `place_design`, so it sees the opt checkpoint and prints the number
  of primitive cells.
- **`[phys_opt] enabled = true`** adds the phys_opt stage, so blinky runs
  seven stages and route reads `phys_opt/phys_opt.dcp`.
- **No timing setting.** Route WNS and WHS are reported after every run and
  the timing, route status and DRC reports are kept. Negative slack does not
  stop the bitstream stage. A fatal DRC from Vivado does.

`make generate PROJECT=blinky` writes `build/blinky/scripts/build.tcl`.
A build logs to `logs/vivado.log` in the workspace.

## Standalone IP in `rtl_ip`

The `[sources] ip` list names three Tcl scripts. Vivado creates one IP
per script, then generates the output products in the project workspace.
The RTL top instantiates each module directly. Two Clocking Wizards share
the buffered 125 MHz input. The 50 MHz domain generates a heartbeat every
250 ms. The 100 MHz domain synchronizes the heartbeat and writes a rotating
LED pattern to the four-bit AXI GPIO port. This project uses no block
design and produces no XSA.

## ps_gpio: a Zynq block design

```toml
name = "ps_gpio"
description = "Zybo Z7-20: PS7, UART1 and four AXI GPIO LEDs"

[tools]
vivado = "2026.2"
vitis = "2026.2"

[device]
part = "xc7z020clg400-1"
board_part = "digilentinc.com:zybo-z7-20:part0:1.2"

[repositories]
boards = ["../deps/vivado-boards/new/board_files"]

[sources]
top = "system_wrapper"
block_designs = [{ script = "bd/system.tcl", format = "authored" }]
constraints = ["../common/constr/zybo_leds.xdc"]

[build]
jobs = 8

[place]
directive = "Default"

[route]
directive = "Default"

[platform]
cpu = "ps7_cortexa9_0"
os = "standalone"

[platform.bsp]
standalone_stdout = "ps7_uart_1"
standalone_stdin = "ps7_uart_1"
```

What each part does:

- **`board_part`** and **`[repositories] boards`** let the block design use
  the Digilent board preset for the PS7 (DDR, MIO and clocks). The generated
  project script sets `board.repoPaths` before `create_project`, which Vivado
  requires.
- **`block_designs`** names one hand-written (`"authored"`) script. Dutchman
  ignores its return value. An `"exported"` script, written by
  `write_bd_tcl`, would have its return value checked.
- **`bd/system.tcl`** builds the design `system`: a `processing_system7` with
  the board preset applied, `M_AXI_GP0` and `FCLK_CLK0` at 100 MHz enabled,
  and UART1 on MIO 48 to 49. An AXI interconnect connects the PS to an
  `axi_gpio` with four outputs at `0x41200000`, wired to a `leds[3:0]` port. A
  `proc_sys_reset` makes the resets.
- **`top = "system_wrapper"`** is the wrapper the project stage makes with
  `make_wrapper`. The project script validates, saves and generates the
  block design, then adds the wrapper as the top module.
- **`constraints`** reuses the shared LED file. The `leds` port of the block
  design has the same name as blinky's output, so one XDC serves both.
- **No `[phys_opt]`**, so phys_opt is off, ps_gpio runs six stages, and route
  reads `place/place.dcp`.
- **Block designs mean XSAs.** The project stage writes `xsa/early.xsa`
  (metadata only, for firmware to start early), and the bitstream stage
  writes `bit/ps_gpio.xsa` with the bitstream included.
- **`[platform]`** and **`[platform.bsp]`** describe the firmware platform:
  the Cortex-A9, standalone OS, stdin and stdout on UART1. Build both apps with
  `make build PROJECT=ps_gpio FLOW=all STOP=project`. Rebuild one with
  `make build PROJECT=ps_gpio FLOW=sw APP=uart_hello`.

The PS7 board preset gives four critical warnings (PSU-1 to PSU-4, about DDR
DQS skew). They are expected for this board. Dutchman does not gate on warnings.

## Using the example as a template

To start your own repository from the example:

1. Copy `Makefile`, add Dutchman as a submodule at `./dutchman`, and change
   the end of the include line from `../../dutchman.mk` to
   `dutchman/dutchman.mk`.
2. Set `PROJECTS` to your project folders, or a glob such as
   `prj/*`.
3. Copy the `dutchman.toml` closest to your design and change `name`, the
   part, the sources and the top.
4. Add `setup.env` and `build/` to your `.gitignore`.
5. Run `make list`, `make build DRYRUN=1`, then `make generate`, and read the scripts
   before running `make build`.
