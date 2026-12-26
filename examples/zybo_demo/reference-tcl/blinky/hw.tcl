# Dutchman: make hw in one Vivado session
# Project: blinky  (<repo>/examples/zybo_demo/blinky/dutchman.toml)
# Runs each stage script in order. Each still writes its checkpoint; the
# design stays open between stages instead of being closed and reopened,
# except that opt opens the synth checkpoint (see synth.tcl).
# Set [build] hw_session = "per_stage" to run one process per stage.
#
# Generated from the project config; edit dutchman.toml, not this file.
# Rerun by hand from any folder:
#   vivado -mode batch -notrace -source <repo>/examples/zybo_demo/build/blinky/scripts/hw.tcl

set dutchman_chain 1
puts "DUTCHMAN: project starting"
source -notrace <repo>/examples/zybo_demo/build/blinky/scripts/project.tcl
puts "DUTCHMAN: synth starting"
source -notrace <repo>/examples/zybo_demo/build/blinky/scripts/synth.tcl
puts "DUTCHMAN: opt starting"
source -notrace <repo>/examples/zybo_demo/build/blinky/scripts/opt.tcl
puts "DUTCHMAN: place starting"
source -notrace <repo>/examples/zybo_demo/build/blinky/scripts/place.tcl
puts "DUTCHMAN: phys_opt starting"
source -notrace <repo>/examples/zybo_demo/build/blinky/scripts/phys_opt.tcl
puts "DUTCHMAN: route starting"
source -notrace <repo>/examples/zybo_demo/build/blinky/scripts/route.tcl
puts "DUTCHMAN: bitstream starting"
source -notrace <repo>/examples/zybo_demo/build/blinky/scripts/bitstream.tcl
puts "DUTCHMAN: hw finished"
