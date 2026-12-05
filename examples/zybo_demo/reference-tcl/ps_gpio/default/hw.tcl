# Dutchman: make hw in one Vivado session (attempt default)
# Project: ps_gpio  (<repo>/examples/zybo_demo/ps_gpio/dutchman.toml)
# Runs each stage script in order. Each still writes its checkpoint; the
# design stays open between stages instead of being closed and reopened,
# except that opt opens the synth checkpoint (see synth.tcl).
# Set [build] hw_session = "per_stage" to run one process per stage.
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/ps_gpio/scripts/default/hw.tcl

set dutchman_chain 1
puts "DUTCHMAN: project starting"
source -notrace <repo>/examples/zybo_demo/build/ps_gpio/scripts/project.tcl
puts "DUTCHMAN: synth starting"
source -notrace <repo>/examples/zybo_demo/build/ps_gpio/scripts/synth.tcl
puts "DUTCHMAN: opt starting"
source -notrace <repo>/examples/zybo_demo/build/ps_gpio/scripts/opt.tcl
puts "DUTCHMAN: place starting"
source -notrace <repo>/examples/zybo_demo/build/ps_gpio/scripts/default/place.tcl
puts "DUTCHMAN: route starting"
source -notrace <repo>/examples/zybo_demo/build/ps_gpio/scripts/default/route.tcl
puts "DUTCHMAN: bitstream starting"
source -notrace <repo>/examples/zybo_demo/build/ps_gpio/scripts/default/bitstream.tcl
puts "DUTCHMAN: hw finished"
