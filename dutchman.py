#!/usr/bin/env python3
"""Dutchman entry point. dutchman.mk calls this; it works from any folder."""

import os
import sys

# Write no bytecode: a preview must create no files, including __pycache__
# beside the Dutchman sources. Set before the package is imported.
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dutchman_core.execution.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
