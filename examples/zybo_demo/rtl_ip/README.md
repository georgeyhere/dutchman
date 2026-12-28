# Zybo Z7-20 standalone IP demo

Build an LED chaser from SystemVerilog and three Vivado IP customizations.
The design runs entirely in programmable logic. It needs Vivado on `PATH`
and works without Digilent board files, a block design, an XSA or Vitis.

## Build

From the Dutchman repository root, run the following commands.

```sh
make -C examples/zybo_demo generate PROJECT=rtl_ip
make -C examples/zybo_demo build PROJECT=rtl_ip
```

The first command writes `examples/zybo_demo/build/rtl_ip/scripts/build.tcl`.
The build sources the scripts under `ip/` during project creation and writes
`examples/zybo_demo/build/rtl_ip/bit/top.bit`. Program the FPGA with that
bitstream to see one lit LED advance every 250 ms.

To regenerate just the project and inspect its IP customizations, use
`make -C examples/zybo_demo build PROJECT=rtl_ip STOP=project`. After editing
an IP script, include project creation again. Use `START=project STOP=bit`
to restore the full build range.

## Circuit

| Script | RTL instance | Configuration |
| --- | --- | --- |
| [clk_wiz_0.tcl](ip/clk_wiz_0.tcl) | `axi_clock` | 125 MHz to 100 MHz |
| [clk_wiz_1.tcl](ip/clk_wiz_1.tcl) | `heartbeat_clock` | 125 MHz to 50 MHz |
| [axi_gpio_0.tcl](ip/axi_gpio_0.tcl) | `gpio` | One four-bit output channel |

[top.sv](rtl/top.sv) shares one IBUF and BUFG between the two Clocking
Wizards. Both use `No_buffer`. Each clock domain releases reset
synchronously after both wizards lock. The heartbeat toggles every
12,500,000 cycles of the 50 MHz clock. A two-register synchronizer and
edge detector convert each transition to a one-cycle pulse at 100 MHz.

The [AXI4-Lite writer](rtl/axi_lite_master.sv) writes the LED pattern to
GPIO_DATA at offset zero. Address and data can be accepted in either order.
A successful response advances the pattern. After a failed response the
next tick retries the same pattern. Ticks during an outstanding write are
ignored.

## Simulate the writer

Run this focused test from the repository root with Vivado tools on `PATH`.
The testbench stalls each channel and checks the error retry and wraparound.
It uses no generated IP.

```sh
demo="$PWD/examples/zybo_demo/rtl_ip"
mkdir -p "$demo/../build/writer-sim"
cd "$demo/../build/writer-sim"
xvlog --sv "$demo/rtl/axi_lite_master.sv" "$demo/sim/axi_lite_master_tb.sv"
xelab axi_lite_master_tb -s writer
xsim writer -runall
```
