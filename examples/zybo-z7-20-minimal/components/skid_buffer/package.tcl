# IP-specific interface metadata; the generated driver owns packaging lifecycle.
set clock_interface [ipx::get_bus_interfaces aclk -of_objects [ipx::current_core]]
if {[llength $clock_interface] != 1} { error "Expected the inferred aclk interface" }
foreach {name value} {FREQ_HZ 100000000 ASSOCIATED_BUSIF s_axis:m_axis ASSOCIATED_RESET aresetn} {
    set parameter [ipx::get_bus_parameters $name -of_objects $clock_interface]
    if {[llength $parameter] == 0} { set parameter [ipx::add_bus_parameter $name $clock_interface] }
    set_property value $value $parameter
}
