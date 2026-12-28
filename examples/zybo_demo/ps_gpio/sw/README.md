# Zybo Z7-20 standalone firmware

Two applications share a Cortex-A9 standalone board support package (BSP)
built from the `ps_gpio` hardware design. Run one application at a time on
`ps7_cortexa9_0`.

| Application | Behavior |
| --- | --- |
| [uart_hello](uart_hello/main.c) | Prints a greeting on UART1 and exits. |
| [led_chase](led_chase/main.c) | Prints a startup message, then advances one lit LED every 250 ms through the four AXI GPIO outputs. |

## Build both applications

Run from the Dutchman repository root with Vivado and Vitis 2026.2 on
`PATH`. [Install the Digilent board files](../../README.md#provisioning-board-files-for-ps_gpio)
before building hardware.

```sh
make -C examples/zybo_demo build PROJECT=ps_gpio FLOW=all STOP=project
```

Vivado exports `xsa/early.xsa` before synthesis. Vitis uses it to build the
shared platform, BSP and both apps declared in [dutchman.toml](../dutchman.toml).
If you already have the early XSA in this build, use `FLOW=sw` alone.

Under `examples/zybo_demo/build/ps_gpio/` look for these files.

| File | Contents |
| --- | --- |
| `scripts/build.py` | Standalone Python recipe run by `vitis -s` |
| `logs/vitis.log` | Latest Vitis output |
| `vitis/uart_hello/build/uart_hello.elf` | UART executable |
| `vitis/led_chase/build/led_chase.elf` | LED executable |

To produce a bitstream too, omit `STOP=project` from the combined build.
Programming the board and launching an executable are separate steps.

## Rebuild one application

```sh
make -C examples/zybo_demo generate PROJECT=ps_gpio FLOW=sw APP=uart_hello
make -C examples/zybo_demo build PROJECT=ps_gpio
```

Inspect `scripts/build.py` between commands. After editing the C source,
repeat the build. To select another app or clean just its component, use
the following commands.

```sh
make -C examples/zybo_demo clean PROJECT=ps_gpio FLOW=sw APP=led_chase
make -C examples/zybo_demo build PROJECT=ps_gpio FLOW=sw APP=led_chase
```

Both apps share the platform. Changing the XSA or BSP settings replaces
the Vitis workspace and invalidates both apps. Only selected apps rebuild.
Keep source files outside the generated workspace.

## Use another workspace

```sh
make -C examples/zybo_demo build PROJECT=ps_gpio FLOW=sw BUILD_DIR=build/firmware XSA=build/ps_gpio/xsa/early.xsa
```

This creates `build/firmware/ps_gpio/vitis/` under `examples/zybo_demo/`.
Repeat `XSA=` on each external build. A subsequent plain build looks for
the local early XSA in the selected build area.
