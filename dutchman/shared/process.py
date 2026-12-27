"""Commands that can be replayed in a shell."""

import shlex
from collections.abc import Sequence


def replay_command(cwd: str, argv: Sequence[str]) -> str:
    """Return a shell-safe command that runs argv from cwd."""
    return f"cd {shlex.quote(cwd)} && {shlex.join(argv)}"
