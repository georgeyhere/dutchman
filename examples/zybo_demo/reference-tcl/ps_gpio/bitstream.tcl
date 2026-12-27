# Dutchman stage: bitstream
# Project: ps_gpio  (<repo>/examples/zybo_demo/ps_gpio/dutchman.toml)
# Write the bitstream and final XSA from the routed checkpoint.
# Generator: dutchman_core.vivado.generate.stage_bitstream
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/ps_gpio/scripts/bitstream.tcl

################################################################################
# Setup
# Generator: dutchman_core.vivado.generate._Script.__init__
################################################################################
set_param general.maxThreads 8

################################################################################
# Input: route checkpoint
# Generator: dutchman_core.vivado.generate._open_input
################################################################################
# In a chained make hw, route left the routed design open.
if {![info exists dutchman_chain]} {
    open_checkpoint <repo>/examples/zybo_demo/build/ps_gpio/route/route.dcp
}

################################################################################
# Hook point bitstream.pre: no hooks declared
# Generator: dutchman_core.vivado.generate._Script.hooks
################################################################################

################################################################################
# Main command and products
# Generator: dutchman_core.vivado.generate.stage_bitstream
################################################################################
# Negative slack alone does not block bitstream generation; Vivado
# enforces fatal DRCs during write_bitstream.

write_bitstream -force <repo>/examples/zybo_demo/build/ps_gpio/bit/system_wrapper.bit
# The XSA carries its own copy of the bitstream (written again by this command).
write_hw_platform -fixed -include_bit -force -file <repo>/examples/zybo_demo/build/ps_gpio/bit/ps_gpio.xsa

################################################################################
# Hook point bitstream.post: no hooks declared
# Generator: dutchman_core.vivado.generate._Script.hooks
################################################################################
puts "DUTCHMAN: bitstream finished"
