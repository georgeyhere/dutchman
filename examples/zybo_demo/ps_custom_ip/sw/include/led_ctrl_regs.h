#ifndef LED_CTRL_REGS_H
#define LED_CTRL_REGS_H

#include <stdint.h>
#include "xil_io.h"

/* Base address assigned to external port m_axil in bd/ps_soc.tcl. */
#define LED_CTRL_BASEADDR        0x43C00000U

/* Register byte offsets (matching rtl/led_ctrl/led_ctrl.sv). */
#define LED_CTRL_REG_CONTROL     0x00U
#define LED_CTRL_REG_STATUS      0x04U
#define LED_CTRL_REG_SCRATCH     0x08U

/* Bitfields */
#define LED_CTRL_CONTROL_LEDS_MASK   0x0000000FU
#define LED_CTRL_CONTROL_INVERT_BIT  0x00000010U
#define LED_CTRL_STATUS_LEDS_MASK    0x0000000FU
#define LED_CTRL_STATUS_MAGIC_SHIFT  16U
#define LED_CTRL_MAGIC_ID            0xD07CU

static inline uint32_t led_ctrl_read(uint32_t offset)
{
    return Xil_In32(LED_CTRL_BASEADDR + offset);
}

static inline void led_ctrl_write(uint32_t offset, uint32_t value)
{
    Xil_Out32(LED_CTRL_BASEADDR + offset, value);
}

#endif
