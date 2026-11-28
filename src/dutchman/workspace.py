"""Owned disposable labels with locks that survive cleanup."""

import contextlib
import fcntl
import os
import shutil
from pathlib import Path

from .config import name
from .model import BuildError, BuildRequest
from .records import encoded, read, write


def reject_symlinks(path: Path) -> None:
    for part in [path, *path.parents]:
        if part.is_symlink():
            raise BuildError("invalid-request", f"Symlink is not an owned output path: {part}")


class Workspace:
    def __init__(self, consumer: Path, build_root: Path, label: str):
        name(label, "label")
        self.consumer = consumer.resolve()
        self.build_root = build_root.absolute()
        reject_symlinks(self.build_root)
        self.build_root = self.build_root.resolve()
        if self.build_root == self.consumer or self.consumer.is_relative_to(self.build_root):
            raise BuildError("invalid-request", "Build root cannot be the consumer or its ancestor")
        self.root = self.build_root / label
        self.label = label
        self.control = self.build_root / ".dutchman"
        self.lock_file = self.control / "locks" / (label + ".lock")

    def owned(self, path: Path) -> Path:
        reject_symlinks(path)
        if not path.resolve().is_relative_to(self.root):
            raise BuildError("invalid-request", f"Path escapes labeled workspace: {path}")
        return path

    def owner(self, project: str) -> dict:
        return {"schema": 1, "consumer_root": str(self.consumer), "build_root": str(self.build_root), "label": self.label, "project": project}

    def check_owner(self, project: str | None = None) -> dict:
        self.owned(self.root)
        owner = read(self.owned(self.root / "owner.json"))
        if not isinstance(owner.get("project"), str) or not Path(owner["project"]).is_absolute():
            raise BuildError("invalid-artifact", "Owner record requires a canonical project manifest path")
        if owner != self.owner(project or owner.get("project", "")):
            raise BuildError("invalid-request", f"Wrong workspace owner: {self.root}")
        return owner

    @contextlib.contextmanager
    def writer(self):
        reject_symlinks(self.root)
        reject_symlinks(self.control)
        self.lock_file.parent.mkdir(parents=True, exist_ok=True)
        marker = self.control / "owner.json"
        reject_symlinks(marker)
        reject_symlinks(self.lock_file)
        expected = {"schema": 1, "consumer_root": str(self.consumer), "build_root": str(self.build_root)}
        try:
            fd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        except FileExistsError:
            if read(marker) != expected:
                raise BuildError("invalid-request", f"Build root is owned by another consumer: {self.build_root}")
        else:
            with os.fdopen(fd, "wb") as stream:
                stream.write(encoded(expected))
                stream.flush()
                os.fsync(stream.fileno())
        fd = os.open(self.lock_file, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise BuildError("workspace-busy", f"Another writer owns label {self.label}") from exc
            from .process import check_orphan
            for child in ("generated", "state", "artifacts", "attempts", "logs", "work", "invocations", "reports"):
                self.owned(self.root / child)
            check_orphan(self.root)
            yield self
        finally:
            os.close(fd)

    def initialize(self, request: BuildRequest) -> None:
        if self.root.exists():
            self.check_owner(request.project)
        else:
            self.root.mkdir()
            write(self.root / "owner.json", self.owner(request.project))

    def generation(self) -> Path:
        self.check_owner()
        pointer = read(self.owned(self.root / "current.json"))
        generation = pointer.get("generation", "")
        if len(generation) != 64 or any(c not in "0123456789abcdef" for c in generation):
            raise BuildError("invalid-artifact", "Invalid generation pointer")
        return self.owned(self.root / "generated" / generation)

    def remove(self, path: Path) -> None:
        self.owned(path)
        if path.exists():
            shutil.rmtree(path)

    def clean(self) -> None:
        self.check_owner()
        for path in self.root.rglob("*"):
            if path.is_symlink() and not path.resolve().is_relative_to(self.root):
                raise BuildError("invalid-request", f"Cleanup refuses an escaping symlink: {path}")
        self.remove(self.root)
