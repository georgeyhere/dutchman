# Example consumer repo with four Zybo Z7-20 demos sharing common/ files.
# The first line is the consumer bootstrap from the dutchman.mk header: it
# includes dutchman.mk relative to this Makefile's own folder, read from
# MAKEFILE_LIST with spaces protected, so make -C and make -f work from any
# folder, including paths with spaces. In a real repo Dutchman is a submodule
# at ./dutchman and the line ends in dutchman/dutchman.mk instead.
include $(subst |,\ ,$(dir $(patsubst |%,%,$(subst $() ,|,$(MAKEFILE_LIST)))))../../dutchman.mk
PROJECTS := blinky ps_gpio rtl_ip ps_custom_ip
DEFAULT_PROJECT := blinky
