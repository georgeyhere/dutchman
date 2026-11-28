"""The sole data-to-Tcl encoding boundary. Never emit manifest strings as code."""

import math

from ..model import BuildError


def word(value) -> str:
    if isinstance(value, (list, tuple)):
        return "[list" + (" " + " ".join(word(v) for v in value) if value else "") + "]"
    if isinstance(value, bool):
        value = "true" if value else "false"
    elif isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            raise BuildError("invalid-request", "Non-finite Tcl values are unsupported")
        value = str(value)
    if not isinstance(value, str) or "\0" in value:
        raise BuildError("invalid-request", f"Unsupported Tcl data type/value: {type(value).__name__}")
    result = []
    for character in value:
        if character in '\\"$[]':
            result.append("\\" + character)
        elif ord(character) < 32 or ord(character) == 127:
            result.append(f"\\u{ord(character):04x}")
        else:
            result.append(character)
    return '"' + "".join(result) + '"'
