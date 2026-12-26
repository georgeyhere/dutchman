#!/usr/bin/env python3
"""Regenerate the checked-in reference Tcl for the zybo_demo example.

    python3 tools/update_reference_tcl.py          # rewrite the reference files
    python3 tools/update_reference_tcl.py --check  # exit 1 if they are out of date

The scripts are generated exactly as `make generate` would, then the repository path is replaced by <repo> so no machine path is
checked in. The reference lives in examples/zybo_demo/reference-tcl/.
"""

import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from dutchman_core.configuration.discovery import load_projects  # noqa: E402
from dutchman_core.vivado.generate import generate_all  # noqa: E402
from dutchman_core.artifacts.layout import Layout  # noqa: E402

DEMO = os.path.join(REPO, "examples", "zybo_demo")
OUT = os.path.join(DEMO, "reference-tcl")
PLACEHOLDER = "<repo>"


def reference_files():
    """Map of path relative to OUT -> script text with machine paths removed."""
    files = {}
    for project in load_projects(DEMO, ["blinky", "ps_gpio"]):
        layout = Layout(os.path.join(DEMO, "build"), project)
        for script in generate_all(layout):
            rel = os.path.relpath(script.path, os.path.join(layout.root, "scripts"))
            files[os.path.join(project.name, rel)] = script.text.replace(REPO, PLACEHOLDER)
    return files


def main(argv):
    check = "--check" in argv
    wanted = reference_files()
    stale = []
    for rel, text in sorted(wanted.items()):
        path = os.path.join(OUT, rel)
        try:
            with open(path, encoding="utf-8") as f:
                current = f.read()
        except FileNotFoundError:
            current = None
        if current != text:
            stale.append(rel)
            if not check:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
    extra = []
    for dirpath, _, names in os.walk(OUT):
        for n in names:
            rel = os.path.relpath(os.path.join(dirpath, n), OUT)
            if rel.endswith(".tcl") and rel not in wanted:
                extra.append(rel)
                if not check:
                    os.remove(os.path.join(OUT, rel))
    if check:
        if stale or extra:
            print("Reference Tcl is out of date; run python3 tools/update_reference_tcl.py",
                  *(f"  {r}" for r in stale + extra), sep="\n")
            return 1
        return 0
    print(f"{len(stale)} updated, {len(extra)} removed, {len(wanted)} files in {os.path.relpath(OUT, REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
