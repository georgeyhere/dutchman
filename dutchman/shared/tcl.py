"""Quote config values for generated Tcl.

Use quote() or tcl_list() for Tcl words and quote_message() for text
embedded inside a double-quoted diagnostic message.
"""

import re

_BARE_OK = re.compile(r"^[A-Za-z0-9_.,:/+=@%^-]+$")


def _braces_balanced(s):
    depth = 0
    for ch in s:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def quote(value):
    """Return one Tcl word whose value is exactly str(value).

    Plain words stay bare (readable), anything else is brace-quoted, and the
    rare string that braces cannot hold is backslash-escaped.
    """
    if isinstance(value, bool):
        value = "true" if value else "false"
    s = str(value)
    if s and _BARE_OK.match(s) and not s.startswith(("#",)):
        return s
    if "\\" not in s and _braces_balanced(s) and not s.endswith("\\"):
        return "{" + s + "}"
    out = []
    for ch in s:
        if ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\r":
            out.append("\\r")
        elif ch in '\\{}[]$";# ':
            out.append("\\" + ch)
        elif ord(ch) < 0x20 or ord(ch) == 0x7f:
            out.append("\\u%04x" % ord(ch))
        else:
            out.append(ch)
    return "".join(out) if out else "{}"


def tcl_list(values):
    """A Tcl list expression: [list a b c]. Each item is quoted as a separate word."""
    return "[list " + " ".join(quote(v) for v in values) + "]" if values else "[list]"


def quote_message(text: str) -> str:
    """Text safe to embed inside a double-quoted Tcl string."""
    out = []
    for ch in str(text):
        out.append("\\" + ch if ch in '\\"$[]' else ch)
    return "".join(out)
