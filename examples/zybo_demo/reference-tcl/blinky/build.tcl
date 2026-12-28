# Dutchman Vivado build
set dutchman_run manual
if {[info exists ::env(DUTCHMAN_RUN_ID)]} {set dutchman_run $::env(DUTCHMAN_RUN_ID)}
set_param general.maxThreads 4

# project
puts "DUTCHMAN: $dutchman_run project starting"
create_project -force blinky <repo>/examples/zybo_demo/build/blinky/project -part xc7z020clg400-1
# Clear prior workspace IP copies and staged sources before hooks or
# standalone IP import so changed consumer files re-import cleanly.
file delete -force <repo>/examples/zybo_demo/build/blinky/project/blinky.srcs/sources_1/ip
file delete -force <repo>/examples/zybo_demo/build/blinky/project/blinky.gen/sources_1/ip
file delete -force <repo>/examples/zybo_demo/build/blinky/project/ip_staging
add_files -norecurse -fileset sources_1 [list <repo>/examples/zybo_demo/blinky/rtl/blinky.sv]
add_files -norecurse -fileset constrs_1 [list <repo>/examples/zybo_demo/blinky/constr/clock.xdc <repo>/examples/zybo_demo/common/constr/zybo_leds.xdc]
set_property top blinky [current_fileset]
update_compile_order -fileset sources_1
puts "DUTCHMAN: $dutchman_run project complete"

# synth
puts "DUTCHMAN: $dutchman_run synth starting"
update_compile_order -fileset sources_1
set run [get_runs synth_1]
set_property STEPS.SYNTH_DESIGN.ARGS.DIRECTIVE Default $run
set_property STEPS.SYNTH_DESIGN.ARGS.FLATTEN_HIERARCHY rebuilt $run
file mkdir <repo>/examples/zybo_demo/build/blinky/synth
reset_runs synth_1
launch_runs synth_1 -jobs 4
wait_on_runs synth_1
if {[get_property PROGRESS $run] ne "100%"} {
    error "synth_1 did not complete ([get_property STATUS $run]); see [get_property DIRECTORY $run]/runme.log"
}
# Open the linked design so the checkpoint includes IP.
open_run synth_1
write_checkpoint -force <repo>/examples/zybo_demo/build/blinky/synth/synth.dcp
report_timing_summary -file <repo>/examples/zybo_demo/build/blinky/synth/synth_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/blinky/synth/synth_utilization.rpt
foreach rpt [list <repo>/examples/zybo_demo/build/blinky/synth/synth_timing.rpt <repo>/examples/zybo_demo/build/blinky/synth/synth_utilization.rpt] {
    if {![file exists $rpt]} {
        error "Required report was not written: $rpt"
    }
}
close_project
puts "DUTCHMAN: $dutchman_run synth complete"

# opt
puts "DUTCHMAN: $dutchman_run opt starting"
open_checkpoint <repo>/examples/zybo_demo/build/blinky/synth/synth.dcp
file mkdir <repo>/examples/zybo_demo/build/blinky/opt
opt_design
write_checkpoint -force <repo>/examples/zybo_demo/build/blinky/opt/opt.dcp
report_timing_summary -file <repo>/examples/zybo_demo/build/blinky/opt/opt_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/blinky/opt/opt_utilization.rpt
foreach rpt [list <repo>/examples/zybo_demo/build/blinky/opt/opt_timing.rpt <repo>/examples/zybo_demo/build/blinky/opt/opt_utilization.rpt] {
    if {![file exists $rpt]} {
        error "Required report was not written: $rpt"
    }
}
puts "DUTCHMAN: $dutchman_run opt complete"

# place
puts "DUTCHMAN: $dutchman_run place starting"
source <repo>/examples/zybo_demo/blinky/timing/report_before_place.tcl
file mkdir <repo>/examples/zybo_demo/build/blinky/place
place_design -directive ExtraNetDelay_high
write_checkpoint -force <repo>/examples/zybo_demo/build/blinky/place/place.dcp
report_timing_summary -file <repo>/examples/zybo_demo/build/blinky/place/place_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/blinky/place/place_utilization.rpt
foreach rpt [list <repo>/examples/zybo_demo/build/blinky/place/place_timing.rpt <repo>/examples/zybo_demo/build/blinky/place/place_utilization.rpt] {
    if {![file exists $rpt]} {
        error "Required report was not written: $rpt"
    }
}
puts "DUTCHMAN: $dutchman_run place complete"

# phys_opt
puts "DUTCHMAN: $dutchman_run phys_opt starting"
file mkdir <repo>/examples/zybo_demo/build/blinky/phys_opt
phys_opt_design -directive Explore
write_checkpoint -force <repo>/examples/zybo_demo/build/blinky/phys_opt/phys_opt.dcp
report_timing_summary -file <repo>/examples/zybo_demo/build/blinky/phys_opt/phys_opt_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/blinky/phys_opt/phys_opt_utilization.rpt
foreach rpt [list <repo>/examples/zybo_demo/build/blinky/phys_opt/phys_opt_timing.rpt <repo>/examples/zybo_demo/build/blinky/phys_opt/phys_opt_utilization.rpt] {
    if {![file exists $rpt]} {
        error "Required report was not written: $rpt"
    }
}
puts "DUTCHMAN: $dutchman_run phys_opt complete"

# route
puts "DUTCHMAN: $dutchman_run route starting"
file mkdir <repo>/examples/zybo_demo/build/blinky/route
route_design
write_checkpoint -force <repo>/examples/zybo_demo/build/blinky/route/route.dcp
report_timing_summary -file <repo>/examples/zybo_demo/build/blinky/route/route_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/blinky/route/route_utilization.rpt
report_route_status -file <repo>/examples/zybo_demo/build/blinky/route/route_route_status.rpt
report_drc -file <repo>/examples/zybo_demo/build/blinky/route/route_drc.rpt
foreach rpt [list <repo>/examples/zybo_demo/build/blinky/route/route_timing.rpt <repo>/examples/zybo_demo/build/blinky/route/route_utilization.rpt <repo>/examples/zybo_demo/build/blinky/route/route_route_status.rpt <repo>/examples/zybo_demo/build/blinky/route/route_drc.rpt] {
    if {![file exists $rpt]} {
        error "Required report was not written: $rpt"
    }
}
puts "DUTCHMAN: $dutchman_run route complete"

# bitstream
puts "DUTCHMAN: $dutchman_run bitstream starting"
file mkdir <repo>/examples/zybo_demo/build/blinky/bit
write_bitstream -force <repo>/examples/zybo_demo/build/blinky/bit/blinky.bit
puts "DUTCHMAN: $dutchman_run bitstream complete"
