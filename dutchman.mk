# Dutchman Make fragment. In the consumer's Makefile (works through make -C
# and make -f from any folder, including paths with spaces):
#
#   dutchman_sp := $(subst ,, )
#   dutchman_mf := $(patsubst |%,%,$(subst $(dutchman_sp),|,$(MAKEFILE_LIST)))
#   DUTCHMAN_ROOT := $(subst |,$(dutchman_sp),$(patsubst %/,%,$(dir $(abspath \
#       $(if $(filter /%,$(dutchman_mf)),,$(subst $(dutchman_sp),|,$(CURDIR))/)$(dutchman_mf)))))
#   DUTCHMAN_PROJECTS := prj/*          # where to look for dutchman.toml (default: .)
#   include $(subst $(dutchman_sp),\ ,$(DUTCHMAN_ROOT))/dutchman/dutchman.mk
#
# Keep those lines first, before any other include. They read the consumer
# Makefile's own path from MAKEFILE_LIST with spaces protected, since Make's
# path functions split words on spaces.
#
# Targets: list check tcl (alias generate) project synth opt place phys_opt
#          route bit hw clean   (sw, all and status arrive in later phases)
# Variables: PROJECT=<name>|all  DUTCHMAN_DEFAULT_PROJECT=<name>
#            DUTCHMAN_BUILD_DIR=<dir>  DCP=<file>  XSA=<file>  GOAL=<goal>
#            DRYRUN=1  DUTCHMAN_PYTHON=<python>
# Relative DCP=, XSA= and DUTCHMAN_BUILD_DIR resolve from make's working
# folder: where make was started, or the -C folder with make -C (the same
# rule make uses for -f). PWD is never used. Absolute paths always work, and
# DUTCHMAN_CALLER_DIR=<dir> overrides the folder.
#
# DRYRUN=<anything but empty or 0> previews the command: Python resolves and
# validates it, prints its decisions and writes nothing. ATTEMPT is obsolete
# and rejected whenever it is set, even empty, also from the environment.

dutchman_sp := $(subst ,, )
dutchman_enc = $(subst $(dutchman_sp),|,$(1))
dutchman_dec = $(subst |,$(dutchman_sp),$(1))
# A MAKEFILE_LIST entry ($(1) is firstword or lastword) that may contain
# spaces. Entries are joined by single spaces, so the plain word is used when
# it names a file; otherwise the entries are split where an absolute path starts.
dutchman_isfile = $(and $(wildcard $(1)),$(if $(wildcard $(1)/.),,yes))
dutchman_split = $(subst |/, /,$(patsubst |%,%,$(call dutchman_enc,$(MAKEFILE_LIST))))
dutchman_plain = $(call $(1),$(MAKEFILE_LIST))
dutchman_entry = $(if $(call dutchman_isfile,$(call dutchman_plain,$(1))),$(call dutchman_plain,$(1)),$(call dutchman_dec,$(call $(1),$(dutchman_split))))
# The absolute folder of a path that may contain spaces.
dutchman_rel = $(if $(filter /%,$(1)),,$(call dutchman_enc,$(CURDIR))/)
dutchman_absdir = $(call dutchman_dec,$(patsubst %/,%,$(dir $(abspath $(call dutchman_rel,$(1))$(call dutchman_enc,$(1))))))

DUTCHMAN_DIR := $(call dutchman_absdir,$(call dutchman_entry,lastword))
DUTCHMAN_ROOT ?= $(call dutchman_absdir,$(call dutchman_entry,firstword))
DUTCHMAN_PROJECTS ?= .
DUTCHMAN_PYTHON ?= $(shell command -v python3.12 || command -v python3.11 || command -v python3)
# The folder relative DCP=, XSA= and DUTCHMAN_BUILD_DIR resolve from: make's
# own working folder, CURDIR. That is the folder make was started in, or the
# -C folder when -C is given (make resolves -f the same way). CURDIR comes
# from the process's real working folder, so it cannot go stale the way an
# inherited PWD can. Set DUTCHMAN_CALLER_DIR to override it.
DUTCHMAN_CALLER_DIR ?= $(CURDIR)

PROJECT ?=
DUTCHMAN_DEFAULT_PROJECT ?=
DUTCHMAN_BUILD_DIR ?=

# Request selectors count only when set on the command line or in a Makefile,
# so an unrelated environment variable such as TEST or SEED cannot change a
# build. ATTEMPT is the exception: Phase 1 honoured it from the environment,
# so it is always passed on and rejected.
DUTCHMAN_SELECTORS := DCP XSA GOAL SIM TEST REGRESSION SEED SIMULATOR WAVES
dutchman_arg = $(if $(filter environment%,$(origin $(1))),,$($(1)))

DUTCHMAN_TARGETS := list check tcl generate project hw synth opt place phys_opt route bit clean \
	sw all status

dutchman_q = '$(subst ','\'',$(1))'
# PYTHONDONTWRITEBYTECODE: a preview writes no files, not even __pycache__.
dutchman_run = PYTHONDONTWRITEBYTECODE=1 $(call dutchman_q,$(DUTCHMAN_PYTHON)) $(call dutchman_q,$(DUTCHMAN_DIR)/dutchman.py) $(1) \
	--root $(call dutchman_q,$(DUTCHMAN_ROOT)) \
	--caller-dir $(call dutchman_q,$(DUTCHMAN_CALLER_DIR)) \
	$(foreach p,$(DUTCHMAN_PROJECTS),--search $(call dutchman_q,$(p))) \
	--project $(call dutchman_q,$(PROJECT)) \
	--default-project $(call dutchman_q,$(DUTCHMAN_DEFAULT_PROJECT)) \
	$(if $(DUTCHMAN_BUILD_DIR),--build-dir $(call dutchman_q,$(DUTCHMAN_BUILD_DIR))) \
	$(if $(filter undefined,$(origin ATTEMPT)),,--attempt $(call dutchman_q,$(ATTEMPT))) \
	$(foreach v,$(DUTCHMAN_SELECTORS),$(if $(call dutchman_arg,$(v)),--selector $(call dutchman_q,$(v)=$(call dutchman_arg,$(v))))) \
	$(if $(filter-out 0,$(DRYRUN)),--dry-run)

.PHONY: $(DUTCHMAN_TARGETS)
$(DUTCHMAN_TARGETS):
	@$(call dutchman_run,$@)
