"""Native observations are evidence; only validated products become success."""

import json
import re
import shutil
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from .model import BuildError
from .records import file_hash, read


def observation(path: Path, operation: str) -> dict:
    value = read(path)
    if set(value) != {"protocol", "operation", "values"} or value["protocol"] != 1 or value["operation"] != operation:
        raise BuildError("invalid-artifact", f"Wrong native observation protocol/operation: {path}")
    if not isinstance(value["values"], dict) or any(not isinstance(v, str) for v in value["values"].values()):
        raise BuildError("invalid-artifact", f"Observation values must be strings: {path}")
    return value["values"]


def validate_xsa(path: Path, part: str, top: str) -> dict:
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)) or sum(i.file_size for i in archive.infolist()) > 512 * 1024 * 1024:
                raise ValueError("duplicate members or oversized archive")
            if archive.testzip() or any(n.lower().endswith((".bit", ".pdi")) for n in names):
                raise ValueError("corrupt archive or unexpected bitstream")
            metadata = json.loads(archive.read("xsa.json"))
            parts = [d.get("part", {}).get("name") for d in metadata.get("devices", [])]
            if part not in parts or metadata.get("topModuleName") != top:
                raise ValueError("wrong device/top in hardware metadata")
            hardware = [n for n in names if n.endswith(".hwh")]
            if not hardware:
                raise ValueError("hardware handoff metadata is missing")
            modules, addresses = [], []
            for name in hardware:
                payload = archive.read(name)
                if b"<!DOCTYPE" in payload.upper():
                    raise ValueError("unexpected XML document type")
                root = ET.fromstring(payload)
                modules.extend(m.attrib for m in root.iter("MODULE"))
                addresses.extend(m.attrib for m in root.iter("MEMRANGE"))
            if not any(m.get("MODTYPE") == "processing_system7" for m in modules):
                raise ValueError("Zynq PS7 hardware metadata is missing")
            return {"part": part, "top": top, "include_bitstream": False, "members": names, "modules": modules, "addresses": addresses}
    except (OSError, ValueError, KeyError, ET.ParseError, zipfile.BadZipFile) as exc:
        raise BuildError("invalid-artifact", f"Invalid XSA {path}: {exc}") from exc


def validate_package(directory: Path, vlnv: str) -> dict[str, str]:
    try:
        root = ET.parse(directory / "component.xml").getroot()
        actual = ":".join(root.findtext("{*}" + key, "") for key in ("vendor", "library", "name", "version"))
        if actual != vlnv:
            raise ValueError(f"expected {vlnv}, got {actual}")
        for element in root.findall(".//{*}file/{*}name"):
            path = directory / (element.text or "")
            if not path.resolve().is_relative_to(directory.resolve()) or not path.is_file():
                raise ValueError(f"package references missing or external file {element.text}")
        paths = [p for p in directory.rglob("*") if p.is_file()]
        if any(p.is_symlink() for p in paths):
            raise ValueError("package contains symlinks")
        return {str(p.relative_to(directory)): file_hash(p) for p in sorted(paths)}
    except (OSError, ValueError, ET.ParseError) as exc:
        raise BuildError("invalid-artifact", f"Invalid relocatable package {directory}: {exc}") from exc


def quality(critical: list[str], policy: dict) -> dict:
    waivers = policy.get("critical_warning_waivers", [])
    if any(not isinstance(w, dict) or not w.get("id") or not w.get("reason") for w in waivers):
        raise BuildError("invalid-request", "Critical-warning waivers require explicit id and reason")
    allowed = {w["id"] for w in waivers}
    unwaived = sorted(set(critical) - allowed)
    if unwaived:
        raise BuildError("quality-failure", f"Unwaived critical warnings: {unwaived}")
    return {"critical_warnings": sorted(set(critical)), "waivers": [w for w in waivers if w["id"] in critical]}


def check_logs(log: Path, policy: dict) -> dict:
    text = log.read_text(errors="replace")
    errors = re.findall(r"^ERROR:.*$", text, re.M)
    if errors:
        raise BuildError("native-failure", "Native log contains errors despite process completion", errors=errors[:10], log=str(log))
    return quality(re.findall(r"^CRITICAL WARNING: \[([^]]+)\]", text, re.M), policy)


def validate_outputs(outputs: dict[str, str]) -> bool:
    return bool(outputs) and all(Path(p).is_file() and not Path(p).is_symlink() and file_hash(Path(p)) == digest for p, digest in outputs.items())


def publish_file(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".staging")
    shutil.copyfile(source, temporary)
    temporary.replace(destination)
