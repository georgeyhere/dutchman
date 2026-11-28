# Zybo Z7-20 125 MHz system clock.
set_property PACKAGE_PIN K17 [get_ports clk]
set_property IOSTANDARD LVCMOS33 [get_ports clk]
create_clock -period 8.000 -name sysclk [get_ports clk]
