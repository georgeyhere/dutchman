"""Dutchman: a headless, modular build flow for Xilinx FPGA and SoC projects."""

import os

__version__ = "0.1.0.dev0"


def checkout_root():
    """Return the Dutchman checkout: the folder holding this package, dutchman.py and dutchman.mk.

    Derived from this top-level package, so it stays correct at any module depth.
    """
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
