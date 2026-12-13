"""The single function that turns config values into Tcl words.

Every value that reaches a generated script goes through quote() (or
words()/tcl_list(), which use it), so a path with spaces, brackets or dollar
signs can never change what the script does.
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
    """A Tcl list expression: [list a b c]. Vivado file commands need real lists."""
    return "[list " + " ".join(quote(v) for v in values) + "]" if values else "[list]"
