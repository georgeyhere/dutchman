# Dutchman Vivado build
set dutchman_run manual
if {[info exists ::env(DUTCHMAN_RUN_ID)]} {set dutchman_run $::env(DUTCHMAN_RUN_ID)}
set_param general.maxThreads 8
set_param board.repoPaths [list <repo>/examples/zybo_demo/deps/vivado-boards/new/board_files]

# project
puts "DUTCHMAN: $dutchman_run project starting"
create_project -force ps_gpio <repo>/examples/zybo_demo/build/ps_gpio/project -part xc7z020clg400-1
set_property board_part digilentinc.com:zybo-z7-20:part0:1.2 [current_project]
# Clear prior workspace IP copies and staged sources before hooks or
# standalone IP import so changed consumer files re-import cleanly.
file delete -force <repo>/examples/zybo_demo/build/ps_gpio/project/ps_gpio.srcs/sources_1/ip
file delete -force <repo>/examples/zybo_demo/build/ps_gpio/project/ps_gpio.gen/sources_1/ip
file delete -force <repo>/examples/zybo_demo/build/ps_gpio/project/ip_staging
add_files -norecurse -fileset constrs_1 [list <repo>/examples/zybo_demo/common/constr/zybo_leds.xdc]
# Block design script (authored)
set bds_before [get_files -quiet -all *.bd]
set bd_result [source <repo>/examples/zybo_demo/ps_gpio/bd/system.tcl]
set new_bds {}
foreach f [get_files -quiet -all *.bd] {
    if {$f ni $bds_before} { lappend new_bds $f }
}
if {[llength $new_bds] == 0} {
    error "Block design script created no block design: <repo>/examples/zybo_demo/ps_gpio/bd/system.tcl"
}
foreach bd $new_bds {
    open_bd_design $bd
    validate_bd_design
    save_bd_design
    generate_target all [get_files $bd]
    add_files -norecurse -fileset sources_1 [make_wrapper -top -files [get_files $bd]]
}
set_property top system_wrapper [current_fileset]
update_compile_order -fileset sources_1
file mkdir <repo>/examples/zybo_demo/build/ps_gpio/xsa
write_hw_platform -fixed -force -file <repo>/examples/zybo_demo/build/ps_gpio/xsa/early.xsa
puts "DUTCHMAN: $dutchman_run project complete"

# synth
puts "DUTCHMAN: $dutchman_run synth starting"
update_compile_order -fileset sources_1
set run [get_runs synth_1]
file mkdir <repo>/examples/zybo_demo/build/ps_gpio/synth
reset_runs synth_1
launch_runs synth_1 -jobs 8
wait_on_runs synth_1
if {[get_property PROGRESS $run] ne "100%"} {
    error "synth_1 did not complete ([get_property STATUS $run]); see [get_property DIRECTORY $run]/runme.log"
}
# Open the linked design so the checkpoint includes IP.
open_run synth_1
write_checkpoint -force <repo>/examples/zybo_demo/build/ps_gpio/synth/synth.dcp
report_timing_summary -file <repo>/examples/zybo_demo/build/ps_gpio/synth/synth_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/ps_gpio/synth/synth_utilization.rpt
foreach rpt [list <repo>/examples/zybo_demo/build/ps_gpio/synth/synth_timing.rpt <repo>/examples/zybo_demo/build/ps_gpio/synth/synth_utilization.rpt] {
    if {![file exists $rpt]} {
        error "Required report was not written: $rpt"
    }
}
close_project
puts "DUTCHMAN: $dutchman_run synth complete"

# opt
puts "DUTCHMAN: $dutchman_run opt starting"
open_checkpoint <repo>/examples/zybo_demo/build/ps_gpio/synth/synth.dcp
file mkdir <repo>/examples/zybo_demo/build/ps_gpio/opt
opt_design
write_checkpoint -force <repo>/examples/zybo_demo/build/ps_gpio/opt/opt.dcp
report_timing_summary -file <repo>/examples/zybo_demo/build/ps_gpio/opt/opt_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/ps_gpio/opt/opt_utilization.rpt
foreach rpt [list <repo>/examples/zybo_demo/build/ps_gpio/opt/opt_timing.rpt <repo>/examples/zybo_demo/build/ps_gpio/opt/opt_utilization.rpt] {
    if {![file exists $rpt]} {
        error "Required report was not written: $rpt"
    }
}
puts "DUTCHMAN: $dutchman_run opt complete"

# place
puts "DUTCHMAN: $dutchman_run place starting"
file mkdir <repo>/examples/zybo_demo/build/ps_gpio/place
place_design -directive Default
write_checkpoint -force <repo>/examples/zybo_demo/build/ps_gpio/place/place.dcp
report_timing_summary -file <repo>/examples/zybo_demo/build/ps_gpio/place/place_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/ps_gpio/place/place_utilization.rpt
foreach rpt [list <repo>/examples/zybo_demo/build/ps_gpio/place/place_timing.rpt <repo>/examples/zybo_demo/build/ps_gpio/place/place_utilization.rpt] {
    if {![file exists $rpt]} {
        error "Required report was not written: $rpt"
    }
}
puts "DUTCHMAN: $dutchman_run place complete"

# route
puts "DUTCHMAN: $dutchman_run route starting"
file mkdir <repo>/examples/zybo_demo/build/ps_gpio/route
route_design -directive Default
write_checkpoint -force <repo>/examples/zybo_demo/build/ps_gpio/route/route.dcp
report_timing_summary -file <repo>/examples/zybo_demo/build/ps_gpio/route/route_timing.rpt
report_utilization -file <repo>/examples/zybo_demo/build/ps_gpio/route/route_utilization.rpt
report_route_status -file <repo>/examples/zybo_demo/build/ps_gpio/route/route_route_status.rpt
report_drc -file <repo>/examples/zybo_demo/build/ps_gpio/route/route_drc.rpt
foreach rpt [list <repo>/examples/zybo_demo/build/ps_gpio/route/route_timing.rpt <repo>/examples/zybo_demo/build/ps_gpio/route/route_utilization.rpt <repo>/examples/zybo_demo/build/ps_gpio/route/route_route_status.rpt <repo>/examples/zybo_demo/build/ps_gpio/route/route_drc.rpt] {
    if {![file exists $rpt]} {
        error "Required report was not written: $rpt"
    }
}
puts "DUTCHMAN: $dutchman_run route complete"

# bitstream
puts "DUTCHMAN: $dutchman_run bitstream starting"
file mkdir <repo>/examples/zybo_demo/build/ps_gpio/bit
write_bitstream -force <repo>/examples/zybo_demo/build/ps_gpio/bit/system_wrapper.bit
file mkdir <repo>/examples/zybo_demo/build/ps_gpio/bit
write_hw_platform -fixed -include_bit -force -file <repo>/examples/zybo_demo/build/ps_gpio/bit/ps_gpio.xsa
puts "DUTCHMAN: $dutchman_run bitstream complete"
