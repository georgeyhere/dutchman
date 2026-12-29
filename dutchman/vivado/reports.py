"""Read summary metrics from Vivado reports."""

import math
import os
import re

_TIMING_COLUMNS = {"WNS(ns)": "wns", "WHS(ns)": "whs", "WPWS(ns)": "wpws"}
_FAILING_ENDPOINT_COLUMNS = {
    "TNS Failing Endpoints",
    "THS Failing Endpoints",
    "TPWS Failing Endpoints",
}
_TIMING_STATUS_LINES = {
    "All user specified timing constraints are met.": True,
    "Timing constraints are not met.": False,
}
_DASH_ROW = re.compile(r"^[ -]+$")
_DASH_RUN = re.compile(r"-+")
_SECTION_RULE = re.compile(r"^-+$")


def parse_timing_summary(path: str | os.PathLike[str]) -> dict[str, float | bool]:
    """Parse Design Timing Summary slack and status using dash-row column boundaries.

    Vivado 2026.2 report_timing_summary lacks a -json flag. Headers can
    contain spaces, so slice each column using the report's dashed row.
    Returns ``wns``, ``whs``, and ``wpws`` as floats when present, and
    ``met`` as a bool when the report states whether timing constraints are
    met or lists failing endpoints. Missing or unreadable reports and unknown
    layouts yield no metrics.
    """
    try:
        with open(path, encoding="utf-8", errors="replace") as stream:
            lines = stream.read().splitlines()
    except OSError:
        return {}
    return _parse_design_timing_summary(lines)


def _parse_design_timing_summary(lines: list[str]) -> dict[str, float | bool]:
    """Extract WNS/WHS/WPWS floats and timing status from Design Timing Summary."""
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
    metrics: dict[str, float | bool] = {}
    has_failing_endpoint = False
    for col, end in enumerate(ends):
        start = 0 if col == 0 else ends[col - 1]
        stop = end if col < len(ends) - 1 else None
        header = header_line[start:stop].strip()
        raw = value_line[start:stop].strip()
        if header in _FAILING_ENDPOINT_COLUMNS:
            try:
                if int(raw) > 0:
                    has_failing_endpoint = True
            except ValueError:
                pass
            continue
        key = _TIMING_COLUMNS.get(header)
        if key is None:
            continue
        try:
            value = float(raw)
        except ValueError:
            continue
        if math.isfinite(value):
            metrics[key] = value
    status = _parse_timing_status(lines, value_idx + 1)
    if status is not None:
        metrics["met"] = status
    elif has_failing_endpoint:
        metrics["met"] = False
    return metrics


def _parse_timing_status(lines: list[str], start: int) -> bool | None:
    """Read Vivado's met/not-met sentence following the Design Timing Summary row."""
    for idx in range(start, len(lines)):
        stripped = lines[idx].strip()
        if not stripped:
            continue
        if stripped.startswith("|") or _SECTION_RULE.fullmatch(stripped):
            return None
        if stripped in _TIMING_STATUS_LINES:
            return _TIMING_STATUS_LINES[stripped]
    return None
