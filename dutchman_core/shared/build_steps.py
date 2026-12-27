"""The files, tool and prerequisites for each step shown in a dry run."""

from dataclasses import dataclass
from typing import Optional, Tuple

RUN = "run"  # start the stage's tool
WRITE = "write"  # write stage scripts
REMOVE = "remove"  # remove owned output
NOTHING = "nothing"  # nothing to do


@dataclass(frozen=True)
class BuildStep:
    project: str
    scope: str  # canonical workspace, build/<project>
    result: str  # stage name, "scripts" or "output"
    action: str  # RUN, WRITE, REMOVE or NOTHING
    reason: str
    inputs: Tuple[str, ...] = ()  # predecessor results this action reads
    outputs: Tuple[str, ...] = ()  # files it produces, writes or removes
    blocked: Tuple[str, ...] = ()  # why it cannot proceed; empty if it can
    session: Optional[str] = None  # shared script when stages run in one session
    tool: Optional[str] = None  # resolved executable (not probed)
    unchecked: Tuple[str, ...] = ()  # live facts only the tool can confirm
    provenance: Optional[object] = None  # checkpoint.Provenance of a DCP= input
    upstream: Tuple[Tuple[str, str], ...] = ()  # (predecessor stage, its current run id)

    @property
    def ok(self):
        return not self.blocked
