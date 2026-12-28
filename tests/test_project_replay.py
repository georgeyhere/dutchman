"""Tool-free project replay and standalone IP isolation tests (Phase 2G1).

Exercises the Vivado project generator and its IP handling through
tests/fake_vivado.tcl in replay mode (FAKE_VIVADO_REPLAY=1) under plain tclsh:
  * standalone .xci and .xcix files are imported into the build workspace
    before generate_target so output products never land in consumer sources;
  * packaged IP repositories are treated as immutable dependencies;
  * repository setup, IP import, BD replay, wrapper and early XSA run in order;
  * missing core, Vivado export returning 1, Tcl error, missing new BD and
    failed validation all fail, while an authored BD's ordinary numeric return
    is accepted;
  * changed consumer .xci/.xcix re-import cleanly on the next project build;
  * workspace GUI edits are never written back to consumer sources and only
    take effect after explicit engineer copy-back;
  * consumer file contents and directory membership stay unchanged around both
    standalone IP formats and packaged IP repositories.
"""

import io
import os
import shutil
import stat
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

from helpers import cli
from dutchman.shared.config import load_project
from dutchman.shared.errors import ConfigError
from dutchman.vivado.generate import generate, stages_for
from dutchman.shared.files import write_if_changed
from dutchman.vivado.paths import VivadoPaths, project_ip_dirs, standalone_ip_staging_dir

from helpers import EXAMPLES, REPO, TempConsumer

TCLSH = shutil.which("tclsh")
HARNESS = os.path.join(REPO, "tests", "fake_vivado.tcl")


def snapshot_tree(root):
    """Map root and every relative path under it to (None for a folder or the
    file's raw bytes, mtime in ns). A folder's mtime changes whenever an entry
    is created or removed inside it, so a transient lock file shows up too."""
    tree = {".": (None, os.stat(root).st_mtime_ns)}
    for top, dirs, files in os.walk(root):
        dirs.sort()
        files.sort()
        for name in dirs:
            path = os.path.join(top, name)
            tree[os.path.relpath(path, root)] = (None, os.stat(path).st_mtime_ns)
        for name in files:
            path = os.path.join(top, name)
            with open(path, "rb") as f:
                tree[os.path.relpath(path, root)] = (f.read(), os.stat(path).st_mtime_ns)
    return tree


def component_xml(vendor, library, name, version):
    return textwrap.dedent(f"""\
        <?xml version="1.0" encoding="UTF-8"?>
        <spirit:component xmlns:spirit="http://www.spiritconsortium.org/XMLSchema/SPIRIT/1685-2009">
          <spirit:vendor>{vendor}</spirit:vendor>
          <spirit:library>{library}</spirit:library>
          <spirit:name>{name}</spirit:name>
          <spirit:version>{version}</spirit:version>
        </spirit:component>
    """)


class _ReplayBase(TempConsumer):
    """Consumer fixture with a separate isolated temporary build root."""

    folder_name = "my consumer [x] $y"

    def setUp(self):
        super().setUp()
        self.build_root = tempfile.mkdtemp(prefix="dutchman-2g1-build-")
        self.addCleanup(shutil.rmtree, self.build_root, ignore_errors=True)
        self._chmod_restore = []
        self.addCleanup(self._restore_modes)

    def _restore_modes(self):
        for path, mode in reversed(self._chmod_restore):
            if os.path.exists(path):
                os.chmod(path, mode)

    def make_readonly(self, path):
        for top, dirs, files in os.walk(path, topdown=False):
            for name in files:
                p = os.path.join(top, name)
                self._chmod_restore.append((p, stat.S_IMODE(os.stat(p).st_mode)))
                os.chmod(p, 0o444)
            self._chmod_restore.append((top, stat.S_IMODE(os.stat(top).st_mode)))
            os.chmod(top, 0o555)

    def write_bytes(self, rel, data):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def add_packaged_ip(self, repo_rel, core_dir, vendor, library, name, version):
        base = os.path.join(repo_rel, core_dir)
        self.write(os.path.join(base, "component.xml"), component_xml(vendor, library, name, version))
        self.write(os.path.join(base, "hdl", f"{name}.sv"), f"module {name} (); endmodule\n")
        return os.path.join(self.root, repo_rel)

    def run_project(self, config_path, build_root=None, extra_env=None):
        p = load_project(config_path, operation="project")
        layout = VivadoPaths(build_root or self.build_root, p)
        sc = generate(layout, ("project",))
        write_if_changed(sc.path, sc.text)
        env = dict(os.environ, FAKE_VIVADO_REPLAY="1")
        if extra_env:
            env.update(extra_env)
        proc = subprocess.run([TCLSH, HARNESS, sc.path, "", ""],
                              capture_output=True, text=True, env=env)
        calls = [self._parse(line) for line in proc.stdout.splitlines() if line.strip()]
        return p, layout, sc, proc.returncode, calls

    def _parse(self, line):
        out = subprocess.run([TCLSH], input=f"puts [join {{{line}}} \\x1f]",
                             capture_output=True, text=True).stdout.rstrip("\n")
        return out.split("\x1f")

    def make_vivado_shim(self):
        shim_dir = tempfile.mkdtemp(prefix="dutchman-2g1-bin-")
        self.addCleanup(shutil.rmtree, shim_dir, ignore_errors=True)
        os.mkdir(os.path.join(shim_dir, "bin"))
        exe = os.path.join(shim_dir, "bin", "vivado")
        # Runs fake_vivado.tcl in replay mode, writing stdout to the requested -log.
        script = textwrap.dedent(f"""\
            #!/bin/sh
            log=""
            src=""
            while [ $# -gt 0 ]; do
              case "$1" in
                -log) log="$2"; shift ;;
                -source) src="$2"; shift ;;
              esac
              shift
            done
            FAKE_VIVADO_REPLAY=1 {TCLSH!r} {HARNESS!r} "$src" "" "" > "$log" 2>&1
            rc=$?
            cat "$log"
            exit $rc
        """)
        with open(exe, "w", encoding="utf-8") as f:
            f.write(script)
        os.chmod(exe, 0o755)
        return exe


@unittest.skipUnless(TCLSH, "tclsh not installed")
class ProjectReplayTests(_ReplayBase):
    def _config(self, *, ip=(), ip_repos=(), bds=(), rtl=("rtl/top.sv",),
                constraints=("c/a.xdc",), board_part=None, board_repos=(),
                project_pre=(), top="system_wrapper"):
        lines = [
            'name = "demo"',
            "[tools]",
            'vivado = "2026.2"',
            "[device]",
            'part = "xc7z020clg400-1"',
        ]
        if board_part:
            lines.append(f'board_part = "{board_part}"')
        if board_repos or ip_repos:
            lines.append("[repositories]")
            if board_repos:
                lines.append("boards = [" + ", ".join(f'"{r}"' for r in board_repos) + "]")
            if ip_repos:
                lines.append("ip = [" + ", ".join(f'"{r}"' for r in ip_repos) + "]")
        if project_pre:
            lines.append("[project.hooks]")
            lines.append("pre = [" + ", ".join(f'"{h}"' for h in project_pre) + "]")
        lines.extend(["[sources]", f'top = "{top}"'])
        if rtl:
            lines.append("rtl = [" + ", ".join(f'"{f}"' for f in rtl) + "]")
        if ip:
            lines.append("ip = [" + ", ".join(f'"{f}"' for f in ip) + "]")
        if constraints:
            lines.append("constraints = [" + ", ".join(f'"{f}"' for f in constraints) + "]")
        if bds:
            lines.append("block_designs = [" + ", ".join(bds) + "]")
        return "\n".join(lines) + "\n"

    def test_mixed_ip_generation_and_replay(self):
        self.write("prj/demo/rtl/top.sv", "module top(); endmodule")
        self.write("prj/demo/ip/existing.xci", "VLNV=xilinx.com:ip:clk_wiz:6.0")
        self.write("prj/demo/ip/fifo.xcix", "VLNV=xilinx.com:ip:fifo_generator:13.2")
        script = "ip/create clock [0].tcl"
        create = "create_ip -name clk_wiz -module_name clock_0"
        setting = "set_property CONFIG.CLKOUT1_REQUESTED_OUT_FREQ 100 [get_ips clock_0]"
        source = Path(self.write("prj/demo/" + script, create + "\n" + setting))
        cfg = self.write(
            "prj/demo/dutchman.toml",
            self._config(
                ip=("ip/existing.xci", "ip/*.tcl", "ip/fifo.xcix"),
                constraints=(),
                top="top",
            ),
        )

        before = snapshot_tree(self.root)
        _, layout, _, rc, calls = self.run_project(cfg)
        self.assertEqual(rc, 0, calls)
        self.assertEqual(snapshot_tree(self.root), before)
        names = [c[1] for c in calls if c[0] == "CALL"]
        self.assertEqual(
            [n for n in names if n in ("create_ip", "import_ip")],
            ["import_ip", "create_ip", "import_ip"],
        )
        targets = [c[-1] for c in calls if c[1] == "generate_target"]
        self.assertEqual(
            [Path(path).name for path in targets], ["existing.xci", "clock_0.xci", "fifo.xcix"]
        )
        self.assertTrue(all(Path(path).is_relative_to(layout.root) for path in targets))
        self.assertNotIn("write_hw_platform", names)
        self.assertNotIn("make_wrapper", names)
        self.assertIn(
            ["CALL", "set_property", "CONFIG.CLKOUT1_REQUESTED_OUT_FREQ", "100", "clock_0"], calls
        )

        # Rebuilding the same project replaces any stale workspace IP and reruns the script.
        Path(targets[1]).write_text("stale")
        source.write_text(create + "\n" + setting.replace("100", "50"))
        _, _, _, rc, calls = self.run_project(cfg)
        self.assertEqual(rc, 0, calls)
        self.assertIn(
            ["CALL", "set_property", "CONFIG.CLKOUT1_REQUESTED_OUT_FREQ", "50", "clock_0"], calls
        )
        self.assertNotIn("stale", Path(targets[1]).read_text())

    def test_invalid_ip_scripts_stop_before_output_generation(self):
        create = "create_ip -name clk_wiz -module_name clock_0"
        self.write("prj/demo/ip/first.tcl", create)
        cfg = self.write(
            "prj/demo/dutchman.toml",
            self._config(
                ip=("ip/first.tcl", "ip/second.tcl"),
                rtl=(),
                constraints=(),
                top="top",
            ),
        )
        for script, reason in (
            ("set frequency 100", "found 0"),
            (create, "Duplicate IP module"),
            ("error {bad frequency}", "bad frequency"),
            (f"create_ip -name clk_wiz -module_name other -dir {{{self.build_root}}}", "Omit -dir"),
            (
                create.replace("clock_0", "clock_1") + "\n" + create.replace("clock_0", "clock_2"),
                "found 2",
            ),
        ):
            with self.subTest(reason=reason):
                self.write("prj/demo/ip/second.tcl", script)
                _, _, _, rc, calls = self.run_project(cfg)
                self.assertNotEqual(rc, 0)
                self.assertIn("second.tcl", calls[-1][1])
                self.assertIn(reason, calls[-1][1])
                self.assertNotIn("generate_target", [c[1] for c in calls])

    def test_rtl_ip_demo_creates_all_three_cores_without_block_design(self):
        cfg = os.path.join(EXAMPLES, "rtl_ip", "dutchman.toml")
        _, _, _, rc, calls = self.run_project(cfg)
        self.assertEqual(rc, 0, calls)
        targets = [Path(c[-1]).stem for c in calls if c[1] == "generate_target"]
        self.assertEqual(targets, ["clk_wiz_0", "clk_wiz_1", "axi_gpio_0"])
        self.assertFalse({"write_hw_platform", "make_wrapper", "import_ip"} & {c[1] for c in calls})

    def test_ordered_repo_setup_ip_import_bd_and_outputs(self):
        os.makedirs(os.path.join(self.root, "prj/demo/boards"))
        repo_a = self.add_packaged_ip("ip_repo_a", "pulse_counter",
                                      "example.org", "user", "pulse_counter", "1.0")
        repo_b = self.add_packaged_ip("ip_repo_b", "scaler",
                                      "example.org", "user", "scaler", "1.0")
        self.write("prj/demo/rtl/top.sv", "module system_wrapper(); endmodule\n")
        self.write("prj/demo/c/a.xdc", "# timing\n")
        self.write("prj/demo/ip/clk_wiz_0.xci", "VLNV=xilinx.com:ip:clk_wiz:6.0\nFREQ=100\n")
        self.write_bytes("prj/demo/ip/fifo_0.xcix", b"XCIX\x00VLNV=xilinx.com:ip:fifo_generator:13.2\nDEPTH=64\n")
        self.write("prj/demo/ip/notes.txt", "sibling file stays untouched\n")
        self.write("prj/demo/bd/system.tcl", textwrap.dedent("""\
            create_bd_design system
            create_bd_cell -type ip -vlnv example.org:user:pulse_counter:1.0 counter_0
            create_bd_cell -type ip -vlnv example.org:user:scaler:1.0 scaler_0
        """))
        cfg = self.write("prj/demo/dutchman.toml", self._config(
            board_part="digilentinc.com:zybo-z7-20:part0:1.2",
            board_repos=("boards",),
            ip_repos=("../../ip_repo_a", "../../ip_repo_b"),
            ip=("ip/clk_wiz_0.xci", "ip/fifo_0.xcix"),
            bds=('{ script = "bd/system.tcl", format = "authored" }',),
        ))

        before = snapshot_tree(self.root)
        p, layout, sc, rc, calls = self.run_project(cfg)
        self.assertEqual(rc, 0, calls)
        self.assertEqual(snapshot_tree(self.root), before)

        # Verify command ordering: repos -> catalog refresh -> IP cleanup/import -> BD -> IP targets -> top/order -> early XSA.
        cmds = [c for c in calls if c[0] == "CALL"]
        names = [c[1] for c in cmds]
        idx_board_repo = next(i for i, c in enumerate(cmds) if c[1:3] == ["set_param", "board.repoPaths"])
        idx_create = names.index("create_project")
        idx_ip_repos = next(i for i, c in enumerate(cmds) if c[1:3] == ["set_property", "ip_repo_paths"])
        idx_catalog = names.index("update_ip_catalog")
        self.assertEqual(cmds[idx_catalog][1:], ["update_ip_catalog", "-rebuild"])
        idx_del_ip = [i for i, c in enumerate(cmds) if c[1:3] == ["file", "delete"]]
        idx_import = [i for i, c in enumerate(cmds) if c[1] == "import_ip"]
        idx_source_bd = names.index("source")
        idx_validate = names.index("validate_bd_design")
        idx_save = names.index("save_bd_design")
        idx_wrapper = names.index("make_wrapper")
        idx_gen_targets = [i for i, c in enumerate(cmds) if c[1] == "generate_target"]
        idx_top = next(i for i, c in enumerate(cmds) if c[1:3] == ["set_property", "top"])
        idx_compile_order = names.index("update_compile_order")
        idx_xsa = names.index("write_hw_platform")

        self.assertLess(idx_board_repo, idx_create)
        self.assertLess(idx_create, idx_ip_repos)
        self.assertLess(idx_ip_repos, idx_catalog)
        self.assertEqual(cmds[idx_catalog][2:], ["-rebuild"])
        self.assertEqual(self._parse(cmds[idx_ip_repos][3]), [repo_a, repo_b])

        # .srcs and .gen IP folders plus the staging folder.
        self.assertEqual(len(idx_del_ip), 3)
        self.assertEqual(len(idx_import), 2)
        self.assertLess(idx_catalog, idx_del_ip[0])
        self.assertLess(idx_del_ip[-1], idx_import[0])
        self.assertLess(idx_import[0], idx_import[1])
        self.assertLess(idx_catalog, idx_source_bd)
        self.assertLess(idx_source_bd, idx_validate)
        self.assertLess(idx_validate, idx_save)
        self.assertLess(idx_save, idx_wrapper)
        # Three generate_target calls: 1 for BD, 2 for imported standalone IPs.
        self.assertEqual(len(idx_gen_targets), 3)
        self.assertLess(idx_import[-1], idx_gen_targets[1])
        self.assertLess(idx_gen_targets[-1], idx_top)
        self.assertLess(idx_top, idx_compile_order)
        self.assertLess(idx_compile_order, idx_xsa)

        # Standalone IP paths must never be passed to add_files; generate_target must only see workspace copies.
        consumer_ips = {os.path.join(p.root, "ip", "clk_wiz_0.xci"),
                        os.path.join(p.root, "ip", "fifo_0.xcix")}
        for c in cmds:
            if c[1] == "add_files":
                added = set(self._parse(c[-1]))
                self.assertTrue(added.isdisjoint(consumer_ips), c)
            if c[1] == "generate_target":
                targets = self._parse(c[-1])
                for t in targets:
                    self.assertTrue(t.startswith(layout.project_dir + os.sep), t)
                    self.assertNotIn(t, consumer_ips)

        # Verify workspace copies, output products, wrapper, project .xpr and early XSA exist.
        self.assertTrue(os.path.isfile(layout.xpr))
        self.assertTrue(os.path.isfile(layout.early_xsa))
        self.assertEqual(sc.stages[0].outputs, (layout.xpr, layout.early_xsa))
        self.assertTrue(os.path.isfile(os.path.join(
            layout.project_dir, "demo.srcs", "sources_1", "ip", "clk_wiz_0", "clk_wiz_0.xci")))
        self.assertTrue(os.path.isfile(os.path.join(
            layout.project_dir, "demo.srcs", "sources_1", "ip", "fifo_0.xcix")))
        self.assertTrue(os.path.isfile(os.path.join(
            layout.project_dir, "demo.gen", "sources_1", "ip", "clk_wiz_0", "clk_wiz_0_sim_netlist.v")))
        self.assertTrue(os.path.isfile(os.path.join(
            layout.project_dir, "demo.gen", "sources_1", "ip", "fifo_0", "fifo_0_stub.v")))
        self.assertTrue(os.path.isfile(os.path.join(
            layout.project_dir, "demo.gen", "sources_1", "bd", "system", "hdl", "system_wrapper.v")))

    def test_both_standalone_ip_formats_keep_readonly_consumer_unchanged_and_omit_early_xsa(self):
        self.write("prj/demo/rtl/top.sv", "module top(); endmodule\n")
        self.write("prj/demo/c/a.xdc", "# timing\n")
        self.write("prj/demo/ip/clk_wiz_0.xci", "VLNV=xilinx.com:ip:clk_wiz:6.0\nFREQ=100\n")
        self.write_bytes("prj/demo/ip/fifo_0.xcix", b"XCIX\x00VLNV=xilinx.com:ip:fifo_generator:13.2\nDEPTH=32\n")
        self.write("prj/demo/ip/keep.txt", "untouched\n")

        cases = (
            ("xci_only", ("ip/clk_wiz_0.xci",)),
            ("xcix_only", ("ip/fifo_0.xcix",)),
            ("both", ("ip/clk_wiz_0.xci", "ip/fifo_0.xcix")),
        )
        # Lock the consumer IP directory read-only so any write attempt would fail at OS level too.
        self.make_readonly(os.path.join(self.root, "prj", "demo", "ip"))
        for label, ip_list in cases:
            with self.subTest(label=label):
                cfg = self.write("prj/demo/dutchman.toml", self._config(ip=ip_list, top="top"))
                before = snapshot_tree(self.root)
                build_dir = os.path.join(self.build_root, label)
                _, layout, sc, rc, calls = self.run_project(cfg, build_root=build_dir)
                self.assertEqual(rc, 0, calls)
                self.assertEqual(snapshot_tree(self.root), before)
                names = [c[1] for c in calls if c[0] == "CALL"]
                self.assertNotIn("make_wrapper", names)
                self.assertNotIn("write_hw_platform", names)
                self.assertEqual(sc.stages[0].outputs, (layout.xpr,))
                self.assertFalse(os.path.exists(layout.early_xsa))

    def test_changed_consumer_xci_and_xcix_reimport_on_next_project_build(self):
        self.write("prj/demo/rtl/top.sv", "module top(); endmodule\n")
        self.write("prj/demo/c/a.xdc", "# timing\n")
        xci_src = self.write("prj/demo/ip/clk_wiz_0.xci", "VLNV=xilinx.com:ip:clk_wiz:6.0\nFREQ=100\n")
        xcix_src = self.write_bytes("prj/demo/ip/fifo_0.xcix",
                                    b"XCIX\x00VLNV=xilinx.com:ip:fifo_generator:13.2\nDEPTH=64\n")
        cfg = self.write("prj/demo/dutchman.toml",
                         self._config(ip=("ip/clk_wiz_0.xci", "ip/fifo_0.xcix"), top="top"))

        _, layout, _, rc1, calls1 = self.run_project(cfg)
        self.assertEqual(rc1, 0, calls1)
        ws_xci = os.path.join(layout.project_dir, "demo.srcs", "sources_1", "ip", "clk_wiz_0", "clk_wiz_0.xci")
        ws_xcix = os.path.join(layout.project_dir, "demo.srcs", "sources_1", "ip", "fifo_0.xcix")
        ws_netlist = os.path.join(layout.project_dir, "demo.gen", "sources_1", "ip", "clk_wiz_0",
                                  "clk_wiz_0_sim_netlist.v")
        with open(ws_xci, encoding="utf-8") as f:
            self.assertIn("FREQ=100", f.read())
        with open(ws_xcix, "rb") as f:
            self.assertIn(b"DEPTH=64", f.read())

        # Modify consumer standalone IP inputs and rebuild in the same workspace.
        with open(xci_src, "w", encoding="utf-8") as f:
            f.write("VLNV=xilinx.com:ip:clk_wiz:6.0\nFREQ=200\n")
        with open(xcix_src, "wb") as f:
            f.write(b"XCIX\x00VLNV=xilinx.com:ip:fifo_generator:13.2\nDEPTH=128\n")
        before_second = snapshot_tree(self.root)

        _, _, _, rc2, calls2 = self.run_project(cfg)
        self.assertEqual(rc2, 0, calls2)
        self.assertEqual(snapshot_tree(self.root), before_second)
        with open(ws_xci, encoding="utf-8") as f:
            self.assertIn("FREQ=200", f.read())
        with open(ws_netlist, encoding="utf-8") as f:
            self.assertIn("FREQ=200", f.read())
        with open(ws_xcix, "rb") as f:
            data = f.read()
            self.assertIn(b"DEPTH=128", data)
            self.assertNotIn(b"DEPTH=64", data)
            self.assertIn(b"GENERATED_TARGET=all", data)

    def _xpr_import_paths(self, layout):
        with open(layout.xpr, encoding="utf-8") as f:
            return [ln.split("=", 1)[1] for ln in f.read().splitlines()
                    if ln.startswith("ImportPath=")]

    def test_standalone_ip_imports_a_staged_workspace_copy_for_both_formats(self):
        self.write("prj/demo/rtl/top.sv", "module top(); endmodule\n")
        self.write("prj/demo/c/a.xdc", "# timing\n")
        self.write("prj/demo/ip/clk_wiz_0.xci", "VLNV=xilinx.com:ip:clk_wiz:6.0\nFREQ=100\n")
        self.write_bytes("prj/demo/ip/fifo_0.xcix", b"XCIX\x00VLNV=xilinx.com:ip:fifo_generator:13.2\nDEPTH=32\n")
        self.write("prj/demo/ip/keep.txt", "untouched\n")
        ip_dir = os.path.join(self.root, "prj", "demo", "ip")

        for label, rel in (("xci", "ip/clk_wiz_0.xci"), ("xcix", "ip/fifo_0.xcix")):
            with self.subTest(label=label):
                cfg = self.write("prj/demo/dutchman.toml", self._config(ip=(rel,), top="top"))
                before = snapshot_tree(self.root)
                members = sorted(os.listdir(ip_dir))
                p, layout, sc, rc, calls = self.run_project(
                    cfg, build_root=os.path.join(self.build_root, label))
                self.assertEqual(rc, 0, calls)

                # Contents, mtimes and membership of the consumer are unchanged:
                # no .Xil lock folder beside the consumer file.
                self.assertEqual(snapshot_tree(self.root), before)
                self.assertEqual(sorted(os.listdir(ip_dir)), members)
                self.assertFalse(os.path.lexists(os.path.join(ip_dir, ".Xil")))

                # The consumer file is copied into the workspace, and only the copy is imported.
                src = p.ip[0]
                staging = standalone_ip_staging_dir(layout.project_dir)
                self.assertTrue(staging.startswith(layout.root + os.sep), staging)
                staged = os.path.join(staging, "1", os.path.basename(rel))
                cmds = [c for c in calls if c[0] == "CALL"]
                copies = [i for i, c in enumerate(cmds) if c[1:3] == ["file", "copy"]]
                imports = [i for i, c in enumerate(cmds) if c[1] == "import_ip"]
                self.assertEqual([cmds[i][3:] for i in copies], [["-force", src, staged]])
                self.assertEqual([self._parse(cmds[i][-1]) for i in imports], [[staged]])
                self.assertLess(copies[0], imports[0])
                with open(src, "rb") as a, open(staged, "rb") as b:
                    self.assertEqual(a.read(), b.read())

                # Vivado's lock folder lands beside the staged copy, inside the workspace.
                staged_xil = os.path.join(staging, "1", ".Xil")
                self.assertEqual(os.path.isdir(staged_xil), label == "xcix")

                # The project records a workspace-local import source.
                self.assertEqual(self._xpr_import_paths(layout), [staged])

    def test_staging_refreshes_from_consumer_each_build_and_never_writes_back(self):
        self.write("prj/demo/rtl/top.sv", "module top(); endmodule\n")
        self.write("prj/demo/c/a.xdc", "# timing\n")
        xci_src = self.write("prj/demo/ip/clk_wiz_0.xci", "VLNV=xilinx.com:ip:clk_wiz:6.0\nFREQ=100\n")
        xcix_src = self.write_bytes("prj/demo/ip/fifo_0.xcix",
                                    b"XCIX\x00VLNV=xilinx.com:ip:fifo_generator:13.2\nDEPTH=64\n")
        cfg = self.write("prj/demo/dutchman.toml",
                         self._config(ip=("ip/clk_wiz_0.xci", "ip/fifo_0.xcix"), top="top"))

        _, layout, _, rc1, calls1 = self.run_project(cfg)
        self.assertEqual(rc1, 0, calls1)
        staging = standalone_ip_staging_dir(layout.project_dir)
        staged_xci = os.path.join(staging, "1", "clk_wiz_0.xci")
        staged_xcix = os.path.join(staging, "2", "fifo_0.xcix")
        ws_xcix = os.path.join(layout.project_dir, "demo.srcs", "sources_1", "ip", "fifo_0.xcix")
        self.assertEqual(self._xpr_import_paths(layout), [staged_xci, staged_xcix])

        # Workspace-side edits (staged copies, a stray file, the imported copy) and a
        # consumer change before the next build.
        for path in (staged_xci, staged_xcix, ws_xcix):
            with open(path, "w", encoding="utf-8") as f:
                f.write("TAMPERED IN WORKSPACE\n")
        stray = os.path.join(staging, "stale.txt")
        with open(stray, "w", encoding="utf-8") as f:
            f.write("left over\n")
        with open(xcix_src, "wb") as f:
            f.write(b"XCIX\x00VLNV=xilinx.com:ip:fifo_generator:13.2\nDEPTH=128\n")
        before = snapshot_tree(self.root)

        _, _, _, rc2, calls2 = self.run_project(cfg)
        self.assertEqual(rc2, 0, calls2)
        # No write-back: the consumer is exactly as the engineer left it.
        self.assertEqual(snapshot_tree(self.root), before)
        self.assertFalse(os.path.lexists(os.path.join(self.root, "prj", "demo", "ip", ".Xil")))
        # Staging was cleared and refreshed from the consumer, then re-imported.
        self.assertFalse(os.path.exists(stray))
        for src, staged in ((xci_src, staged_xci), (xcix_src, staged_xcix)):
            with open(src, "rb") as a, open(staged, "rb") as b:
                self.assertEqual(a.read(), b.read())
        with open(ws_xcix, "rb") as f:
            data = f.read()
        self.assertIn(b"DEPTH=128", data)
        self.assertNotIn(b"TAMPERED", data)
        self.assertTrue(os.path.isdir(os.path.join(staging, "2", ".Xil")))
        self.assertEqual(self._xpr_import_paths(layout), [staged_xci, staged_xcix])
        # The staging folder is cleared before project.pre, with the workspace IP folders.
        cmds = [c for c in calls2 if c[0] == "CALL"]
        dels = [c[-1] for c in cmds if c[1:3] == ["file", "delete"]]
        self.assertIn(staging, dels)

    def test_gui_edits_never_write_back_and_explicit_copy_back_replays_in_fresh_root(self):
        self.write("prj/demo/rtl/top.sv", "module top(); endmodule\n")
        self.write("prj/demo/c/a.xdc", "# timing\n")
        xci_src = self.write("prj/demo/ip/clk_wiz_0.xci", "VLNV=xilinx.com:ip:clk_wiz:6.0\nFREQ=100\n")
        cfg = self.write("prj/demo/dutchman.toml", self._config(ip=("ip/clk_wiz_0.xci",), top="top"))

        build_one = os.path.join(self.build_root, "first")
        _, layout1, _, rc1, calls1 = self.run_project(cfg, build_root=build_one)
        self.assertEqual(rc1, 0, calls1)

        # Simulate an engineer editing the workspace copy in the Vivado GUI.
        ws_xci1 = os.path.join(layout1.project_dir, "demo.srcs", "sources_1", "ip", "clk_wiz_0", "clk_wiz_0.xci")
        with open(ws_xci1, "w", encoding="utf-8") as f:
            f.write("VLNV=xilinx.com:ip:clk_wiz:6.0\nFREQ=250_GUI\n")

        # Rebuilding must never copy GUI edits back to consumer; workspace reverts to consumer source.
        before = snapshot_tree(self.root)
        _, _, _, rc2, calls2 = self.run_project(cfg, build_root=build_one)
        self.assertEqual(rc2, 0, calls2)
        self.assertEqual(snapshot_tree(self.root), before)
        with open(xci_src, encoding="utf-8") as f:
            self.assertIn("FREQ=100", f.read())
        with open(ws_xci1, encoding="utf-8") as f:
            self.assertIn("FREQ=100", f.read())

        # Explicit engineer copy-back: edit in GUI, copy back to consumer, replay in a fresh build root.
        with open(ws_xci1, "w", encoding="utf-8") as f:
            f.write("VLNV=xilinx.com:ip:clk_wiz:6.0\nFREQ=250_GUI\n")
        shutil.copyfile(ws_xci1, xci_src)
        after_copyback = snapshot_tree(self.root)

        build_fresh = os.path.join(self.build_root, "replay")
        _, layout_fresh, _, rc3, calls3 = self.run_project(cfg, build_root=build_fresh)
        self.assertEqual(rc3, 0, calls3)
        self.assertEqual(snapshot_tree(self.root), after_copyback)
        ws_xci_fresh = os.path.join(layout_fresh.project_dir, "demo.srcs", "sources_1", "ip",
                                    "clk_wiz_0", "clk_wiz_0.xci")
        with open(ws_xci_fresh, encoding="utf-8") as f:
            self.assertIn("FREQ=250_GUI", f.read())

    def test_packaged_ip_repo_is_immutable_and_missing_repo_fails_validation(self):
        repo = self.add_packaged_ip("ip_lib", "pulse_counter",
                                    "example.org", "user", "pulse_counter", "1.0")
        self.write("prj/demo/rtl/top.sv", "module system_wrapper(); endmodule\n")
        self.write("prj/demo/c/a.xdc", "# timing\n")
        self.write("prj/demo/bd/system.tcl", textwrap.dedent("""\
            create_bd_design system
            create_bd_cell -type ip -vlnv example.org:user:pulse_counter:1.0 counter_0
        """))
        missing_cfg = self.write("prj/demo/missing.toml", self._config(
            ip_repos=("../../does_not_exist",),
            bds=('{ script = "bd/system.tcl", format = "authored" }',),
        ))
        with self.assertRaisesRegex(ConfigError, "folder not found: ../../does_not_exist"):
            load_project(missing_cfg, operation="project")

        cfg = self.write("prj/demo/dutchman.toml", self._config(
            ip_repos=("../../ip_lib",),
            bds=('{ script = "bd/system.tcl", format = "authored" }',),
        ))
        self.make_readonly(repo)
        before_repo = snapshot_tree(repo)
        _, _, _, rc, calls = self.run_project(cfg)
        self.assertEqual(rc, 0, calls)
        self.assertEqual(snapshot_tree(repo), before_repo)

    def test_missing_core_fails_for_authored_bd_exported_bd_and_standalone_ip(self):
        repo = self.add_packaged_ip("ip_lib", "pulse_counter",
                                    "example.org", "user", "pulse_counter", "1.0")
        self.write("prj/demo/rtl/top.sv", "module system_wrapper(); endmodule\n")
        self.write("prj/demo/c/a.xdc", "# timing\n")

        # 1. Authored BD requests version 2.0 when only 1.0 exists in ip_lib.
        self.write("prj/demo/bd/authored_missing.tcl", textwrap.dedent("""\
            create_bd_design system
            create_bd_cell -type ip -vlnv example.org:user:pulse_counter:2.0 counter_0
        """))
        cfg_authored = self.write("prj/demo/authored.toml", self._config(
            ip_repos=("../../ip_lib",),
            bds=('{ script = "bd/authored_missing.tcl", format = "authored" }',),
        ))
        _, layout_a, _, rc, calls = self.run_project(cfg_authored,
                                                     build_root=os.path.join(self.build_root, "miss_authored"))
        self.assertEqual(rc, 1)
        self.assertEqual(calls[-1][0], "ERROR")
        self.assertIn("example.org:user:pulse_counter:2.0", calls[-1][1])
        self.assertIn(repo, calls[-1][1])
        self.assertFalse(os.path.exists(layout_a.early_xsa))
        self.assertNotIn("make_wrapper", [c[1] for c in calls if c[0] == "CALL"])

        # 2. Exported BD (write_bd_tcl style) checks get_ipdefs and returns 1 on missing core.
        self.write("prj/demo/bd/exported_missing.tcl", textwrap.dedent("""\
            set missing [get_ipdefs -all -vlnv example.org:user:pulse_counter:2.0]
            if {[llength $missing] == 0} {
                puts "ERROR: missing IP example.org:user:pulse_counter:2.0"
                return 1
            }
            create_bd_design system
        """))
        cfg_exported = self.write("prj/demo/exported.toml", self._config(
            ip_repos=("../../ip_lib",),
            bds=('"bd/exported_missing.tcl"',),
        ))
        _, layout_e, _, rc, calls = self.run_project(cfg_exported,
                                                     build_root=os.path.join(self.build_root, "miss_exported"))
        self.assertEqual(rc, 1)
        self.assertEqual(calls[-1][0], "ERROR")
        self.assertIn("returned 1", calls[-1][1])
        self.assertIn(repo, calls[-1][1])
        self.assertFalse(os.path.exists(layout_e.early_xsa))

        # 3. Standalone .xci referencing a missing custom core VLNV.
        self.write("prj/demo/ip/custom_bad.xci", "VLNV=example.org:user:pulse_counter:2.0\n")
        cfg_xci = self.write("prj/demo/xci_missing.toml", self._config(
            ip_repos=("../../ip_lib",),
            ip=("ip/custom_bad.xci",),
            top="top",
        ))
        _, _, _, rc, calls = self.run_project(cfg_xci,
                                              build_root=os.path.join(self.build_root, "miss_xci"))
        self.assertEqual(rc, 1)
        self.assertEqual(calls[-1][0], "ERROR")
        self.assertIn("example.org:user:pulse_counter:2.0", calls[-1][1])
        self.assertIn(repo, calls[-1][1])
        self.assertNotIn("generate_target", [c[1] for c in calls if c[0] == "CALL"])

    def test_exported_bd_return_codes_and_authored_numeric_return(self):
        self.write("prj/demo/rtl/top.sv", "module system_wrapper(); endmodule\n")
        self.write("prj/demo/c/a.xdc", "# timing\n")

        # Exported returning 1 fails even if a BD was created before returning 1.
        self.write("prj/demo/bd/exp_fail.tcl", "create_bd_design system\nreturn 1\n")
        cfg = self.write("prj/demo/dutchman.toml", self._config(bds=('"bd/exp_fail.tcl"',)))
        _, layout, _, rc, calls = self.run_project(cfg, build_root=os.path.join(self.build_root, "exp1"))
        self.assertEqual(rc, 1)
        self.assertEqual(calls[-1][0], "ERROR")
        self.assertIn("returned 1", calls[-1][1])
        self.assertFalse(os.path.exists(layout.early_xsa))

        # Exported returning 0 succeeds.
        self.write("prj/demo/bd/exp_ok.tcl", "create_bd_design system\nreturn 0\n")
        cfg = self.write("prj/demo/dutchman.toml", self._config(bds=('"bd/exp_ok.tcl"',)))
        _, layout, _, rc, calls = self.run_project(cfg, build_root=os.path.join(self.build_root, "exp0"))
        self.assertEqual(rc, 0, calls)
        self.assertTrue(os.path.isfile(layout.early_xsa))
        self.assertTrue(os.path.isfile(os.path.join(
            layout.project_dir, "demo.gen", "sources_1", "bd", "system", "hdl", "system_wrapper.v")))

        # Authored script whose final return is an ordinary integer (1 or 42) succeeds.
        for label, tail in (("return_one", "return 1"), ("expr_42", "expr {42}")):
            with self.subTest(label=label):
                self.write(f"prj/demo/bd/{label}.tcl", f"create_bd_design system\n{tail}\n")
                cfg = self.write("prj/demo/dutchman.toml", self._config(
                    bds=(f'{{ script = "bd/{label}.tcl", format = "authored" }}',),
                ))
                _, layout, _, rc, calls = self.run_project(cfg,
                                                           build_root=os.path.join(self.build_root, label))
                self.assertEqual(rc, 0, calls)
                self.assertTrue(os.path.isfile(layout.early_xsa))
                self.assertTrue(os.path.isfile(os.path.join(
                    layout.project_dir, "demo.gen", "sources_1", "bd", "system", "hdl", "system_wrapper.v")))

    def test_bd_tcl_error_missing_new_bd_and_failed_validation(self):
        self.write("prj/demo/rtl/top.sv", "module system_wrapper(); endmodule\n")
        self.write("prj/demo/c/a.xdc", "# timing\n")

        # 1. Tcl error in both exported and authored BD scripts.
        self.write("prj/demo/bd/tcl_err.tcl", 'create_bd_design system\nerror "broken connection"\n')
        for fmt in ("exported", "authored"):
            with self.subTest(case="tcl_error", fmt=fmt):
                cfg = self.write("prj/demo/dutchman.toml", self._config(
                    bds=(f'{{ script = "bd/tcl_err.tcl", format = "{fmt}" }}',),
                ))
                _, layout, _, rc, calls = self.run_project(
                    cfg, build_root=os.path.join(self.build_root, f"err_{fmt}"))
                self.assertEqual(rc, 1)
                self.assertEqual(calls[-1][0], "ERROR")
                self.assertIn("broken connection", calls[-1][1])
                self.assertNotIn("validate_bd_design", [c[1] for c in calls if c[0] == "CALL"])
                self.assertFalse(os.path.exists(layout.early_xsa))

        # 2. Script succeeds cleanly without creating any new BD (exported and authored).
        self.write("prj/demo/bd/no_bd.tcl", "set x 1\nreturn 0\n")
        for fmt in ("exported", "authored"):
            with self.subTest(case="missing_new_bd", fmt=fmt):
                cfg = self.write("prj/demo/dutchman.toml", self._config(
                    bds=(f'{{ script = "bd/no_bd.tcl", format = "{fmt}" }}',),
                ))
                _, layout, _, rc, calls = self.run_project(
                    cfg, build_root=os.path.join(self.build_root, f"nobd_{fmt}"))
                self.assertEqual(rc, 1)
                self.assertEqual(calls[-1][0], "ERROR")
                self.assertIn("created no block design", calls[-1][1])
                self.assertFalse(os.path.exists(layout.early_xsa))

        # 3. Second BD script creates no new BD even though the first did.
        self.write("prj/demo/bd/first.tcl", "create_bd_design first\n")
        cfg = self.write("prj/demo/dutchman.toml", self._config(
            bds=('{ script = "bd/first.tcl", format = "authored" }',
                 '{ script = "bd/no_bd.tcl", format = "authored" }'),
        ))
        _, layout, _, rc, calls = self.run_project(cfg, build_root=os.path.join(self.build_root, "second_nobd"))
        self.assertEqual(rc, 1)
        self.assertEqual(calls[-1][0], "ERROR")
        self.assertIn("created no block design", calls[-1][1])
        self.assertFalse(os.path.exists(layout.early_xsa))

        # 4. Failed validation stops before save_bd_design, generate_target, make_wrapper and early XSA.
        self.write("prj/demo/bd/invalid.tcl", textwrap.dedent("""\
            create_bd_design system
            set_property CONFIG.INVALID 1 [current_bd_design]
        """))
        cfg = self.write("prj/demo/dutchman.toml", self._config(
            bds=('{ script = "bd/invalid.tcl", format = "authored" }',),
        ))
        _, layout, _, rc, calls = self.run_project(cfg, build_root=os.path.join(self.build_root, "bad_val"))
        self.assertEqual(rc, 1)
        self.assertEqual(calls[-1][0], "ERROR")
        self.assertIn("validation failed", calls[-1][1])
        names = [c[1] for c in calls if c[0] == "CALL"]
        self.assertIn("validate_bd_design", names)
        self.assertNotIn("save_bd_design", names)
        self.assertNotIn("generate_target", names)
        self.assertNotIn("make_wrapper", names)
        self.assertNotIn("write_hw_platform", names)
        self.assertFalse(os.path.exists(layout.early_xsa))

    def test_cli_project_end_to_end_with_fake_vivado_replay(self):
        self.add_packaged_ip("ip_lib", "pulse_counter",
                             "example.org", "user", "pulse_counter", "1.0")
        self.write("prj/demo/rtl/top.sv", "module system_wrapper(); endmodule\n")
        self.write("prj/demo/c/a.xdc", "# timing\n")
        xci_src = self.write("prj/demo/ip/clk_wiz_0.xci", "VLNV=xilinx.com:ip:clk_wiz:6.0\nFREQ=100\n")
        self.write_bytes("prj/demo/ip/fifo_0.xcix", b"XCIX\x00VLNV=xilinx.com:ip:fifo_generator:13.2\nDEPTH=16\n")
        self.write("prj/demo/bd/system.tcl", textwrap.dedent("""\
            create_bd_design system
            create_bd_cell -type ip -vlnv example.org:user:pulse_counter:1.0 counter_0
            return 7
        """))
        self.write("prj/demo/dutchman.toml", self._config(
            ip_repos=("../../ip_lib",),
            ip=("ip/clk_wiz_0.xci", "ip/fifo_0.xcix"),
            bds=('{ script = "bd/system.tcl", format = "authored" }',),
        ))
        vivado = self.make_vivado_shim()
        env = dict(os.environ, PATH=os.path.dirname(vivado) + ":" + os.defpath)

        # Dry run writes nothing.
        before = snapshot_tree(self.root)
        buf = io.StringIO()
        rc = cli.main(["project", "--root", self.root, "--search", "prj",
                       "--build-dir", self.build_root, "--dry-run"], out=buf, environ=env)
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertEqual(snapshot_tree(self.root), before)
        self.assertEqual(os.listdir(self.build_root), [])

        # Real CLI run creates xpr, early.xsa, wrapper and workspace IP products without touching consumer.
        buf = io.StringIO()
        rc = cli.main(["project", "--root", self.root, "--search", "prj",
                       "--build-dir", self.build_root], out=buf, environ=env)
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertEqual(snapshot_tree(self.root), before)
        ws_root = os.path.join(os.path.realpath(self.build_root), "demo")
        xpr_path = os.path.join(ws_root, "project", "demo.xpr")
        xsa_path = os.path.join(ws_root, "xsa", "early.xsa")
        self.assertTrue(os.path.isfile(xpr_path))
        self.assertTrue(os.path.isfile(xsa_path))

        # Edit consumer .xci and re-run CLI project stage; workspace re-imports cleanly.
        with open(xci_src, "w", encoding="utf-8") as f:
            f.write("VLNV=xilinx.com:ip:clk_wiz:6.0\nFREQ=333\n")
        after_edit = snapshot_tree(self.root)
        buf = io.StringIO()
        rc = cli.main(["project", "--root", self.root, "--search", "prj",
                       "--build-dir", self.build_root], out=buf, environ=env)
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertEqual(snapshot_tree(self.root), after_edit)
        ws_xci = os.path.join(ws_root, "project", "demo.srcs", "sources_1", "ip", "clk_wiz_0", "clk_wiz_0.xci")
        with open(ws_xci, encoding="utf-8") as f:
            self.assertIn("FREQ=333", f.read())

        # Failing BD replay returns rc 1 and leaves no stale early.xsa claiming success.
        self.write("prj/demo/bd/system.tcl", textwrap.dedent("""\
            create_bd_design system
            create_bd_cell -type ip -vlnv example.org:user:pulse_counter:9.9 counter_0
        """))
        buf = io.StringIO()
        rc = cli.main(["project", "--root", self.root, "--search", "prj",
                       "--build-dir", self.build_root], out=buf, environ=env)
        self.assertEqual(rc, 1, buf.getvalue())
        self.assertFalse(os.path.exists(xsa_path))

    def test_project_pre_hook_ip_survives_standalone_ip_cleanup_and_import(self):
        self.write("prj/demo/rtl/top.sv", "module top(); endmodule\n")
        self.write("prj/demo/c/a.xdc", "# timing\n")
        self.write("prj/demo/ip/clk_wiz_0.xci", "VLNV=xilinx.com:ip:clk_wiz:6.0\nFREQ=100\n")
        hook_ip = self.write("prj/demo/hook_ip/pre_core.xci",
                             "VLNV=xilinx.com:ip:clk_wiz:6.0\nFROM_HOOK=1\n")
        from dutchman.shared.tcl import quote as tcl_quote
        hook_script = self.write("prj/demo/hooks/pre_ip.tcl", textwrap.dedent(f"""\
            import_ip -srcset sources_1 [list {tcl_quote(hook_ip)}]
        """))
        cfg = self.write("prj/demo/dutchman.toml", self._config(
            ip=("ip/clk_wiz_0.xci",),
            project_pre=("hooks/pre_ip.tcl",),
            top="top",
        ))

        before = snapshot_tree(self.root)
        _, layout, sc, rc, calls = self.run_project(cfg)
        self.assertEqual(rc, 0, calls)
        self.assertEqual(snapshot_tree(self.root), before)

        # Cleanup must precede both the project hook and the declared import.
        cmds = [c for c in calls if c[0] == "CALL"]
        call_dels = [i for i, c in enumerate(cmds) if c[1:3] == ["file", "delete"]]
        call_hook = next(i for i, c in enumerate(cmds) if c[1] == "source" and c[-1] == hook_script)
        call_imports = [i for i, c in enumerate(cmds) if c[1] == "import_ip"]
        self.assertEqual(len(call_dels), 3)
        self.assertEqual(cmds[call_dels[-1]][-1], standalone_ip_staging_dir(layout.project_dir))
        self.assertLess(call_dels[-1], call_hook)
        self.assertEqual(len(call_imports), 2)
        self.assertLess(call_hook, call_imports[0])
        self.assertLess(call_imports[0], call_imports[1])

        # Both the hook-imported IP and the declared standalone IP survive in the workspace.
        ws_hook_ip = os.path.join(layout.project_dir, "demo.srcs", "sources_1", "ip",
                                  "pre_core", "pre_core.xci")
        ws_declared_ip = os.path.join(layout.project_dir, "demo.srcs", "sources_1", "ip",
                                      "clk_wiz_0", "clk_wiz_0.xci")
        ws_declared_netlist = os.path.join(layout.project_dir, "demo.gen", "sources_1", "ip",
                                           "clk_wiz_0", "clk_wiz_0_sim_netlist.v")
        self.assertTrue(os.path.isfile(ws_hook_ip))
        with open(ws_hook_ip, encoding="utf-8") as f:
            self.assertIn("FROM_HOOK=1", f.read())
        self.assertTrue(os.path.isfile(ws_declared_ip))
        self.assertTrue(os.path.isfile(ws_declared_netlist))

        # Rebuilding in the same workspace clears stale copies before the hook and succeeds again.
        _, _, _, rc2, calls2 = self.run_project(cfg)
        self.assertEqual(rc2, 0, calls2)
        self.assertTrue(os.path.isfile(ws_hook_ip))
        self.assertTrue(os.path.isfile(ws_declared_ip))
        self.assertEqual(snapshot_tree(self.root), before)

    def test_removing_all_standalone_ip_still_clears_stale_workspace_ip_dirs(self):
        self.write("prj/demo/rtl/top.sv", "module top(); endmodule\n")
        self.write("prj/demo/c/a.xdc", "# timing\n")
        self.write("prj/demo/ip/clk_wiz_0.xci", "VLNV=xilinx.com:ip:clk_wiz:6.0\nFREQ=100\n")
        cfg_with_ip = self.write("prj/demo/dutchman.toml", self._config(
            ip=("ip/clk_wiz_0.xci",),
            top="top",
        ))
        _, layout, _, rc, calls = self.run_project(cfg_with_ip)
        self.assertEqual(rc, 0, calls)
        stale_dirs = (
            os.path.join(layout.project_dir, "demo.srcs", "sources_1", "ip"),
            os.path.join(layout.project_dir, "demo.gen", "sources_1", "ip"),
            standalone_ip_staging_dir(layout.project_dir),
        )
        for folder in stale_dirs:
            self.assertTrue(os.path.isdir(folder), folder)

        cfg_no_ip = self.write("prj/demo/dutchman.toml", self._config(ip=(), top="top"))
        _, _, _, rc2, calls2 = self.run_project(cfg_no_ip)
        self.assertEqual(rc2, 0, calls2)
        for folder in stale_dirs:
            self.assertFalse(os.path.exists(folder), folder)


class StandaloneIpIsolationTests(TempConsumer):
    folder_name = "space [x] $y"

    def test_workspace_ip_dirs_include_srcs_and_gen(self):
        self.assertEqual(project_ip_dirs("/b/project", "demo"),
                         ("/b/project/demo.srcs/sources_1/ip",
                          "/b/project/demo.gen/sources_1/ip"))

    def test_generated_project_tcl_is_self_contained_and_deterministic(self):
        cfg = self.project(
            config=textwrap.dedent("""\
                name = "demo"
                [tools]
                vivado = "2026.2"
                [device]
                part = "xc7z020clg400-1"
                [sources]
                top = "top"
                rtl = ["rtl/top.v"]
                ip = ["ip/a.xci", "ip/b.xcix"]
            """),
            files=("rtl/top.v", "ip/a.xci", "ip/b.xcix"),
        )
        p = load_project(cfg)
        first = generate(VivadoPaths("/b", p), ("project",)).text
        second = generate(VivadoPaths("/b", p), ("project",)).text
        self.assertEqual(first, second)
        self.assertIn("proc ::dutchman::import_project_ip", first)
        self.assertIn("import_ip -srcset sources_1", first)
        self.assertNotIn("# @CONFIG@", first)

    def test_blinky_reference_project_tcl_unchanged(self):
        p = load_project(os.path.join(EXAMPLES, "blinky", "dutchman.toml"))
        layout = VivadoPaths(os.path.join(EXAMPLES, "build"), p)
        actual = generate(layout, tuple(stages_for(p))).text.replace(REPO, "<repo>")
        ref_path = os.path.join(EXAMPLES, "reference-tcl", "blinky", "build.tcl")
        with open(ref_path, encoding="utf-8") as f:
            expected = f.read()
        self.assertEqual(actual, expected)


if __name__ == "__main__":
    unittest.main()
