# Zybo Z7-20 hybrid BD + custom RTL IP demo

Demonstrates the hybrid SoC workflow on a Digilent Zybo Z7-20:

- **Inside the Vivado Block Design ([`bd/ps_soc.tcl`](bd/ps_soc.tcl)):** Zynq PS7
  (Zybo preset, UART1, 100 MHz `FCLK_CLK0`), a Xilinx `axi_gpio` reading the
  four slide switches (`0x4120_0000`, consumed via Vitis's auto-generated
  `XGpio` BSP driver), and one external AXI4-Lite port (`m_axil` at
  `0x43C0_0000`, 64 KB) wired out to RTL.
- **Outside the BD in pure SystemVerilog RTL:**
  - [`rtl/common/common.f`](rtl/common/common.f): packed `axil_req_t` /
    `axil_rsp_t` structs and the `CONNECT_M_AXIL` flat-port macro.
  - [`rtl/led_ctrl/led_ctrl.f`](rtl/led_ctrl/led_ctrl.f): custom AXI4-Lite LED
    controller (`CONTROL`, `STATUS` with magic ID `0xD07C`, `SCRATCH`).
  - [`rtl/fpga_core.sv`](rtl/fpga_core.sv): 100% vendor-agnostic PL core
    (where multi-IP pipelines connect without Xilinx IP dependencies).
  - [`rtl/top.sv`](rtl/top.sv): thin board shell instantiating `ps_soc_wrapper`
    and `fpga_core`.
- **RTL simulation (`make test`):**
  - `[sim.led_ctrl]`: unit bench ([`sim/tb_led_ctrl.sv`](sim/tb_led_ctrl.sv)),
    configured for **Verilator** by default, with named tests (`reset`,
    `magic`, `scratch`, `leds`, `slverr`) and regressions (`smoke`, `regs`).
  - `[sim.fpga_core]`: subsystem bench ([`sim/tb_fpga_core.sv`](sim/tb_fpga_core.sv)),
    configured for **Vivado XSim** by default, instantiating `fpga_core`
    directly with an AXI4-Lite BFM standing in for the Zynq PS. Both benches
    are portable SystemVerilog and can be run on either backend via
    `SIMULATOR=verilator` or `SIMULATOR=xsim`.
- **Vitis bare-metal firmware ([`sw/app/main.c`](sw/app/main.c)):** uses
  Vitis's auto-generated `XGpio` BSP driver for the switches and plain
  [`sw/include/led_ctrl_regs.h`](sw/include/led_ctrl_regs.h) register accessors
  for the custom RTL IP. Editing `rtl/led_ctrl/led_ctrl.sv` leaves `ps_soc.tcl`
  and `early.xsa` unchanged, so Vitis reuses the cached platform and BSP.

## Run RTL simulations (no board files needed)

Running `make test` with no `SIM=` selector exercises both backends
(`led_ctrl` on Verilator via `scripts/sim_verilator.py`, `fpga_core` on Vivado
XSim via `scripts/sim_xsim.py`). Select one set with `SIM=`, or override all
sets onto a single installed simulator with `SIMULATOR=verilator` or
`SIMULATOR=xsim`:

```sh
make -C examples/zybo_demo test PROJECT=ps_custom_ip DRYRUN=1
make -C examples/zybo_demo test PROJECT=ps_custom_ip
make -C examples/zybo_demo test PROJECT=ps_custom_ip SIM=led_ctrl REGRESSION=smoke
make -C examples/zybo_demo test PROJECT=ps_custom_ip SIM=led_ctrl TEST=scratch SEED=42 WAVES=1
make -C examples/zybo_demo test PROJECT=ps_custom_ip SIM=fpga_core
make -C examples/zybo_demo test PROJECT=ps_custom_ip SIMULATOR=verilator
make -C examples/zybo_demo test PROJECT=ps_custom_ip SIMULATOR=xsim
```

## Build hardware and firmware

Requires Digilent board files in `examples/zybo_demo/deps/vivado-boards` and
Vivado/Vitis 2026.2 on `PATH`:

```sh
make -C examples/zybo_demo generate PROJECT=ps_custom_ip FLOW=all
make -C examples/zybo_demo build PROJECT=ps_custom_ip FLOW=all
```

To rebuild only firmware against an existing `xsa/early.xsa`:

```sh
make -C examples/zybo_demo build PROJECT=ps_custom_ip FLOW=sw
```
