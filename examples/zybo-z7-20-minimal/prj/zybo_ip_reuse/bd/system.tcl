# Shared reference topology plus an instantiated published source-IP package.
source [file normalize [file join [file dirname [info script]] ../../zybo_minimal/bd/system.tcl]]
set buffer [create_bd_cell -type ip -vlnv george:user:skid_buffer:1.0 skid_inst]
set zero [create_bd_cell -type ip -vlnv xilinx.com:ip:xlconstant:1.1 zero]
set_property -dict [list CONFIG.CONST_VAL 0 CONFIG.CONST_WIDTH 8] $zero
set inactive [create_bd_cell -type ip -vlnv xilinx.com:ip:xlconstant:1.1 inactive]
set_property CONFIG.CONST_VAL 0 $inactive
connect_bd_net [get_bd_pins ps7/FCLK_CLK0] [get_bd_pins skid_inst/aclk]
connect_bd_net [get_bd_pins reset/peripheral_aresetn] [get_bd_pins skid_inst/aresetn]
connect_bd_net [get_bd_pins zero/dout] [get_bd_pins skid_inst/s_axis_tdata]
connect_bd_net [get_bd_pins inactive/dout] [get_bd_pins skid_inst/s_axis_tvalid]
connect_bd_net [get_bd_pins locked/dout] [get_bd_pins skid_inst/m_axis_tready]
