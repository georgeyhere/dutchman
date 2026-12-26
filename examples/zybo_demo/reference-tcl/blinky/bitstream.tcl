# Dutchman stage: bitstream
# Project: blinky  (<repo>/examples/zybo_demo/blinky/dutchman.toml)
# Write the bitstream and final XSA from the routed checkpoint.
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/blinky/scripts/bitstream.tcl

set_param general.maxThreads 4
# In a chained make hw, route left the routed design open.
if {![info exists dutchman_chain]} {
    open_checkpoint <repo>/examples/zybo_demo/build/blinky/route/route.dcp
}

# Hook point bitstream.pre: no hooks declared

# Negative slack alone does not block bitstream generation; Vivado
# enforces fatal DRCs during write_bitstream.

write_bitstream -force <repo>/examples/zybo_demo/build/blinky/bit/blinky.bit

# Hook point bitstream.post: no hooks declared
puts "DUTCHMAN: bitstream finished"
