from pathlib import Path

import pytest


@pytest.fixture
def consumer(tmp_path):
    root = tmp_path / "consumer with spaces"
    root.mkdir()
    (root / "bd.tcl").write_text("# a declared design input\nreturn ordinary_data\n")
    (root / "dutchman.toml").write_text('''schema = 1
name = "demo"
consumer_root = "."
[toolchain]
vivado = "2025.2"
[hardware]
part = "xc7z020clg400-1"
top = "system_wrapper"
block_designs = [{name="system", format="authored", script="bd.tcl", inputs=[]}]
[profiles.dev]
jobs = 2
[profiles.release]
jobs = 4
[software.platforms.board]
[software.domains.cpu]
platform = "board"
cpu = "ps7_cortexa9_0"
os = "standalone"
[software.apps.hello]
domain = "cpu"
source_sets = []
''')
    return root
