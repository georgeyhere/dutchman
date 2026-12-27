# Dutchman Make fragment: the consumer interface. Every target becomes one
# dutchman.py call; Python resolves, validates and runs the request.
#
# For make in the consumer root or make -C <root>, use:
#
#   include dutchman/dutchman.mk
#   DUTCHMAN_PROJECTS := prj/*
#
# If callers also use make -f from other folders, use this instead at the
# top of the consumer Makefile, including for paths with spaces and apostrophes:
#
#   include $(subst |,\ ,$(dir $(patsubst |%,%,$(subst $() ,|,$(MAKEFILE_LIST)))))dutchman/dutchman.mk
#   DUTCHMAN_PROJECTS := prj/*          # where to look for dutchman.toml (default: .)
#
# The include reads the Makefile's own path from MAKEFILE_LIST with spaces
# encoded as |, since Make's path functions split words on spaces, and
# escapes them again for include. Settings may sit above or below it. A
# Makefile that is itself included by another one sets DUTCHMAN_ROOT and
# includes dutchman.mk by a path its includer can resolve.
#
# Targets:   list generate project synth opt place phys_opt route bit hw clean help
# Variables: PROJECT=<name>|all  DUTCHMAN_DEFAULT_PROJECT=<name>
#            DUTCHMAN_ROOT=<dir>  DUTCHMAN_PROJECTS=<patterns>
#            DUTCHMAN_BUILD_DIR=<dir>  DCP=<file>  XSA=<file>
#            DRYRUN=1  DUTCHMAN_PYTHON=<python>  DUTCHMAN_CALLER_DIR=<dir>
#
# Relative DCP=, XSA= and DUTCHMAN_BUILD_DIR resolve from make's working
# folder: where make was started, or the -C folder with make -C (the same
# rule make uses for -f). PWD is never used. Absolute paths always work, and
# DUTCHMAN_CALLER_DIR=<dir> overrides the folder.
#
# DRYRUN=<anything but empty or 0> previews the command: Python resolves and
# validates it, shows its stages or file changes and writes nothing. ATTEMPT is obsolete and
# rejected whenever it is set, even empty, also from the environment.
#
# Paths must not contain |, which this file uses to carry spaces; such paths
# can misresolve without a diagnostic.

# ---------------------------------------------------------------------------
# Path resolution
#
# DUTCHMAN_DIR is the folder holding this file and dutchman.py. The default
# DUTCHMAN_ROOT is the folder of the top-level Makefile. Both come from
# MAKEFILE_LIST, so they are read here, before anything else is included.
#
# MAKEFILE_LIST joins its entries with single spaces and an entry may itself
# contain spaces, so an entry's boundary is found by asking which run of the
# text names an existing file. The list is carried with every space encoded
# as | and cut into pieces after each |. Rejoining a run of pieces without
# separators gives each candidate exactly, repeated spaces included. This
# file is a candidate at the end of the list that names a file with
# dutchman.py beside it; the top-level Makefile is a candidate at its start
# that names a file. Relative entries name files from CURDIR, as make read
# them, and the probe escapes glob characters so names are taken literally.
#
# A file whose name happens to span two entries is a candidate too, and
# MAKEFILE_LIST keeps no other record of where entries end. So exactly one
# candidate must remain: none, or more than one, stops with a diagnostic
# instead of a guess. The root check runs only if DUTCHMAN_ROOT is not set.
# Paths containing | are unsupported and are not always diagnosed.
# ---------------------------------------------------------------------------

dutchman_sp := $(subst ,, )
dutchman_enc = $(subst $(dutchman_sp),|,$(1))
dutchman_dec = $(subst |,$(dutchman_sp),$(1))
dutchman_show = $(foreach c,$(1),'$(call dutchman_dec,$(c))')

dutchman_pieces := $(subst |,| ,$(patsubst |%,%,$(call dutchman_enc,$(MAKEFILE_LIST))))
dutchman_join = $(subst $(dutchman_sp),,$(1))
# Candidates: drop pieces from the front, or from the back.
dutchman_suffixes = $(if $(1),$(call dutchman_join,$(1)) $(call dutchman_suffixes,$(wordlist 2,$(words $(1)),$(1))))
dutchman_prefixes = $(if $(1),$(patsubst %|,%,$(call dutchman_join,$(1))) $(call dutchman_prefixes,$(wordlist 2,$(words $(1)),x $(1))))
# An encoded path as a literal wildcard pattern: spaces and glob characters escaped.
dutchman_literal = $(subst [,\[,$(subst ?,\?,$(subst *,\*,$(subst |,\ ,$(1)))))
dutchman_isfile = $(and $(wildcard $(call dutchman_literal,$(1))),$(if $(wildcard $(call dutchman_literal,$(1))/.),,yes))
dutchman_files = $(strip $(foreach c,$(1),$(if $(call dutchman_isfile,$(c)),$(c))))
dutchman_beside_py = $(strip $(foreach c,$(1),$(if $(call dutchman_isfile,$(dir $(c))dutchman.py),$(c))))
# The absolute folder of an encoded path; the result has its spaces back.
dutchman_absdir = $(call dutchman_dec,$(patsubst %/,%,$(dir $(abspath \
	$(if $(filter /%,$(1)),,$(call dutchman_enc,$(CURDIR))/)$(1)))))

dutchman_self := $(call dutchman_beside_py,$(call dutchman_files,$(call dutchman_suffixes,$(dutchman_pieces))))
dutchman_top := $(call dutchman_files,$(call dutchman_prefixes,$(dutchman_pieces)))

$(if $(dutchman_self),,$(error dutchman.mk: cannot find its own path, beside dutchman.py, \
	in MAKEFILE_LIST: $(MAKEFILE_LIST). Keep dutchman.py beside dutchman.mk))
$(if $(word 2,$(dutchman_self)),$(error dutchman.mk: MAKEFILE_LIST does not say which of \
	$(call dutchman_show,$(dutchman_self)) is this file. Include dutchman.mk by a path \
	that names only one of them, such as one without spaces))

DUTCHMAN_DIR := $(call dutchman_absdir,$(dutchman_self))

# The default root, checked only when it is used.
dutchman_root_remedy = Set DUTCHMAN_ROOT to the consumer root explicitly
dutchman_default_root = $(if $(word 2,$(dutchman_top)),$(error dutchman.mk: MAKEFILE_LIST \
	does not say which of $(call dutchman_show,$(dutchman_top)) is the top-level Makefile. \
	$(dutchman_root_remedy)),$(if $(dutchman_top),$(call dutchman_absdir,$(dutchman_top)),$(error \
	dutchman.mk: cannot find the top-level Makefile in MAKEFILE_LIST: $(MAKEFILE_LIST). \
	$(dutchman_root_remedy))))

# ---------------------------------------------------------------------------
# Defaults. A consumer may set any of these before or after the include, or
# on the command line.
# ---------------------------------------------------------------------------

DUTCHMAN_ROOT ?= $(dutchman_default_root)
DUTCHMAN_PROJECTS ?= .
DUTCHMAN_PYTHON ?= $(shell command -v python3.12 || command -v python3.11 || command -v python3)
# CURDIR is make's own working folder: where make was started, or the -C
# folder. It comes from the process's real working folder, so it cannot go
# stale the way an inherited PWD can.
DUTCHMAN_CALLER_DIR ?= $(CURDIR)
PROJECT ?=
DUTCHMAN_DEFAULT_PROJECT ?=
DUTCHMAN_BUILD_DIR ?=

# ---------------------------------------------------------------------------
# Selectors. A request selector counts only when set on the command line or
# in a Makefile, so an unrelated environment variable such as TEST or SEED
# cannot change a build. Python validates which selectors a command accepts.
# ATTEMPT is the exception: Phase 1 honoured it from the environment, so any
# ATTEMPT, even empty, is passed on for Python to reject.
# ---------------------------------------------------------------------------

DUTCHMAN_SELECTORS := DCP XSA SIM TEST REGRESSION SEED SIMULATOR WAVES
dutchman_selector = $(if $(filter environment%,$(origin $(1))),,$($(1)))
dutchman_attempt_set = $(if $(filter undefined,$(origin ATTEMPT)),,yes)

# ---------------------------------------------------------------------------
# Quoting. Every value reaches the shell as one single-quoted word.
# ---------------------------------------------------------------------------

dutchman_q = '$(subst ','\'',$(1))'

# ---------------------------------------------------------------------------
# Dispatch. Each target is one dutchman.py call. PYTHONDONTWRITEBYTECODE: a
# preview writes no files, not even __pycache__.
# ---------------------------------------------------------------------------

DUTCHMAN_TARGETS := list generate project hw synth opt place phys_opt route bit clean

dutchman_run = PYTHONDONTWRITEBYTECODE=1 $(call dutchman_q,$(DUTCHMAN_PYTHON)) $(call dutchman_q,$(DUTCHMAN_DIR)/dutchman.py) $(1) \
	--root $(call dutchman_q,$(DUTCHMAN_ROOT)) \
	--caller-dir $(call dutchman_q,$(DUTCHMAN_CALLER_DIR)) \
	$(foreach p,$(DUTCHMAN_PROJECTS),--search $(call dutchman_q,$(p))) \
	--project $(call dutchman_q,$(PROJECT)) \
	--default-project $(call dutchman_q,$(DUTCHMAN_DEFAULT_PROJECT)) \
	$(if $(DUTCHMAN_BUILD_DIR),--build-dir $(call dutchman_q,$(DUTCHMAN_BUILD_DIR))) \
	$(if $(dutchman_attempt_set),--attempt $(call dutchman_q,$(ATTEMPT))) \
	$(foreach v,$(DUTCHMAN_SELECTORS),$(if $(call dutchman_selector,$(v)),--selector $(call dutchman_q,$(v)=$(call dutchman_selector,$(v))))) \
	$(if $(filter-out 0,$(DRYRUN)),--dry-run)

.PHONY: $(DUTCHMAN_TARGETS)
$(DUTCHMAN_TARGETS):
	@$(call dutchman_run,$@)

# ---------------------------------------------------------------------------
# Help. Printed by make itself, so it works without Python or Vivado.
# ---------------------------------------------------------------------------

define dutchman_help
Usage: make <target> [FLAG=value ...]

project through bit each run one stage, continuing from the previous stage's result.

list
  List the projects and any problems in their dutchman.toml.
  Flags:    none
  Examples: make list

hw
  Run every enabled stage, from project through bit.
  Flags:    PROJECT  DRYRUN  DUTCHMAN_BUILD_DIR
  Examples: make hw
            make hw DRYRUN=1
            make hw PROJECT=all
            make hw PROJECT=my_design DUTCHMAN_BUILD_DIR=build/experiment

project
  Create the Vivado project.
  Flags:    PROJECT  DRYRUN  DUTCHMAN_BUILD_DIR
  Examples: make project PROJECT=my_design

synth
  Synthesize the project.
  Flags:    PROJECT  DRYRUN  DUTCHMAN_BUILD_DIR
  Examples: make synth PROJECT=my_design

opt
  Optimize the synthesized netlist.
  Flags:    PROJECT  DRYRUN  DUTCHMAN_BUILD_DIR  DCP
  Examples: make opt PROJECT=my_design
            make opt PROJECT=my_design DCP=/path/to/synth.dcp

place
  Place the optimized design.
  Flags:    PROJECT  DRYRUN  DUTCHMAN_BUILD_DIR  DCP
  Examples: make place PROJECT=my_design
            make place PROJECT=my_design DCP=/path/to/opt.dcp

phys_opt
  Optimize the placed design. Must be enabled in dutchman.toml to use DCP.
  Flags:    PROJECT  DRYRUN  DUTCHMAN_BUILD_DIR  DCP
  Examples: make phys_opt PROJECT=my_design
            make phys_opt PROJECT=my_design DCP=/path/to/place.dcp

route
  Route the design and report timing.
  Flags:    PROJECT  DRYRUN  DUTCHMAN_BUILD_DIR  DCP
  Examples: make route PROJECT=my_design
            make route PROJECT=my_design DCP=/path/to/place.dcp

bit
  Write the bitstream from the routed design.
  Flags:    PROJECT  DRYRUN  DUTCHMAN_BUILD_DIR  DCP
  Examples: make bit PROJECT=my_design
            make bit PROJECT=my_design DCP=/path/to/route.dcp

generate
  Write the stage Tcl scripts without running Vivado.
  Flags:    PROJECT  DRYRUN  DUTCHMAN_BUILD_DIR
  Examples: make generate PROJECT=my_design

clean
  Remove a project's build output.
  Flags:    PROJECT  DRYRUN  DUTCHMAN_BUILD_DIR
  Examples: make clean PROJECT=my_design DRYRUN=1
            make clean PROJECT=my_design

help
  Show this text.
  Flags:    none
  Examples: make help

Flags
  PROJECT=<name>|all        Which project. Optional with one project or a default.
  DRYRUN=1                  Show what would happen and change nothing.
  DUTCHMAN_BUILD_DIR=<dir>  Build somewhere other than ./build, to keep a second result.
  DCP=<file>                Start from this checkpoint instead. One project only.
endef

.PHONY: help
help:
	@:$(info $(dutchman_help))
