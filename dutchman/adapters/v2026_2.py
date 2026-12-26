"""Vivado and Vitis 2026.2, qualified on the-closet by the zybo_demo builds.

Checkpoint checks follow the 2N native evidence (Vivado v2026.2, blinky,
Datashard mem-6a339a3616324956ab08ba7b4520226f):

* A plain open_checkpoint of a DCP for another part succeeds silently, so the
  part must be compared explicitly: get_property PART [current_design].
  Never pass -part to open_checkpoint for a check.
* Physical state comes from report_route_status -boolean_check PLACED_FULLY
  and ROUTED_FULLY: synth/opt 0/0, place/phys_opt 1/0, route 1/1. Check
  PLACED_FULLY first; a -part-overridden synth DCP gave ROUTED_FULLY=1.
* Offline, the DCP zip's dcp.xml <Part Name> and <top>_rda.json
  report_header.designstate give the same facts in milliseconds. That format
  is undocumented, so it only rejects early; the native check is authoritative.
"""

import json
import os
import re
import zipfile

from ..tcl import quote
from .base import CheckpointFacts, ToolAdapter

# report_header.designstate values seen in 2N, mapped to a physical state.
# Any other value stays unknown.
_DESIGN_STATES = {"synthesized": "unplaced", "optimized": "unplaced",
                  "fully placed": "placed", "physopt postplace": "placed",
                  "routed": "routed"}
_PART = re.compile(r'<Part\b[^>]*\bName="([^"]+)"')
_MAX_MEMBER = 64 * 1024 * 1024


class Adapter2026_2(ToolAdapter):
    version = "2026.2"

    def executable_under(self, tool, install_root):
        # 2026.2 installs as <root>/2026.2/<Tool>/bin/<tool>; older releases used
        # <root>/<Tool>/<version>/bin/<tool>, which is why this lives in the adapter.
        folder = {"vivado": "Vivado", "vitis": "Vitis"}[tool]
        return os.path.join(install_root, self.version, folder, "bin", tool)

    def checkpoint_facts(self, path):
        try:
            if not zipfile.is_zipfile(path):
                return CheckpointFacts(is_archive=False)
            with zipfile.ZipFile(path) as z:
                infos = {i.filename: i for i in z.infolist()}
                part = state = raw = None
                notes = []
                xml = infos.get("dcp.xml")
                if xml is not None and xml.file_size <= _MAX_MEMBER:
                    m = _PART.search(z.read(xml).decode("utf-8", "replace"))
                    part = m.group(1) if m else None
                if part is None:
                    notes.append("no part in dcp.xml")
                rda = sorted(n for n in infos if n.endswith("_rda.json") and "/" not in n)
                if len(rda) == 1 and infos[rda[0]].file_size <= _MAX_MEMBER:
                    try:
                        header = json.loads(z.read(rda[0]).decode("utf-8")).get("report_header")
                        raw = header.get("designstate") if isinstance(header, dict) else None
                    except (ValueError, AttributeError, UnicodeDecodeError):
                        raw = None
                if isinstance(raw, str):
                    state = _DESIGN_STATES.get(raw.strip().lower())
                    if state is None:
                        notes.append(f"unrecognised design state {raw!r}")
                else:
                    raw = None
                    notes.append("no design state in the checkpoint metadata")
                return CheckpointFacts(True, part, state, raw, tuple(notes))
        except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
            return CheckpointFacts(is_archive=False, notes=(f"unreadable: {exc}",))

    def checkpoint_guard(self, part, min_state):
        lines = [
            "# Explicit checkpoint check (Vivado 2026.2). open_checkpoint accepts a DCP",
            "# for another part without complaint, so the part is compared here.",
            f"set dcp_expected_part {quote(part)}",
            "set dcp_part [get_property PART [current_design]]",
            "if {![string equal -nocase $dcp_part $dcp_expected_part]} {",
            '    error "DCP= checkpoint is for part $dcp_part, not the \\[device\\] part '
            '$dcp_expected_part"',
            "}",
        ]
        if min_state in ("placed", "routed"):
            lines += [
                "# Check PLACED_FULLY first: ROUTED_FULLY alone can read 1 on an unplaced design.",
                "set dcp_placed [report_route_status -boolean_check PLACED_FULLY]",
                "if {!$dcp_placed} {",
                f'    error "DCP= checkpoint is not fully placed; this stage needs a '
                f'{min_state} checkpoint"',
                "}",
            ]
        if min_state == "routed":
            lines += [
                "set dcp_routed [report_route_status -boolean_check ROUTED_FULLY]",
                "if {!$dcp_routed} {",
                '    error "DCP= checkpoint is not fully routed; this stage needs a routed checkpoint"',
                "}",
            ]
        return lines
    def project_ip_dirs(self, project_dir, project_name):
        # Vivado 2020.2+ splits imported IP sources (.srcs) from generated output
        # products (.gen); clear both so changed consumer IPs re-import cleanly.
        return (
            os.path.join(project_dir, f"{project_name}.srcs", "sources_1", "ip"),
            os.path.join(project_dir, f"{project_name}.gen", "sources_1", "ip"),
        )
