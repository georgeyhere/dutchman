"""Run generated Python with a fake Vitis API and the real consumer Make interface."""

import io
import json
import os
from pathlib import Path

from dutchman.arguments import parse_command
from dutchman.shared.errors import DutchmanError
from helpers import cli
from test_requests import RequestCase, before_lock

VITIS = r"""#!/usr/bin/env python3
import json, os, runpy, sys
from pathlib import Path

assert sys.argv[1] == "-s"
sys.modules["vitis"] = sys.modules[__name__]
def record(*items):
    with open(os.environ["VITIS_CALLS"], "a") as stream:
        print(*items, file=stream)
def create_client():
    return Client()
def dispose():
    record("dispose")
class Client:
    def set_workspace(self, folder):
        self.ws = Path(folder)
    def create_platform_component(self, name, hw_design, domain_name, **kwargs):
        assert Path(hw_design).is_file()
        record("platform", name)
        self.domain = domain_name
        self.export = self.ws / name / "export" / name
        self.export.mkdir(parents=True)
        return self
    def get_domain(self, name):
        assert name == self.domain
        return self
    def set_config(self, option, key, value):
        record("bsp", option, key, value)
    def build(self):
        (self.export / (self.export.name + ".xpfm")).write_text("platform")
        out = self.export / "sw" / self.domain / "lib"
        out.mkdir(parents=True)
        (out / "libxil.a").write_text("bsp")
        return int(os.environ.get("FAIL_PLATFORM", 0))
    def create_app_component(self, name, platform, domain, template):
        assert Path(platform).is_file() and template == "empty_application"
        record("create", name)
        (self.ws / name / "build").mkdir(parents=True)
        return self.get_component(name)
    def get_component(self, name):
        return App(self.ws / name)
class App:
    def __init__(self, folder):
        self.folder = folder
    def import_files(self, from_loc, files, is_skip_copy_sources):
        assert is_skip_copy_sources
        with (self.folder / "sources").open("a") as stream:
            for file in files:
                print(Path(from_loc, file), file=stream)
    def append_app_config(self, key, values):
        record("include", key, values)
    def build(self):
        name = self.folder.name
        record("build", name)
        dest = self.folder / "build" / (name + ".elf")
        assert not dest.exists()
        if os.environ.get("FAIL_APP") == name:
            return 1
        if os.environ.get("SKIP_APP") != name:
            files = (self.folder / "sources").read_text().splitlines()
            dest.write_text("".join(Path(file).read_text() for file in files))
        return 0
runpy.run_path(sys.argv[2], run_name="__main__")
"""

SOFTWARE = """
block_designs = ["system.tcl"]
[platform]
cpu = "ps7_cortexa9_0"
[platform.bsp]
standalone_stdout = "ps7_uart_1"
[apps.hello]
sources = ["sw/hello/*.c", "common/msg.c"]
include = ["common"]
[apps.led]
sources = ["sw/led/main.c"]
"""


class VitisTests(RequestCase):
    def setUp(self):
        super().setUp()
        self._write_exe("vitis", VITIS)
        self.calls = Path(self._tmp, "vitis-calls")
        self.ws = Path(self.build("alpha"))
        self.main = Path(self.write("prj/alpha/sw/hello/main.c", "hello"))
        self.write("prj/alpha/common/msg.c", " world")
        self.led = Path(self.write("prj/alpha/sw/led/main.c", "led"))
        self.write("prj/alpha/system.tcl", "create_bd_design system")
        self.xsa = Path(self.caller, "input's file.xsa")
        self.xsa.write_text("original")
        self.external = f"XSA={self.xsa.name}"
        cfg = self.manifest("alpha") + SOFTWARE
        self.manifest_path = Path(self.project("alpha", config=cfg))
        self.hello_elf = self.ws / "vitis/hello/build/hello.elf"
        self.led_elf = self.ws / "vitis/led/build/led.elf"

        # The fake hardware runner normally emits only the RTL products.
        vivado = Path(self.fake_vivado)
        vivado.write_text(
            vivado.read_text().replace(
                'mkdir -p "$root/project"',
                '''
  mkdir -p "$root/xsa" "$root/bit"
  echo early > "$root/xsa/early.xsa"
  echo final > "$root/bit/alpha.xsa"
  mkdir -p "$root/project"''',
            )
        )

    def command(self, *args, ok=True, **env):
        proc = self.make(*args, env=dict(VITIS_CALLS=str(self.calls), FAKE_TOUCH_ALL="1", **env))
        self.assertEqual(proc.returncode == 0, ok, proc.stdout + proc.stderr)
        return proc.stdout + proc.stderr

    def results(self):
        return json.loads((self.ws / "build.json").read_text())["stages"]

    def test_external_generate_and_replay_without_hardware(self):
        self.command("generate", "FLOW=sw", "APP=hello", self.external)
        script = self.ws / "scripts/build.py"
        self.assertNotIn("import dutchman", script.read_text())
        self.assertFalse(self.calls.exists())
        self.assertFalse((self.ws / "scripts/build.tcl").exists())
        self.command("build")
        self.assertEqual(self.hello_elf.read_text(), "hello world")
        self.assertIn("include USER_INCLUDE_DIRECTORIES", self.calls.read_text())
        self.assertFalse(self.led_elf.exists())
        self.assertIn("current", self.command("build", ok=False))
        self.assertEqual(self.vivado_calls(), [])
        self.assertEqual(self.xsa.read_text(), "original")

    def test_combined_build_and_targeted_rebuild(self):
        self.command("generate", "FLOW=all", "STOP=project")
        self.command("build")
        self.assertEqual(len(self.vivado_calls()), 1)
        self.assertEqual(set(self.results()), {"project", "platform", "app:hello", "app:led"})
        before = self.results()
        led = self.led_elf.stat()
        self.main.write_text("updated")
        self.calls.write_text("")
        self.command("build", "FLOW=sw", "APP=hello")
        self.assertEqual(self.hello_elf.read_text(), "updated world")
        self.assertEqual(self.calls.read_text().splitlines(), ["build hello", "dispose"])
        self.assertEqual(led.st_mtime_ns, self.led_elf.stat().st_mtime_ns)
        for stage in ("project", "platform", "app:led"):
            self.assertEqual(before[stage], self.results()[stage])
        self.assertEqual(len(self.vivado_calls()), 1)

    def test_failure_stops_after_hardware(self):
        self.command("build", "FLOW=all", ok=False, FAKE_FAIL_PATTERN="build.tcl")
        self.assertFalse(self.calls.exists())

    def test_source_list_and_bsp_changes_recreate_only_affected_components(self):
        self.command("build", "FLOW=sw", self.external)
        self.write("prj/alpha/sw/hello/extra.c", "extra")
        self.calls.write_text("")
        self.command("build", "FLOW=sw", self.external, "APP=hello")
        self.assertIn("extra", self.hello_elf.read_text())
        self.assertNotIn("platform", self.calls.read_text())
        self.assertTrue(self.led_elf.exists())
        self.manifest_path.write_text(
            self.manifest_path.read_text().replace("ps7_uart_1", "ps7_uart_0")
        )
        self.command("build", "FLOW=sw", self.external, "APP=hello")
        self.assertFalse(self.led_elf.exists())
        self.assertNotIn("app:led", self.results())
        self.assertIn("ps7_uart_0", self.calls.read_text())

    def test_changed_xsa_rebuilds_platform_even_when_size_is_unchanged(self):
        self.command("build", "FLOW=sw", self.external)
        old = self.results()["platform"]
        preview = self.command("build", "FLOW=sw", self.external, "DRYRUN=1")
        self.assertIn("REUSE", preview)
        self.xsa.write_text("replaced")
        preview = self.command("build", "FLOW=sw", self.external, "APP=led", "DRYRUN=1")
        self.assertIn("REPLACE", preview)
        self.assertTrue(self.hello_elf.exists())
        self.command("build", "FLOW=sw", self.external, "APP=led")
        self.assertNotEqual(old, self.results()["platform"])
        self.assertFalse(self.hello_elf.exists())

    def test_app_failure_and_missing_product(self):
        for env in ({"FAIL_APP": "led"}, {"SKIP_APP": "led"}):
            self.command("build", "FLOW=sw", self.external)
            self.command("build", "FLOW=sw", self.external, ok=False, **env)
            self.assertTrue(self.hello_elf.is_file())
            self.assertFalse(self.led_elf.exists())
            self.assertEqual(self.results()["app:hello"]["state"], "success")
            self.assertEqual(self.results()["app:led"]["state"], "failed")
            self.assertIn("RuntimeError", (self.ws / "logs/vitis.log").read_text())

    def test_failed_platform_is_recreated(self):
        self.command("build", "FLOW=sw", self.external, FAIL_PLATFORM="1", ok=False)
        self.assertEqual(self.results()["platform"]["state"], "failed")
        self.command("build", "FLOW=sw", self.external)
        self.assertEqual(self.results()["platform"]["state"], "success")

    def test_app_selection_and_preview(self):
        self.led.unlink()
        self.command("build", "FLOW=sw", self.external, "APP=hello", "DRYRUN=1")
        self.command("build", "FLOW=sw", self.external, ok=False)
        self.assertFalse(self.ws.exists())
        self.assertFalse(self.calls.exists())

    def test_invalid_selectors_refused_before_writing(self):
        for flags in (
            ["FLOW=bad"],
            ["APP=hello"],
            ["FLOW=sw", "STOP=route"],
            ["FLOW=all", self.external],
            ["FLOW=sw", "APP=missing", self.external],
            ["FLOW=sw", "PROJECT=all", self.external],
        ):
            self.command("build", *flags, ok=False)
        self.assertFalse(self.ws.exists())

    def test_scoped_clean_and_recreate(self):
        self.command("build", "FLOW=all")
        self.command("clean", "FLOW=sw", "APP=hello", "DRYRUN=1")
        self.assertTrue(self.hello_elf.exists())
        self.command("clean", "FLOW=sw", "APP=hello")
        self.assertFalse(self.hello_elf.parent.parent.exists())
        self.assertNotIn("app:hello", self.results())
        self.assertTrue(self.led_elf.exists())
        self.command("build", "FLOW=sw", "APP=hello")
        self.command("clean", "FLOW=hw")
        self.assertTrue(self.hello_elf.exists())
        self.assertFalse((self.ws / "xsa").exists())
        self.assertEqual(set(self.results()), {"platform", "app:hello", "app:led"})
        self.command("clean", "FLOW=sw")
        self.assertFalse((self.ws / "vitis").exists())
        self.assertEqual(self.results(), {})

    def test_unmanaged_workspace_preserved(self):
        self.command("generate", "FLOW=sw", self.external)
        foreign = self.ws / "vitis" / "user.txt"
        foreign.parent.mkdir()
        foreign.write_text("untouched")
        self.assertIn("Unknown Vitis workspace", self.command("build", ok=False))
        self.assertEqual(foreign.read_text(), "untouched")
        self.assertFalse(self.calls.exists())

    def test_hardware_only_project_skips_vitis(self):
        self.manifest_path.write_text(self.manifest_path.read_text().split("[platform]")[0])
        self.command("build", "FLOW=all", "STOP=project")
        self.assertFalse(self.calls.exists())
        self.assertEqual(set(self.results()), {"project"})

    def test_external_input_changed_before_lock(self):
        request = parse_command(
            "build",
            root=self.root,
            caller_dir=self.caller,
            project="alpha",
            selectors=["FLOW=sw", self.external],
        )
        with (
            before_lock(lambda: self.xsa.write_text("replaced")),
            self.assertRaisesRegex(DutchmanError, "before the lock"),
        ):
            cli.run_command(request, io.StringIO(), os.environ)
        self.assertFalse(self.ws.exists())

    def test_external_input_removed_before_lock(self):
        request = parse_command(
            "build",
            root=self.root,
            caller_dir=self.caller,
            project="alpha",
            selectors=["FLOW=sw", self.external],
        )
        with before_lock(self.xsa.unlink), self.assertRaisesRegex(DutchmanError, "under the lock"):
            cli.run_command(request, io.StringIO(), os.environ)
        self.assertFalse(self.ws.exists())
