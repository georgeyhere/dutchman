# Hybrid Zynq-7000 block design:
#   - PS7 with Zybo Z7-20 board preset, UART1 (MIO 48-49) and 100 MHz FCLK_CLK0
#   - Xilinx AXI GPIO (sw_gpio @ 0x4120_0000) reading 4 slide switches via Vitis BSP
#   - External AXI4-Lite port (m_axil @ 0x43C0_0000) feeding pure-RTL custom IPs
create_bd_design ps_soc

set ps [create_bd_cell -type ip -vlnv xilinx.com:ip:processing_system7:5.5 ps7]
apply_bd_automation -rule xilinx.com:bd_rule:processing_system7 -config {
    make_external "FIXED_IO, DDR" apply_board_preset "1" Master "Disable" Slave "Disable"
} $ps
set_property -dict [list \
    CONFIG.PCW_USE_M_AXI_GP0 1 \
    CONFIG.PCW_EN_CLK0_PORT 1 \
    CONFIG.PCW_FPGA0_PERIPHERAL_FREQMHZ 100.000000 \
    CONFIG.PCW_UART1_PERIPHERAL_ENABLE 1 \
    CONFIG.PCW_UART1_UART1_IO {MIO 48 .. 49}] $ps

set interconnect [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_interconnect:2.1 axi_interconnect]
set_property CONFIG.NUM_MI 2 $interconnect

set sw_gpio [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_gpio:2.0 sw_gpio]
set_property -dict [list CONFIG.C_GPIO_WIDTH 4 CONFIG.C_ALL_INPUTS 1] $sw_gpio

set reset [create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset:5.0 reset]
set locked [create_bd_cell -type ip -vlnv xilinx.com:ip:xlconstant:1.1 locked]
set_property CONFIG.CONST_VAL 1 $locked

# External ports to top.sv
create_bd_port -dir I -from 3 -to 0 sws
create_bd_port -dir O -type clk -freq_hz 100000000 pl_clk
create_bd_port -dir O -type rst pl_aresetn
set_property CONFIG.POLARITY ACTIVE_LOW [get_bd_ports pl_aresetn]

set m_axil [create_bd_intf_port -mode Master -vlnv xilinx.com:interface:aximm_rtl:1.0 m_axil]
set_property -dict [list \
    CONFIG.PROTOCOL AXI4LITE \
    CONFIG.ADDR_WIDTH 32 \
    CONFIG.DATA_WIDTH 32 \
    CONFIG.FREQ_HZ 100000000] $m_axil

set_property -dict [list \
    CONFIG.ASSOCIATED_BUSIF {m_axil} \
    CONFIG.ASSOCIATED_RESET {pl_aresetn}] [get_bd_ports pl_clk]

# AXI connections
connect_bd_intf_net [get_bd_intf_pins ps7/M_AXI_GP0] [get_bd_intf_pins axi_interconnect/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins axi_interconnect/M00_AXI] [get_bd_intf_pins sw_gpio/S_AXI]
connect_bd_intf_net [get_bd_intf_pins axi_interconnect/M01_AXI] [get_bd_intf_ports m_axil]

# Clocks and resets
connect_bd_net [get_bd_pins ps7/FCLK_CLK0] \
    [get_bd_pins ps7/M_AXI_GP0_ACLK] \
    [get_bd_pins axi_interconnect/ACLK] \
    [get_bd_pins axi_interconnect/S00_ACLK] \
    [get_bd_pins axi_interconnect/M00_ACLK] \
    [get_bd_pins axi_interconnect/M01_ACLK] \
    [get_bd_pins sw_gpio/s_axi_aclk] \
    [get_bd_pins reset/slowest_sync_clk] \
    [get_bd_ports pl_clk]

connect_bd_net [get_bd_pins ps7/FCLK_RESET0_N] [get_bd_pins reset/ext_reset_in]
connect_bd_net [get_bd_pins locked/dout] [get_bd_pins reset/dcm_locked]
connect_bd_net [get_bd_pins reset/interconnect_aresetn] \
    [get_bd_pins axi_interconnect/ARESETN] \
    [get_bd_pins axi_interconnect/S00_ARESETN] \
    [get_bd_pins axi_interconnect/M00_ARESETN] \
    [get_bd_pins axi_interconnect/M01_ARESETN]
connect_bd_net [get_bd_pins reset/peripheral_aresetn] \
    [get_bd_pins sw_gpio/s_axi_aresetn] \
    [get_bd_ports pl_aresetn]

# Switch input pins
connect_bd_net [get_bd_ports sws] [get_bd_pins sw_gpio/gpio_io_i]

# Address map
create_bd_addr_seg -range 0x10000 -offset 0x41200000 \
    [get_bd_addr_spaces ps7/Data] [get_bd_addr_segs sw_gpio/S_AXI/Reg] SEG_sw_gpio_Reg
create_bd_addr_seg -range 0x10000 -offset 0x43C00000 \
    [get_bd_addr_spaces ps7/Data] [get_bd_addr_segs m_axil/Reg] SEG_m_axil_Reg
