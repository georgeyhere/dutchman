"""The adapter interface. Keep it small: only what really differs by version."""

import os
from dataclasses import dataclass
from typing import Optional, Tuple

# Physical states of a design checkpoint, least to most complete.
CHECKPOINT_STATES = ("unplaced", "placed", "routed")


@dataclass(frozen=True)
class CheckpointFacts:
    """What could be read from a checkpoint file without starting the tool.

    None means unknown: the native check in the stage script decides. A fact
    is never guessed.
    """
    is_archive: bool
    part: Optional[str] = None
    state: Optional[str] = None          # one of CHECKPOINT_STATES
    design_state: Optional[str] = None   # the raw value the state came from
    notes: Tuple[str, ...] = ()


class ToolAdapter:
    version = None

    def executable_under(self, tool, install_root):
        """Path of tool's executable below an install root, for this version's layout."""
        raise NotImplementedError

    def vivado_batch_command(self, vivado, script, log):
        """argv that runs one generated Tcl script in a fresh batch Vivado."""
        return [vivado, "-mode", "batch", "-notrace", "-nojournal",
                "-log", log, "-source", script]

    def child_environment(self, environ=None):
        """Environment for tool processes: no DISPLAY, so nothing can open a GUI."""
        env = dict(os.environ if environ is None else environ)
        env.pop("DISPLAY", None)
        return env

    def max_threads(self, jobs):
        """Value for general.maxThreads; Vivado on Linux accepts 1..8."""
        return max(1, min(8, jobs))

    def checkpoint_facts(self, path):
        """Offline CheckpointFacts for a DCP, read without the tool."""
        raise NotImplementedError

    def checkpoint_guard(self, part, min_state):
        """Tcl lines, run right after open_checkpoint of an explicit DCP, that
        stop the stage unless the open design has `part` and at least
        `min_state`. Every value goes through dutchman.tcl."""
        raise NotImplementedError
