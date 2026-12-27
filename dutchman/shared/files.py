"""Compare and atomically replace generated text files."""

import os
import secrets

from .errors import DutchmanError


def differs(path: str, text: str) -> bool:
    """Read an existing file without creating it or its parent directories."""
    try:
        with open(path, encoding="utf-8") as stream:
            return stream.read() != text
    except FileNotFoundError:
        return True
    except (OSError, UnicodeError) as exc:
        raise DutchmanError(f"Cannot compare generated file {path}: {exc}") from exc


def write_if_changed(path: str, text: str) -> bool:
    """Publish a complete file alongside its destination only when its text changed."""
    if not differs(path, text):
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
