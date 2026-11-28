# Dutchman Make fragment. In the consumer's Makefile:
#
#   HERE := $(dir $(abspath $(lastword $(MAKEFILE_LIST))))
#   DUTCHMAN_PROJECTS := prj/*          # where to look for dutchman.toml (default: .)
#   include $(HERE)dutchman/dutchman.mk
#
# HERE makes the include work with make -f <path> from any folder.
#
# Targets: list generate project hw synth opt place phys_opt route bit clean
#          (sw, all and status arrive in later phases)
# Variables: PROJECT=<name>|all  ATTEMPT=<name>  DUTCHMAN_DEFAULT_PROJECT=<name>
#            DUTCHMAN_BUILD_DIR=<dir>  DUTCHMAN_PYTHON=<python>

# Both paths are absolute, so make -C / make -f from any folder behaves the same.
DUTCHMAN_DIR := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))
DUTCHMAN_ROOT ?= $(patsubst %/,%,$(dir $(abspath $(firstword $(MAKEFILE_LIST)))))
DUTCHMAN_PROJECTS ?= .
DUTCHMAN_PYTHON ?= $(shell command -v python3.12 || command -v python3.11 || command -v python3)

PROJECT ?=
ATTEMPT ?=
DUTCHMAN_DEFAULT_PROJECT ?=
DUTCHMAN_BUILD_DIR ?=

DUTCHMAN_TARGETS := list generate project hw synth opt place phys_opt route bit clean sw all status

dutchman_run = "$(DUTCHMAN_PYTHON)" "$(DUTCHMAN_DIR)/dutchman.py" $(1) \
	--root "$(DUTCHMAN_ROOT)" \
	$(foreach p,$(DUTCHMAN_PROJECTS),--search "$(p)") \
	--project "$(PROJECT)" --attempt "$(ATTEMPT)" \
	--default-project "$(DUTCHMAN_DEFAULT_PROJECT)" \
	$(if $(DUTCHMAN_BUILD_DIR),--build-dir "$(abspath $(DUTCHMAN_BUILD_DIR))")

.PHONY: $(DUTCHMAN_TARGETS)
$(DUTCHMAN_TARGETS):
	@$(call dutchman_run,$@)
