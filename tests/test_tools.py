import os
import stat
import unittest

from dutchman import adapters
from dutchman.errors import ConfigError, DutchmanError
from dutchman.local import LocalSettings, load_local

from helpers import TempConsumer


def make_exe(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("#!/bin/sh\nexit 0\n")
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
    return path


class AdapterTests(TempConsumer):
    def test_unqualified_version_fails_clearly(self):
        with self.assertRaises(DutchmanError) as cm:
            adapters.adapter_for("2019.1")
        self.assertIn("not qualified", str(cm.exception))
        self.assertIn("2025.2", str(cm.exception))

    def test_2025_2_layout_under_install_root(self):
        exe = make_exe(os.path.join(self.root, "x", "2025.2", "Vivado", "bin", "vivado"))
        local = LocalSettings(install_root=os.path.join(self.root, "x"))
        self.assertEqual(adapters.resolve_executable("vivado", "2025.2", local, environ={}), exe)

    def test_env_wins_over_local_file(self):
        exe = make_exe(os.path.join(self.root, "env", "vivado"))
        local = LocalSettings(executables={"vivado": {"2025.2": "/nonexistent"}})
        got = adapters.resolve_executable("vivado", "2025.2", local,
                                          environ={"DUTCHMAN_VIVADO_2025_2": exe})
        self.assertEqual(got, exe)

    def test_not_found_says_what_to_set(self):
        with self.assertRaises(DutchmanError) as cm:
            adapters.resolve_executable("vivado", "2025.2", LocalSettings(),
                                        environ={"DUTCHMAN_XILINX_ROOT": "/nonexistent"})
        msg = str(cm.exception)
        self.assertIn("/nonexistent/2025.2/Vivado/bin/vivado", msg)
        self.assertIn("DUTCHMAN_VIVADO_2025_2", msg)

    def test_child_environment_drops_display(self):
        env = adapters.adapter_for("2025.2").child_environment({"DISPLAY": ":0", "A": "b"})
        self.assertEqual(env, {"A": "b"})

    def test_max_threads_clamped(self):
        a = adapters.adapter_for("2025.2")
        self.assertEqual((a.max_threads(1), a.max_threads(16)), (1, 8))


class LocalFileTests(TempConsumer):
    def test_reads_local_file(self):
        self.write(".dutchman.local.toml", '[tools]\ninstall_root = "/tools/Xilinx"\n'
                                           '[tools.vivado]\n"2025.2" = "/opt/v"\n')
        local = load_local(self.root)
        self.assertEqual(local.install_root, "/tools/Xilinx")
        self.assertEqual(local.explicit("vivado", "2025.2", environ={})[0], "/opt/v")

    def test_unknown_key_in_local_file(self):
        self.write(".dutchman.local.toml", '[tools]\ninstal_root = "/x"\n')
        with self.assertRaises(ConfigError):
            load_local(self.root)

    def test_absent_local_file_is_fine(self):
        self.assertIsNone(load_local(self.root).install_root)


if __name__ == "__main__":
    unittest.main()
