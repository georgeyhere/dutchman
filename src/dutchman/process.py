"""Durable native-process ownership, logs, and bounded cancellation on Linux."""

import os
import signal
import subprocess
import time
from pathlib import Path

from .model import BuildError
from .records import read, write


def process_identity(pid: int) -> dict | None:
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[1].split()
        return {"pid": pid, "group": int(fields[2]), "start": fields[19], "state": fields[0], "boot": Path("/proc/sys/kernel/random/boot_id").read_text().strip()}
    except (OSError, IndexError, ValueError):
        return None


def group_alive(group: int) -> bool:
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            current = process_identity(int(entry.name))
            if current and current["group"] == group and current["state"] != "Z":
                return True
    return False


def check_orphan(root: Path) -> None:
    active = root / "state" / "active.json"
    if not active.exists():
        return
    record = read(active)
    if record.get("schema") != 1 or record.get("status") not in {"starting", "running", "finished", "interrupted", "failed"}:
        raise BuildError("workspace-busy", "Unknown native writer record; reconcile it before reusing the label", active=str(active))
    if record.get("status") in {"starting", "running"}:
        # Do not adopt a lost receipt or infer that a dead leader means dead children.
        raise BuildError("workspace-busy", "Unreconciled native writer; preserve logs and reconcile the recorded process before reusing this label", active=str(active), process=record.get("process"))


def cancel(child: subprocess.Popen) -> None:
    for sig, timeout in ((signal.SIGTERM, 5), (signal.SIGKILL, 5)):
        try:
            os.killpg(child.pid, sig)
        except ProcessLookupError:
            pass
        try:
            child.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            continue
        end = time.monotonic() + timeout
        while group_alive(child.pid) and time.monotonic() < end:
            time.sleep(0.05)
        if not group_alive(child.pid):
            return
    raise BuildError("workspace-busy", "Native descendants have not exited after cancellation")


def run(argv: list[str], environment: dict, cwd: Path, logs: Path,
        active: Path, invocation: Path) -> int:
    logs.mkdir(parents=True, exist_ok=True)
    record = {"schema": 1, "status": "starting", "started_utc": time.time(), "argv": argv, "cwd": str(cwd), "logs": str(logs), "process": None}
    write(active, record)
    write(invocation, record)
    child = None
    try:
        with (logs / "console.log").open("wb") as console:
            child = subprocess.Popen(argv, cwd=cwd, env=environment, stdout=console, stderr=subprocess.STDOUT, start_new_session=True)
            record.update(status="running", process=process_identity(child.pid))
            write(active, record)
            write(invocation, record)
            result = child.wait()
            if group_alive(child.pid):
                cancel(child)
                raise BuildError("native-failure", "Native command returned while descendants were still active", logs=str(logs))
    except BaseException:
        if child is not None:
            cancel(child)
        record["status"] = "interrupted" if child is not None else "failed"
        write(active, record)
        write(invocation, record)
        raise
    record.update(status="finished", returncode=result, finished_utc=time.time())
    write(active, record)
    write(invocation, record)
    return result
