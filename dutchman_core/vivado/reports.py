"""Read summary metrics from Vivado reports."""

import math
import os
import re

_TIMING_COLUMNS = {"WNS(ns)": "wns", "WHS(ns)": "whs"}
_DASH_ROW = re.compile(r"^[ -]+$")
_DASH_RUN = re.compile(r"-+")


def parse_timing_summary(path: str | os.PathLike[str]) -> dict[str, float]:
    """Parse Design Timing Summary WNS/WHS using dash-row column boundaries.

    Vivado 2026.2 report_timing_summary lacks a -json flag. Headers can
    contain spaces, so slice each column using the report's dashed row.
    Missing or unreadable reports and unknown layouts yield no metrics.
    """
    try:
        with open(path, encoding="utf-8", errors="replace") as stream:
            lines = stream.read().splitlines()
    except OSError:
        return {}
    return _parse_design_timing_summary(lines)


def _parse_design_timing_summary(lines: list[str]) -> dict[str, float]:
    """Extract finite WNS/WHS floats from a Vivado Design Timing Summary table."""
    section_start = None
    for idx, line in enumerate(lines):
        if line.strip() == "| Design Timing Summary":
            section_start = idx + 1
            break
    if section_start is None:
        return {}
    dash_idx = None
    for idx in range(section_start, len(lines)):
        stripped = lines[idx].strip()
        if not stripped:
            continue
        if stripped.startswith("|") and not stripped.startswith("| -"):
            return {}
        if _DASH_ROW.fullmatch(lines[idx]) and len(_DASH_RUN.findall(lines[idx])) >= 2:
            dash_idx = idx
            break
    if dash_idx is None:
        return {}
    header_idx = next(
        (i for i in range(dash_idx - 1, section_start - 1, -1) if lines[i].strip()), None
    )
    value_idx = next((i for i in range(dash_idx + 1, len(lines)) if lines[i].strip()), None)
    if header_idx is None or value_idx is None:
        return {}
    dash_line = lines[dash_idx]
    header_line = lines[header_idx]
    value_line = lines[value_idx]
    ends = [m.end() for m in _DASH_RUN.finditer(dash_line)]
    metrics = {}
    for col, end in enumerate(ends):
        start = 0 if col == 0 else ends[col - 1]
        stop = end if col < len(ends) - 1 else None
        header = header_line[start:stop].strip()
        key = _TIMING_COLUMNS.get(header)
        if key is None:
            continue
        raw = value_line[start:stop].strip()
        try:
            value = float(raw)
        except ValueError:
            continue
        if math.isfinite(value):
            metrics[key] = value
    return metrics
