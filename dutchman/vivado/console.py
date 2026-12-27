"""Show Vivado's console output in the terminal while it runs."""

import re
import time
from collections.abc import Callable, Sequence
from typing import TextIO

# Vivado can go minutes without printing. After this long, say it is still running.
QUIET_SECONDS = 30


class ConsoleRelay:
    """Copy new lines of a session's console file to out.

    Vivado writes to the file, not to a pipe, so a slow terminal cannot hold up
    the build. This run's stage markers become progress lines with timings;
    everything else is shown as Vivado printed it.
    """

    def __init__(
        self,
        path: str,
        run_id: str,
        project: str,
        stages: Sequence[str],
        out: TextIO,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._file = open(path, "rb")
        self._marker = re.compile(rf"DUTCHMAN: {re.escape(run_id)} (\S+) (starting|complete)\s*")
        self._finished = {f"DUTCHMAN: {stage} finished" for stage in stages}
        self._project = project
        self._stages = list(stages)
        self._out = out
        self._clock = clock
        self._partial = b""
        self._activity = "Vivado"
        self._since = self._last_shown = clock()

    def poll(self) -> None:
        """Show complete new lines, or a still-running line after a quiet stretch."""
        data = self._file.read()
        if data:
            *lines, self._partial = (self._partial + data).split(b"\n")
            for line in lines:
                self._show(line)
        now = self._clock()
        if now - self._last_shown >= QUIET_SECONDS:
            self._progress(f"{self._activity} still running ({_duration(now - self._since)})")
        self._out.flush()

    def close(self) -> None:
        """Show whatever is left, including an unfinished last line."""
        if self._file.closed:
            return
        with self._file:
            data = self._partial + self._file.read()
        self._partial = b""
        for line in data.splitlines():
            self._show(line)
        self._out.flush()

    def _show(self, raw: bytes) -> None:
        line = raw.decode("utf-8", "replace").rstrip("\r")
        marker = self._marker.fullmatch(line)
        if marker and marker[1] in self._stages:
            self._show_stage(marker[1], marker[2])
        elif line not in self._finished:  # the complete marker follows it
            self._print(line)

    def _show_stage(self, stage: str, event: str) -> None:
        now = self._clock()
        if event == "starting":
            number = self._stages.index(stage) + 1
            self._progress(f"{stage} started (stage {number} of {len(self._stages)})")
            self._activity = stage
        else:
            self._progress(f"{stage} finished in {_duration(now - self._since)}")
            self._activity = "Vivado"
        self._since = now

    def _progress(self, message: str) -> None:
        self._print(f"dutchman: {self._project}: {message}")

    def _print(self, line: str) -> None:
        encoding = getattr(self._out, "encoding", None) or "utf-8"
        print(line.encode(encoding, "replace").decode(encoding), file=self._out)
        self._last_shown = self._clock()


def _duration(seconds: float) -> str:
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes:02d}m {seconds:02d}s"
    return f"{minutes}m {seconds:02d}s" if minutes else f"{seconds}s"
