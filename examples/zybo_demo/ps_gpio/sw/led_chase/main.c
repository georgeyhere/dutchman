#include "sleep.h"
#include "xgpio.h"
#include "xil_printf.h"
#include "xparameters.h"

int main(void)
{
    XGpio leds;

    if (XGpio_Initialize(&leds, XPAR_XGPIO_0_BASEADDR) != XST_SUCCESS) {
        xil_printf("AXI GPIO initialization failed.\r\n");
        return XST_FAILURE;
    }

    XGpio_SetDataDirection(&leds, 1, 0);
    xil_printf("Cycling through the four Zybo LEDs.\r\n");

    while (1) {
        for (unsigned int led = 0; led < 4; ++led) {
            XGpio_DiscreteWrite(&leds, 1, 1U << led);
            usleep(250000);
        }
    }
}
