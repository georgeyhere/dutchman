"""Run one generated script in a fresh tool process, keep its log, report the result.

The script is a single stage, or hw.tcl, which chains every stage in the one
process; its declared outputs are then every stage's outputs.
"""

import errno
import fcntl
import os
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass
from typing import Tuple

from .errors import DutchmanError


class ProjectLock:
    """An exclusive per-project lock, so two builds of one project never overlap.

    Uses flock on build/<project>/.lock; the kernel drops it if the process dies.
    """

    def __init__(self, path, project_name):
        self.path = path
        self.project_name = project_name
        self.fd = None

    def __enter__(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            os.close(self.fd)
            self.fd = None
            if exc.errno in (errno.EAGAIN, errno.EACCES, errno.EWOULDBLOCK):
                raise DutchmanError(
                    f"Another build of '{self.project_name}' is running (lock: {self.path}). "
                    "Wait for it to finish, or stop it first.") from None
            raise
        os.ftruncate(self.fd, 0)
        os.write(self.fd, f"{os.getpid()}\n".encode())
        return self

    def __exit__(self, *exc):
        if self.fd is not None:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
            os.close(self.fd)
            self.fd = None


@dataclass(frozen=True)
class RunResult:
    stage: str
    returncode: int
    log: str
    command: Tuple[str, ...]
    missing_outputs: Tuple[str, ...]

    @property
    def ok(self):
        return self.returncode == 0 and not self.missing_outputs


_MARK = re.compile(r"^DUTCHMAN: (\S+) (starting|finished)\s*$")


def failed_stage(log):
    """In a chained hw log, the stage that started but never finished, if any."""
    started = None
    try:
        with open(log, encoding="utf-8", errors="replace") as f:
            for line in f:
                m = _MARK.match(line)
                if m:
                    started = m.group(1) if m.group(2) == "starting" else None
    except OSError:
        return None
    return started


def rerun_command(cwd, argv):
    return f"cd {shlex.quote(cwd)} && " + " ".join(shlex.quote(a) for a in argv)


def run_stage(script, layout, vivado, adapter, out=None, environ=None):
    """Run one StageScript. Call inside a ProjectLock.

    The stage's old outputs are removed first, so a failed run can never leave
    an earlier result looking current. Success needs exit status 0 and every
    declared output present.
    """
    out = out or sys.stdout
    root = os.path.realpath(layout.root) + os.sep
    for path in script.outputs:
        if not os.path.realpath(path).startswith(root):
            raise DutchmanError(f"Refusing to remove output outside the build folder: {path}")
        if os.path.isfile(path):
            os.remove(path)
    log = layout.log(script.stage)
    cwd = os.path.dirname(log)
    os.makedirs(cwd, exist_ok=True)
    argv = adapter.vivado_batch_command(vivado, script.path, log)
    print(f"dutchman: {layout.project.name}: {script.stage}", file=out)
    print(f"  script: {script.path}", file=out)
    print(f"  log:    {log}", file=out)
    out.flush()
    with open(log + ".stdout", "w", encoding="utf-8") as console:
        proc = subprocess.run(argv, cwd=cwd, env=adapter.child_environment(environ),
                              stdout=console, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    missing = tuple(p for p in script.outputs if not os.path.isfile(p))
    result = RunResult(script.stage, proc.returncode, log, tuple(argv), missing)
    if not result.ok:
        why = (f"exit status {proc.returncode}" if proc.returncode
               else "missing outputs: " + ", ".join(missing))
        print(f"dutchman: {layout.project.name}: {script.stage} FAILED ({why})", file=out)
        inner = failed_stage(log) if script.stage == "hw" else None
        if inner:
            print(f"  stage:  {inner} (the stage running when the session stopped)", file=out)
        print(f"  log:    {log}", file=out)
        print(f"  rerun:  {rerun_command(cwd, argv)}", file=out)
    return result
