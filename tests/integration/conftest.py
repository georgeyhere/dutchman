import json
import os
import shutil
import signal
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def native_consumer(tmp_path):
    if os.environ.get("DUTCHMAN_NATIVE") != "1":
        pytest.skip("Set DUTCHMAN_NATIVE=1 and explicitly configure Vivado/board inputs")
    source = ROOT / "examples/zybo-z7-20-minimal"
    board = Path(os.environ.get("DUTCHMAN_NATIVE_BOARD_REPO", str(source / "deps/vivado-boards")))
    if not board.is_dir():
        pytest.skip("Provision the pinned board repository explicitly")
    consumer = tmp_path / "native consumer with spaces"
    shutil.copytree(source, consumer, ignore=shutil.ignore_patterns("build", "deps", ".dutchman.local.toml"))
    (consumer / "deps").mkdir()
    (consumer / "deps/vivado-boards").symlink_to(board.resolve(), target_is_directory=True)
    return consumer


@pytest.fixture
def cli():
    def invoke(consumer, *arguments, success=True):
        child = subprocess.Popen([str(ROOT / "build.sh"), "--consumer-root", str(consumer), *arguments, "--json"],
                                 cwd=consumer.parent, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            stdout, stderr = child.communicate(timeout=240)
        except subprocess.TimeoutExpired:
            child.send_signal(signal.SIGINT)
            stdout, stderr = child.communicate(timeout=30)
            pytest.fail(f"Native qualification timed out; logs retained at {consumer}: {stderr}")
        result = json.loads(stdout)
        if success:
            assert child.returncode == 0, (result, stderr)
        else:
            assert child.returncode != 0, (result, stderr)
        return result
    return invoke
