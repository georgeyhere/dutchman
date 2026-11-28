import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from dutchman import process
from dutchman.records import read


def test_cli_structured_errors_and_offline_plan(consumer):
    command = [sys.executable, "-m", "dutchman", "--consumer-root", str(consumer)]
    unsupported = subprocess.run(command + ["build", "--project", "demo", "--label", "dev", "--target", "xsa", "--include-bitstream", "1", "--json"], capture_output=True, text=True)
    assert unsupported.returncode == 4
    assert json.loads(unsupported.stdout)["category"] == "unsupported-capability"
    invalid = subprocess.run(command + ["build", "--label", "dev", "--mystery", "--json"], capture_output=True, text=True)
    assert invalid.returncode == 2
    assert json.loads(invalid.stdout)["category"] == "invalid-request"
    before = sorted(str(p) for p in (consumer / "build").rglob("*"))
    result = subprocess.run(command + ["plan", "--project", "demo", "--label", "dev", "--target", "xsa", "--json"], capture_output=True, text=True, check=True)
    assert json.loads(result.stdout)["plan"]["operations"][-1]["key"] == "xsa/no-bitstream"
    assert sorted(str(p) for p in (consumer / "build").rglob("*")) == before


def test_process_exit_preserves_logs_and_terminal_ownership(tmp_path):
    logs = tmp_path / "logs"
    code = process.run([sys.executable, "-c", "print('native evidence'); raise SystemExit(23)"], dict(os.environ), tmp_path, logs, tmp_path / "active.json", tmp_path / "invocation.json")
    assert code == 23
    assert "native evidence" in (logs / "console.log").read_text()
    assert read(tmp_path / "active.json")["status"] == "finished"


def test_cancellation_waits_for_owned_descendants(tmp_path):
    child = tmp_path / "child.py"
    child.write_text('''import subprocess,sys,time
from pathlib import Path
grandchild=subprocess.Popen([sys.executable,"-c","import time; time.sleep(60)"])
Path(sys.argv[1]).write_text(str(grandchild.pid))
time.sleep(60)
''')
    runner = tmp_path / "runner.py"
    runner.write_text('''import os,sys
from pathlib import Path
from dutchman.process import run
root=Path(sys.argv[1])
try:
 run([sys.executable,str(root/"child.py"),str(root/"ready")],dict(os.environ),root,root/"logs",root/"active.json",root/"invocation.json")
except KeyboardInterrupt:
 pass
''')
    parent = subprocess.Popen([sys.executable, str(runner), str(tmp_path)])
    try:
        end = time.monotonic() + 10
        while not (tmp_path / "ready").exists() and time.monotonic() < end:
            time.sleep(0.02)
        assert (tmp_path / "ready").exists()
        record = read(tmp_path / "active.json")
        group = record["process"]["group"]
        grandchild = int((tmp_path / "ready").read_text())
        parent.send_signal(signal.SIGINT)
        parent.wait(timeout=15)
        assert read(tmp_path / "active.json")["status"] == "interrupted"
        assert not process.group_alive(group)
        assert process.process_identity(grandchild) is None or process.process_identity(grandchild)["state"] == "Z"
    finally:
        if parent.poll() is None:
            parent.kill()
            parent.wait()
            if (tmp_path / "active.json").exists():
                state = read(tmp_path / "active.json").get("process")
                if state:
                    try:
                        os.killpg(state["group"], signal.SIGKILL)
                    except ProcessLookupError:
                        pass
