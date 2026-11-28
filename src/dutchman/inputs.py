"""Content inventory and provenance, independent of vendor tools."""

import subprocess
from pathlib import Path

from .model import BuildError
from .records import file_hash


def path_at(root: Path, value: str) -> Path:
    if not isinstance(value, str) or not value or any(ord(c) < 32 for c in value):
        raise BuildError("invalid-request", f"Invalid path {value!r}")
    return (root / value).resolve()


class Inventory:
    def __init__(self):
        self.files: dict[str, str] = {}

    def add(self, path: Path) -> None:
        if not path.is_file():
            raise BuildError("invalid-request", f"Missing required input {path}")
        digest = file_hash(path)
        previous = self.files.setdefault(str(path), digest)
        if previous != digest:
            raise BuildError("stale-input", f"Input changed while resolving: {path}")

    def tree(self, path: Path) -> None:
        if not path.is_dir():
            raise BuildError("invalid-request", f"Missing input directory {path}")
        for file in sorted(path.rglob("*")):
            if file.is_file() and not {".git", "__pycache__"} & set(file.relative_to(path).parts):
                self.add(file.resolve())

    def verify(self) -> None:
        for path, digest in self.files.items():
            if not Path(path).is_file() or file_hash(Path(path)) != digest:
                raise BuildError("stale-input", f"Producing input changed: {path}")


def provenance(paths: list[Path], inputs: list[str]) -> list[dict]:
    # Discover the nearest repository for every actual input, including library
    # sources outside the project tree. Parent repos must not claim nested inputs.
    cache: dict[Path, Path | None] = {}

    def repository(directory: Path) -> Path | None:
        visited = []
        while directory not in cache:
            visited.append(directory)
            if (directory / ".git").exists():
                cache[directory] = directory
                break
            if directory == directory.parent:
                cache[directory] = None
                break
            directory = directory.parent
        root = cache[directory]
        for parent in visited:
            cache[parent] = root
        return root

    grouped: dict[Path, list[str]] = {}
    for path in [*paths, *[Path(p) for p in inputs]]:
        root = repository(path if path.is_dir() else path.parent)
        if root is not None:
            grouped.setdefault(root, [])
    for value in inputs:
        path = Path(value)
        root = repository(path.parent)
        if root is not None:
            grouped[root].append(str(path.relative_to(root)))

    result = []
    for root, relative in sorted(grouped.items()):
        try:
            revision = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "HEAD"], capture_output=True, text=True)
            dirty = []
            for offset in range(0, len(relative), 256):
                status = subprocess.run(["git", "--literal-pathspecs", "-C", str(root), "status", "--porcelain=v1", "--no-renames", "-z", "--untracked-files=all", "--ignored=matching", "--", *relative[offset:offset + 256]], capture_output=True, check=True)
                dirty.extend({"status": item[:2].decode(), "path": item[3:].decode()} for item in status.stdout.split(b"\0") if item)
        except OSError as exc:
            raise BuildError("tool-unavailable", "Git is required to record source provenance") from exc
        except subprocess.CalledProcessError as exc:
            raise BuildError("invalid-request", f"Cannot inspect source Git repository {root}") from exc
        result.append({"root": str(root), "revision": revision.stdout.strip() if revision.returncode == 0 else None, "dirty_inputs": dirty})
    return result
