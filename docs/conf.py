"""Sphinx configuration for the Dutchman documentation (local builds and Read the Docs)."""

import os
import sys

# Make the dutchman_core package importable for autodoc without installing it.
sys.path.insert(0, os.path.abspath(".."))

import dutchman_core  # noqa: E402

project = "Dutchman"
author = "Dutchman contributors"
copyright = "2026, Dutchman contributors"
release = dutchman_core.__version__
version = release

extensions = [
    "myst_parser",
    "sphinx.ext.autodoc",
    "sphinx.ext.viewcode",
    "sphinxcontrib.mermaid",
]

source_suffix = {".md": "markdown", ".rst": "restructuredtext"}
root_doc = "index"
exclude_patterns = ["_build", "requirements.txt"]

myst_enable_extensions = ["colon_fence", "deflist"]
myst_heading_anchors = 3
myst_fence_as_directive = ["mermaid"]

autodoc_member_order = "bysource"
autodoc_default_options = {"members": True, "undoc-members": False, "show-inheritance": True}

html_theme = "furo"
html_title = f"Dutchman {release}"
html_static_path = ["_static"]
pygments_style = "friendly"
pygments_dark_style = "monokai"
