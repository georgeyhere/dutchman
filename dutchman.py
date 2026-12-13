#!/usr/bin/env python3
"""Dutchman entry point. dutchman.mk calls this; it works from any folder."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dutchman.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
