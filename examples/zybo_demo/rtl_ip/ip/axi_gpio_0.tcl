create_ip -name axi_gpio -vendor xilinx.com -library ip -module_name axi_gpio_0

set_property -dict [list \
    CONFIG.C_GPIO_WIDTH {4} \
    CONFIG.C_ALL_OUTPUTS {1} \
    CONFIG.C_IS_DUAL {0} \
    CONFIG.C_INTERRUPT_PRESENT {0} \
] [get_ips axi_gpio_0]
