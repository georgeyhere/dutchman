"""Sphinx configuration for the Dutchman documentation (local builds and Read the Docs)."""

import os
import sys

# Make the dutchman package importable for autodoc without installing it.
sys.path.insert(0, os.path.abspath(".."))

import dutchman  # noqa: E402

project = "Dutchman"
author = "Dutchman contributors"
copyright = "2026, Dutchman contributors"
release = dutchman.__version__
version = release

extensions = [
    "myst_parser",
    "sphinx.ext.autodoc",
    "sphinx.ext.viewcode",
    "sphinxcontrib.mermaid",
    "sphinx_copybutton",
]

source_suffix = {".md": "markdown", ".rst": "restructuredtext"}
root_doc = "index"
exclude_patterns = ["_build", "requirements.txt", "plan.md"]

myst_enable_extensions = ["colon_fence", "deflist"]
myst_heading_anchors = 3
myst_fence_as_directive = ["mermaid"]

copybutton_prompt_text = r"\$ "
copybutton_prompt_is_regexp = True

autodoc_member_order = "bysource"
autodoc_default_options = {"members": True, "undoc-members": False, "show-inheritance": True}

html_theme = "furo"
html_title = f"Dutchman {release}"
html_theme_options = {
    "source_repository": "https://github.com/georgeyhere/dutchman",
    "source_branch": "main",
    "source_directory": "docs/",
}
html_static_path = ["_static"]
pygments_style = "friendly"
pygments_dark_style = "monokai"
