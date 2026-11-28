# Example consumer. In a real repo Dutchman is a submodule at ./dutchman and the
# include line is: include $(HERE)dutchman/dutchman.mk
HERE := $(dir $(abspath $(lastword $(MAKEFILE_LIST))))
DUTCHMAN_PROJECTS := prj/*
DUTCHMAN_DEFAULT_PROJECT := zybo_blinky
include $(HERE)../../dutchman.mk
