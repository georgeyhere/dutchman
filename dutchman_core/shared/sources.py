"""Resolve project file patterns and directories relative to the manifest."""

import glob
import os
from typing import TYPE_CHECKING, Collection, Iterable

if TYPE_CHECKING:
    from .config import _Table


def _glob_matches(root, pattern):
    """Expand pattern relative to root without treating glob characters in root as magic."""
    return sorted(
        path
        for match in glob.glob(pattern, root_dir=root, recursive=True)
        if os.path.isfile(path := os.path.normpath(os.path.join(root, match)))
    )


def resolve_files(
    table: "_Table",
    key: str,
    root: str,
    patterns: Iterable[str],
    kinds: Collection[str] | None = None,
    *,
    validate: bool = True,
    expand: bool = True,
) -> list[str]:
    """Normalize paths, expanding and checking globs for active inputs.

    When validate is False and expand is True, existing glob matches are still
    expanded best-effort without failing on missing files or extensions so
    workspace overlap checks see the real consumer files on disk.
    """
    if not validate:
        if not expand:
            return [os.path.normpath(os.path.join(root, pattern)) for pattern in patterns]
        out = []
        for pattern in patterns:
            full = os.path.normpath(os.path.join(root, pattern))
            if os.path.isfile(full):
                candidates = [full]
            elif glob.has_magic(pattern):
                candidates = _glob_matches(root, pattern) or [full]
            else:
                candidates = [full]
            for m in candidates:
                if m not in out:
                    out.append(m)
        return out
    out = []
    for pattern in patterns:
        full = os.path.normpath(os.path.join(root, pattern))
        if os.path.isfile(full):
            matches = [full]
        elif glob.has_magic(pattern):
            matches = _glob_matches(root, pattern)
            if not matches:
                table.problem(key, f"'{pattern}' matches no files")
        else:
            table.problem(key, f"file not found: {pattern}")
            matches = []
        for m in matches:
            if kinds and os.path.splitext(m)[1].lower() not in kinds:
                table.problem(
                    key,
                    f"'{os.path.relpath(m, root)}' has an unsupported extension "
                    f"(expected one of {', '.join(sorted(kinds))})",
                )
            elif m not in out:
                out.append(m)
    return out


def resolve_dirs(
    table: "_Table", key: str, root: str, paths: Iterable[str], *, validate: bool = True
) -> list[str]:
    """Resolve declared directories and report missing ones for active inputs."""
    out = []
    for p in paths:
        full = os.path.normpath(os.path.join(root, p))
        if validate and not os.path.isdir(full):
            table.problem(key, f"folder not found: {p}")
        else:
            out.append(full)
    return out
