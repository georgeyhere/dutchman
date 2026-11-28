"""Canonical identities and complete, atomically installed JSON records."""

import hashlib
import json
import os
import sys
from importlib.metadata import version
import tempfile
from pathlib import Path

from .model import BuildError, data


def encoded(value) -> bytes:
    try:
        return (json.dumps(data(value), indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode()
    except (TypeError, ValueError) as exc:
        raise BuildError("invalid-request", f"Unsupported record value: {exc}") from exc


def identity(value) -> str:
    return hashlib.sha256(encoded(value)).hexdigest()


def file_hash(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise BuildError("invalid-artifact", f"Cannot read {path}: {exc}") from exc


def read(path: Path) -> dict:
    try:
        value = json.loads(path.read_text())
        if not isinstance(value, dict):
            raise ValueError("expected a JSON object")
        return value
    except (OSError, ValueError) as exc:
        raise BuildError("invalid-artifact", f"Invalid record {path}: {exc}") from exc


def write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".write-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded(value))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def engine_identity() -> str:
    root = Path(__file__).parent
    return identity({"files": {str(p.relative_to(root)): file_hash(p) for p in sorted(root.rglob("*"))
                               if p.is_file() and p.suffix in {".py", ".j2", ".tcl"}},
                     "python": list(sys.version_info[:3]), "jinja2": version("Jinja2"),
                     "toml": version("tomli") if sys.version_info < (3, 11) else "stdlib"})
