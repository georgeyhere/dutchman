#include "led_ctrl_regs.h"
#include "sleep.h"
#include "xgpio.h"
#include "xil_printf.h"
#include "xparameters.h"

/*
 * Hybrid BD + Custom RTL IP demo:
 *   - Reads the 4 Zybo slide switches using Vitis's auto-generated XGpio BSP
 *     driver (from sw_gpio inside bd/ps_soc.tcl).
 *   - Drives the 4 Zybo LEDs through our custom pure-RTL AXI4-Lite peripheral
 *     (rtl/led_ctrl/led_ctrl.sv) using plain register accessors in led_ctrl_regs.h.
 */
int main(void)
{
    XGpio switches;

    if (XGpio_Initialize(&switches, XPAR_XGPIO_0_BASEADDR) != XST_SUCCESS) {
        xil_printf("ERROR: switch AXI GPIO initialization failed.\r\n");
        return XST_FAILURE;
    }
    XGpio_SetDataDirection(&switches, 1, 0xFU);

    uint32_t status = led_ctrl_read(LED_CTRL_REG_STATUS);
    uint32_t magic = status >> LED_CTRL_STATUS_MAGIC_SHIFT;
    if (magic != LED_CTRL_MAGIC_ID) {
        xil_printf("ERROR: unexpected led_ctrl magic 0x%04x (expected 0x%04x)\r\n",
                   (unsigned)magic, (unsigned)LED_CTRL_MAGIC_ID);
        return XST_FAILURE;
    }

    const uint32_t test_word = 0x5A3C96A5U;
    led_ctrl_write(LED_CTRL_REG_SCRATCH, test_word);
    uint32_t readback = led_ctrl_read(LED_CTRL_REG_SCRATCH);
    if (readback != test_word) {
        xil_printf("ERROR: scratch readback 0x%08x != 0x%08x\r\n",
                   (unsigned)readback, (unsigned)test_word);
        return XST_FAILURE;
    }

    xil_printf("led_ctrl online (magic 0x%04x, scratch OK). Mirroring switches to LEDs.\r\n",
               (unsigned)magic);

    while (1) {
        uint32_t sw = XGpio_DiscreteRead(&switches, 1) & LED_CTRL_CONTROL_LEDS_MASK;
        led_ctrl_write(LED_CTRL_REG_CONTROL, sw);
        usleep(20000);
    }
}
