# Dutchman stage: bitstream (attempt default)
# Project: ps_gpio  (<repo>/examples/zybo_demo/ps_gpio/dutchman.toml)
# Write the bitstream and final XSA from the routed checkpoint.
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/ps_gpio/scripts/default/bitstream.tcl

set_param general.maxThreads 8
# In a chained make hw, route left the routed design open.
if {![info exists dutchman_chain]} {
    open_checkpoint <repo>/examples/zybo_demo/build/ps_gpio/attempts/default/route.dcp
}

# Hook point bitstream.pre: no hooks declared

# Timing gate: [quality] require_timing_met = true
set wns [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -setup]]
set whs [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -hold]]
if {$wns eq "" || $whs eq ""} {
    error "No constrained timing paths; cannot check timing. Add clock constraints or set require_timing_met = false."
}
if {$wns < 0 || $whs < 0} {
    error "Timing not met: WNS $wns ns, WHS $whs ns. See <repo>/examples/zybo_demo/build/ps_gpio/attempts/default/route_timing.rpt"
}

write_bitstream -force <repo>/examples/zybo_demo/build/ps_gpio/attempts/default/system_wrapper.bit
# The XSA carries its own copy of the bitstream (written again by this command).
write_hw_platform -fixed -include_bit -force -file <repo>/examples/zybo_demo/build/ps_gpio/attempts/default/ps_gpio.xsa

# Hook point bitstream.post: no hooks declared
puts "DUTCHMAN: bitstream finished"
