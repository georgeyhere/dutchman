# Example consumer repo with two Zybo Z7-20 demos sharing common/ files.
# In a real repo Dutchman is a submodule at ./dutchman and the include line is:
#   include $(HERE)dutchman/dutchman.mk
HERE := $(dir $(abspath $(lastword $(MAKEFILE_LIST))))
DUTCHMAN_PROJECTS := blinky ps_gpio
DUTCHMAN_DEFAULT_PROJECT := blinky
include $(HERE)../../dutchman.mk
