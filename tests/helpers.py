import os
import shutil
import tempfile
import textwrap
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLES = os.path.join(REPO, "examples", "zybo_demo")

MINIMAL = """\
name = "demo"
[tools]
vivado = "2025.2"
[device]
part = "xc7z020clg400-1"
[sources]
top = "top"
rtl = ["rtl/top.v"]
constraints = ["c/a.xdc"]
"""


class TempConsumer(unittest.TestCase):
    """A throwaway consumer repo per test."""

    folder_name = "consumer"

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="dutchman-test-")
        self.root = os.path.join(self._tmp, self.folder_name)
        os.makedirs(self.root)

    def tearDown(self):
        shutil.rmtree(self._tmp, ignore_errors=True)

    def write(self, rel, text=""):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(textwrap.dedent(text))
        return path

    def project(self, folder="prj/demo", config=MINIMAL, files=("rtl/top.v", "c/a.xdc")):
        for f in files:
            self.write(os.path.join(folder, f), "// test\n")
        return self.write(os.path.join(folder, "dutchman.toml"), config)
