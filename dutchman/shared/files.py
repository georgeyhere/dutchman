"""Compare and atomically replace generated text files."""

import os
import secrets

from .errors import DutchmanError


def read_text(path: str) -> str | None:
    """Read an existing file without creating it or its parent directories."""
    try:
        with open(path, encoding="utf-8") as stream:
            return stream.read()
    except FileNotFoundError:
        return None
    except (OSError, UnicodeError) as exc:
        raise DutchmanError(f"Cannot compare generated file {path}: {exc}") from exc


def write_if_changed(path: str, text: str) -> bool:
    """Publish a complete file alongside its destination only when its text changed."""
    if read_text(path) == text:
        return False
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    temporary = os.path.join(folder, f".dutchman-{secrets.token_hex(8)}.tmp")
    # Exclusive creation avoids following an old temporary symlink and preserves the umask.
    stream = open(temporary, "x", encoding="utf-8")
    try:
        with stream:
            stream.write(text)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise
    return True


def resolve_path(base: str, path: str) -> str:
    return os.path.normpath(path if os.path.isabs(path) else os.path.join(base, path))


def validate_file(name: str, path: str, extension: str) -> str:
    if not os.path.lexists(path):
        raise DutchmanError(f"{name}={path} does not exist.")
    if not os.path.isfile(path):
        raise DutchmanError(f"{name}={path} is not a regular file.")
    if os.path.splitext(path)[1].lower() != extension:
        raise DutchmanError(f"{name}={path} must be a {extension} file.")
    return path


def hard_link_into(real: str, workspace: str) -> str | None:
    """A file inside workspace with real's (st_dev, st_ino), if any. Symlinks
    are not followed; an absent workspace holds nothing."""
    try:
        st = os.stat(real)
    except OSError:
        return None
    if st.st_nlink < 2 or not os.path.isdir(workspace):
        return None
    key = (st.st_dev, st.st_ino)
    for top, dirs, files in os.walk(workspace, followlinks=False):
        for name in files:
            path = os.path.join(top, name)
            try:
                lst = os.lstat(path)
            except OSError:
                continue
            if (lst.st_dev, lst.st_ino) == key:
                return path
    return None
