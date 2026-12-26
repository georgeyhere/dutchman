# Example consumer repo with two Zybo Z7-20 demos sharing common/ files.
# In a real repo Dutchman is a submodule at ./dutchman and the include line is:
#   include $(subst $(dutchman_sp),\ ,$(HERE)dutchman/dutchman.mk)
# The space-safe idiom documented in the dutchman.mk header: Make's path
# functions split words on spaces, so this Makefile's own path is read from
# MAKEFILE_LIST with spaces encoded as |, and the include escapes the spaces
# Make would otherwise split on. HERE is this folder with a trailing slash and
# may contain spaces.
dutchman_sp := $(subst ,, )
dutchman_mf := $(patsubst |%,%,$(subst $(dutchman_sp),|,$(MAKEFILE_LIST)))
HERE := $(subst |,$(dutchman_sp),$(dir $(abspath \
    $(if $(filter /%,$(dutchman_mf)),,$(subst $(dutchman_sp),|,$(CURDIR))/)$(dutchman_mf))))
DUTCHMAN_PROJECTS := blinky ps_gpio
DUTCHMAN_DEFAULT_PROJECT := blinky
include $(subst $(dutchman_sp),\ ,$(HERE)../../dutchman.mk)
