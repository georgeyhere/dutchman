"""The one-line consumer bootstrap and dutchman.mk's path resolution and argv.

dutchman.mk finds its own folder and the consumer root in MAKEFILE_LIST,
whose entries are joined by spaces and may contain spaces. These tests drive
real GNU Make from consumer paths with spaces, repeated spaces and
apostrophes, through make -C, absolute and relative make -f, a Makefile with
another name, further includes and a parent Makefile, and compare the exact
dutchman.py argv. The documented bootstrap, the shipped example and the
Sphinx snippets must stay in step, and the earlier multi-line idioms must
still give the same argv.

The argv tests record argv with a stub that runs no Python. The request
tests at the end rerun the Make-level DCP, build-folder, ATTEMPT, preview and
stale-PWD suites from test_requests under a path with apostrophes.
"""

import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest

import test_requests
from dutchman.vivado.stages import DCP_STAGES
from helpers import REPO
from test_consumer_commands import BOOTSTRAP

BOOTSTRAP_LINE = BOOTSTRAP + "dutchman/dutchman.mk"

# Records argv, one tab-separated line per call, and runs nothing.
STUB = """\
#!/bin/sh
{ printf 'argv'; for a in "$@"; do printf '\\t%s' "$a"; done; printf '\\n'; } >> "$ARGV_LOG"
"""

SETTINGS = """\
DUTCHMAN_PROJECTS := prj/* other
DUTCHMAN_DEFAULT_PROJECT := alpha
"""

# The idioms documented before the one-line bootstrap. Existing consumers
# keep them, so they must keep giving the same argv.
LEGACY_README = """\
dutchman_sp := $(subst ,, )
dutchman_mf := $(patsubst |%,%,$(subst $(dutchman_sp),|,$(MAKEFILE_LIST)))
DUTCHMAN_ROOT := $(subst |,$(dutchman_sp),$(patsubst %/,%,$(dir $(abspath \\
    $(if $(filter /%,$(dutchman_mf)),,$(subst $(dutchman_sp),|,$(CURDIR))/)$(dutchman_mf)))))
include $(subst $(dutchman_sp),\\ ,$(DUTCHMAN_ROOT))/dutchman/dutchman.mk
"""
LEGACY_HERE = """\
dutchman_sp := $(subst ,, )
dutchman_mf := $(patsubst |%,%,$(subst $(dutchman_sp),|,$(MAKEFILE_LIST)))
HERE := $(subst |,$(dutchman_sp),$(dir $(abspath \\
    $(if $(filter /%,$(dutchman_mf)),,$(subst $(dutchman_sp),|,$(CURDIR))/)$(dutchman_mf))))
include $(subst $(dutchman_sp),\\ ,$(HERE)dutchman/dutchman.mk)
"""

FOLDERS = ("plain", "with spaces", "two  spaces", "it's here", "it's a  dir")


def read(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as f:
        return f.read()


class ArgvCase(unittest.TestCase):
    """Consumers under a temporary folder whose dutchman/ links to this repo."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="dutchman bootstrap ")
        self.addCleanup(shutil.rmtree, self._tmp, ignore_errors=True)
        self.log = os.path.join(self._tmp, "argv.log")
        self.stub = os.path.join(self._tmp, "stub")
        with open(self.stub, "w", encoding="utf-8") as f:
            f.write(STUB)
        os.chmod(self.stub, 0o755)
        self.caller = self.folder("caller's  folder")

    def folder(self, rel):
        path = os.path.join(self._tmp, rel)
        os.makedirs(path, exist_ok=True)
        return path

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def consumer(self, name, makefile=None, filename="Makefile"):
        root = self.folder(name)
        os.symlink(REPO, os.path.join(root, "dutchman"))
        text = makefile if makefile is not None else BOOTSTRAP_LINE + "\n" + SETTINGS
        self.write(os.path.join(root, filename), text)
        return root

    def run_make(self, *args, cwd=None, env=None):
        """Run make with the recording stub; return the process."""
        environ = {
            k: v
            for k, v in os.environ.items()
            if k not in ("MAKEFLAGS", "MFLAGS", "MAKEFILES", "ATTEMPT", "DUTCHMAN_ROOT")
        }
        environ.update({"DUTCHMAN_PYTHON": self.stub, "ARGV_LOG": self.log, "PWD": "/stale"})
        environ.update(env or {})
        if os.path.exists(self.log):
            os.remove(self.log)
        return subprocess.run(
            ["make", "--no-print-directory", *args],
            cwd=cwd or self.caller,
            capture_output=True,
            text=True,
            env=environ,
            timeout=60,
        )

    def make(self, *args, cwd=None, env=None):
        """Run make and return the one recorded argv."""
        proc = self.run_make(*args, cwd=cwd, env=env)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        with open(self.log, encoding="utf-8") as f:
            lines = [line.rstrip("\n").split("\t")[1:] for line in f]
        self.assertEqual(len(lines), 1, lines)
        return lines[0]

    def refused(self, *args, needle, cwd=None):
        """make stops at parse time with needle in its error and runs nothing."""
        proc = self.run_make(*args, cwd=cwd)
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn(needle, proc.stderr)
        self.assertFalse(os.path.exists(self.log), proc.stderr)
        return proc

    def expected(self, target, root, caller, *extra, dutchman_dir=None):
        return [
            os.path.join(dutchman_dir or os.path.join(root, "dutchman"), "dutchman.py"),
            target,
            "--root",
            root,
            "--caller-dir",
            caller,
            "--search",
            "prj/*",
            "--search",
            "other",
            "--project",
            "",
            "--default-project",
            "alpha",
            *extra,
        ]


class HelpTests(ArgvCase):
    def test_help_lists_every_target_with_the_flags_it_accepts(self):
        proc = self.run_make("help", cwd=self.consumer("plain"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(os.path.exists(self.log), "help must not call Python")
        # One section per target: its name, a description, then its flags.
        sections = re.findall(r"^(\w+)\n  .*\n  Flags: +(.*)$", proc.stdout, re.M)
        listed = {target: flags.split() for target, flags in sections}
        targets = re.search(r"^DUTCHMAN_TARGETS := (.*)$", read("dutchman.mk"), re.M)[1].split()
        self.assertEqual(sorted(listed), sorted([*targets, "help"]))
        self.assertEqual({t for t, flags in listed.items() if "DCP" in flags}, set(DCP_STAGES))

    def test_help_is_not_the_default_target(self):
        self.assertEqual(self.make(cwd=self.consumer("plain"))[1], "list")


class BootstrapPathTests(ArgvCase):
    """The bootstrap from every folder name, through every way of calling make."""

    def test_short_include_from_consumer_root_and_make_C(self):
        for name in FOLDERS:
            with self.subTest(folder=name):
                root = self.consumer(name, makefile="include dutchman/dutchman.mk\n" + SETTINGS)
                expected = self.expected("list", root, root)
                self.assertEqual(self.make("list", cwd=root), expected)
                self.assertEqual(self.make("-C", root, "list"), expected)

    def test_C_f_relative_f_and_plain_make_give_the_same_root(self):
        for name in FOLDERS:
            root = self.consumer(name)
            makefile = os.path.join(root, "Makefile")
            forms = {
                "-C": (["-C", root], self.caller, root),
                "-C relative": (["-C", os.path.relpath(root, self.caller)], self.caller, root),
                "-f": (["-f", makefile], self.caller, self.caller),
                "-f relative": (
                    ["-f", os.path.relpath(makefile, self.caller)],
                    self.caller,
                    self.caller,
                ),
                "plain": ([], root, root),
            }
            for form, (pre, cwd, caller) in forms.items():
                with self.subTest(folder=name, form=form):
                    argv = self.make(*pre, "list", cwd=cwd)
                    self.assertEqual(argv, self.expected("list", root, caller))

    def test_makefile_with_another_name(self):
        root = self.consumer("it's  odd", filename="build rules.mk")
        rel = os.path.relpath(os.path.join(root, "build rules.mk"), self.caller)
        argv = self.make("-f", rel, "generate", "DRYRUN=1")
        self.assertEqual(argv, self.expected("generate", root, self.caller, "--dry-run"))

    def test_settings_may_sit_above_the_include(self):
        root = self.consumer("above it's", makefile=SETTINGS + BOOTSTRAP_LINE + "\n")
        argv = self.make("-C", root, "list")
        self.assertEqual(argv, self.expected("list", root, root))

    def test_legacy_idioms_give_the_same_argv(self):
        cases = []
        for idiom, text in (
            ("bootstrap", BOOTSTRAP_LINE + "\n"),
            ("readme", LEGACY_README),
            ("here", LEGACY_HERE),
        ):
            root = self.consumer(f"it's {idiom}  dir", makefile=SETTINGS + text)
            cases.append((idiom, root))
        for idiom, root in cases:
            for pre in (["-C", root], ["-f", os.path.join(root, "Makefile")]):
                with self.subTest(idiom=idiom, form=pre[0]):
                    caller = root if pre[0] == "-C" else self.caller
                    argv = self.make(*pre, "synth", "DCP=in it's.dcp")
                    self.assertEqual(
                        argv,
                        self.expected("synth", root, caller, "--selector", "DCP=in it's.dcp"),
                    )


class NestedIncludeTests(ArgvCase):
    def test_includes_after_the_bootstrap_do_not_move_root_or_dutchman(self):
        root = self.consumer("it's nested")
        extra = self.write(os.path.join(root, "mk dir", "extra.mk"), "include mk\\ dir/more.mk\n")
        self.write(os.path.join(root, "mk dir", "more.mk"), "MORE := 1\n")
        with open(os.path.join(root, "Makefile"), "a", encoding="utf-8") as f:
            f.write("include mk\\ dir/extra.mk\n")
        self.assertTrue(os.path.isfile(extra))
        argv = self.make("-C", root, "list")
        self.assertEqual(argv, self.expected("list", root, root))

    def test_parent_makefile_sets_root_and_includes_by_relative_spaced_path(self):
        outer = self.folder("outer's  dir")
        inner = self.consumer(os.path.join("outer's  dir", "inner dir"), makefile="")
        self.write(
            os.path.join(inner, "fpga.mk"),
            SETTINGS + "include $(subst $() ,\\ ,$(DUTCHMAN_ROOT))/dutchman/dutchman.mk\n",
        )
        self.write(
            os.path.join(outer, "Makefile"),
            "DUTCHMAN_ROOT := inner dir\ninclude inner\\ dir/fpga.mk\n",
        )
        argv = self.make("-C", outer, "list")
        # dutchman.mk resolves its own folder from the relative, spaced entry;
        # the root is the consumer's value, passed through for Python.
        self.assertEqual(
            argv,
            self.expected("list", "inner dir", outer, dutchman_dir=os.path.join(inner, "dutchman")),
        )

    def test_dutchman_included_directly_by_absolute_path(self):
        root = self.folder("direct it's")
        mk = os.path.join(REPO, "dutchman.mk").replace(" ", "\\ ")
        self.write(os.path.join(root, "Makefile"), SETTINGS + f"include {mk}\n")
        argv = self.make("-C", root, "list")
        self.assertEqual(argv, self.expected("list", root, root, dutchman_dir=REPO))

    def test_parent_includes_dutchman_by_relative_spaced_path(self):
        outer = self.folder("outer's  direct")
        inner = self.consumer(os.path.join("outer's  direct", "inner dir"), makefile="")
        self.write(
            os.path.join(outer, "Makefile"),
            SETTINGS + "DUTCHMAN_ROOT := inner dir\ninclude inner\\ dir/dutchman/dutchman.mk\n",
        )
        argv = self.make("-C", outer, "list")
        self.assertEqual(
            argv,
            self.expected("list", "inner dir", outer, dutchman_dir=os.path.join(inner, "dutchman")),
        )


class AmbiguousLayoutTests(ArgvCase):
    """A file whose name spans entries, or a decoy tail, is diagnosed, never chosen."""

    def test_file_spanning_two_entries_stops_with_root_remedy(self):
        root = self.folder("cross it's")
        os.symlink(REPO, os.path.join(root, "vendor"))
        makefile = SETTINGS + "include vendor/dutchman.mk\n"
        self.write(os.path.join(root, "Makefile"), makefile)
        # Without the decoy the ordinary layout resolves as before.
        expected = self.expected("list", root, root, dutchman_dir=os.path.join(root, "vendor"))
        self.assertEqual(self.make("-C", root, "list"), expected)
        # An unrelated file literally named "Makefile vendor/dutchman.mk".
        self.write(os.path.join(root, "Makefile vendor", "dutchman.mk"), "# unrelated\n")
        proc = self.refused("-C", root, "list", needle="is the top-level Makefile")
        self.assertIn("Set DUTCHMAN_ROOT", proc.stderr)
        self.assertIn("'Makefile vendor/dutchman.mk'", proc.stderr)
        # The documented remedy: an explicit root, on the command line or in the Makefile.
        self.assertEqual(self.make("-C", root, "list", f"DUTCHMAN_ROOT={root}"), expected)
        self.write(os.path.join(root, "Makefile"), makefile + "DUTCHMAN_ROOT := $(CURDIR)\n")
        self.assertEqual(self.make("-C", root, "list"), expected)
        # With dutchman.py beside the decoy too, dutchman.mk's own entry is ambiguous.
        self.write(os.path.join(root, "Makefile vendor", "dutchman.py"), "# decoy\n")
        proc = self.refused("-C", root, "list", needle="is this file")
        self.assertIn("'vendor/dutchman.mk'", proc.stderr)

    def test_decoy_tail_of_a_spaced_include_is_not_chosen(self):
        root = self.folder("decoy it's")
        os.symlink(REPO, os.path.join(root, "vendor dir"))
        self.write(os.path.join(root, "Makefile"), SETTINGS + "include vendor\\ dir/dutchman.mk\n")
        self.write(os.path.join(root, "dir", "dutchman.mk"), "# unrelated\n")
        expected = self.expected("list", root, root, dutchman_dir=os.path.join(root, "vendor dir"))
        self.assertEqual(self.make("-C", root, "list"), expected)
        # A decoy that also has dutchman.py beside it cannot be told apart.
        self.write(os.path.join(root, "dir", "dutchman.py"), "# decoy\n")
        proc = self.refused("-C", root, "list", needle="is this file")
        self.assertIn("'dir/dutchman.mk'", proc.stderr)
        self.assertIn("'vendor dir/dutchman.mk'", proc.stderr)
        # Remedy: include by a path that names only one of them.
        os.symlink(REPO, os.path.join(root, "vendor"))
        self.write(os.path.join(root, "Makefile"), SETTINGS + "include vendor/dutchman.mk\n")
        self.assertEqual(
            self.make("-C", root, "list"),
            self.expected("list", root, root, dutchman_dir=os.path.join(root, "vendor")),
        )

    def test_unfound_top_makefile_stops_unless_root_is_set(self):
        # The top-level Makefile's name carries a |, which reads back as a space.
        root = self.folder("unfound")
        mk = os.path.join(REPO, "dutchman.mk").replace(" ", "\\ ")
        self.write(os.path.join(root, "a|b.mk"), SETTINGS + f"include {mk}\n")
        self.refused(
            "-C", root, "-f", "a|b.mk", "list", needle="cannot find the top-level Makefile"
        )
        argv = self.make("-C", root, "-f", "a|b.mk", "list", f"DUTCHMAN_ROOT={root}")
        self.assertEqual(argv, self.expected("list", root, root, dutchman_dir=REPO))


class LiteralNameTests(ArgvCase):
    """Glob characters in folder names are taken literally by the resolver."""

    def test_bracketed_folder_through_absolute_and_relative_f(self):
        root = self.consumer("set[ab]name it's")
        makefile = os.path.join(root, "Makefile")
        for pre in (["-f", makefile], ["-f", os.path.relpath(makefile, self.caller)]):
            with self.subTest(form=pre[1]):
                self.assertEqual(self.make(*pre, "list"), self.expected("list", root, self.caller))
        # make -C takes the folder as written when no sibling matches the glob.
        self.assertEqual(self.make("-C", root, "list"), self.expected("list", root, root))

    def test_matching_sibling_does_not_move_the_root(self):
        # GNU Make's include expands the glob to the sibling, in every version;
        # the root must still be the literal folder, not a derived guess.
        root = self.consumer("set[ab]name")
        sibling = self.consumer("setaname")
        argv = self.make("-f", os.path.join(root, "Makefile"), "list")
        self.assertEqual(
            argv,
            self.expected(
                "list", root, self.caller, dutchman_dir=os.path.join(sibling, "dutchman")
            ),
        )


class SelectorArgvTests(ArgvCase):
    """Selectors reach Python only from the command line or a Makefile."""

    def setUp(self):
        super().setUp()
        self.root = self.consumer("it's a  consumer")
        self.mf = os.path.join(self.root, "Makefile")

    def argv(self, *args, env=None):
        return self.make("-f", self.mf, *args, env=env)

    def test_environment_selectors_are_ignored(self):
        env = {
            name: "env"
            for name in (
                "DCP",
                "XSA",
                "SIM",
                "TEST",
                "REGRESSION",
                "SEED",
                "SIMULATOR",
                "WAVES",
            )
        }
        self.assertEqual(self.argv("generate", env=env), self.expected("generate", self.root, self.caller))
        # make -e lets the environment override the Makefile; still ignored.
        self.assertEqual(
            self.argv("-e", "generate", env=env), self.expected("generate", self.root, self.caller)
        )

    def test_command_line_selectors_in_fixed_order_and_override_environment(self):
        argv = self.argv(
            "generate",
            "WAVES=1",
            "SEED=3",
            "TEST=it's",
            "DCP=a b.dcp",
            env={"TEST": "env", "XSA": "env"},
        )
        self.assertEqual(
            argv,
            self.expected(
                "generate",
                self.root,
                self.caller,
                "--selector",
                "DCP=a b.dcp",
                "--selector",
                "TEST=it's",
                "--selector",
                "SEED=3",
                "--selector",
                "WAVES=1",
            ),
        )

    def test_command_line_dcp_wins_over_inherited_dcp(self):
        env = {"DCP": "inherited.dcp"}
        expected = self.expected("place", self.root, self.caller, "--selector", "DCP=cli it's.dcp")
        for pre in ((), ("-e",)):
            with self.subTest(flags=pre):
                self.assertEqual(self.argv(*pre, "place", "DCP=cli it's.dcp", env=env), expected)

    def test_makefile_selector_counts(self):
        with open(self.mf, "a", encoding="utf-8") as f:
            f.write("DCP := saved.dcp\n")
        self.assertEqual(
            self.argv("place"),
            self.expected("place", self.root, self.caller, "--selector", "DCP=saved.dcp"),
        )

    def test_attempt_is_passed_whenever_set(self):
        for args, env in (
            (("ATTEMPT=",), None),
            (("ATTEMPT=old",), None),
            ((), {"ATTEMPT": ""}),
            ((), {"ATTEMPT": "it's"}),
        ):
            with self.subTest(args=args, env=env):
                value = args[0].split("=", 1)[1] if args else env["ATTEMPT"]
                self.assertEqual(
                    self.argv("clean", *args, env=env),
                    self.expected("clean", self.root, self.caller, "--attempt", value),
                )

    def test_paths_and_preview_flags(self):
        argv = self.argv(
            "route",
            "DUTCHMAN_BUILD_DIR=out it's",
            "PROJECT=it's",
            "DUTCHMAN_DEFAULT_PROJECT=beta",
            "DRYRUN=yes",
        )
        expected = self.expected(
            "route", self.root, self.caller, "--build-dir", "out it's", "--dry-run"
        )
        expected[expected.index("--project") + 1] = "it's"
        expected[expected.index("--default-project") + 1] = "beta"
        self.assertEqual(argv, expected)
        for value in ("", "0"):
            with self.subTest(DRYRUN=value):
                self.assertNotIn("--dry-run", self.argv("generate", f"DRYRUN={value}"))
        argv = self.argv("generate", "DUTCHMAN_CALLER_DIR=/some where")
        self.assertEqual(argv[argv.index("--caller-dir") + 1], "/some where")

    def test_every_target_dispatches_once(self):
        for target in (
            "list",
            "generate",
            "project",
            "hw",
            "synth",
            "opt",
            "place",
            "phys_opt",
            "route",
            "bit",
            "clean",
        ):
            with self.subTest(target=target):
                self.assertEqual(self.argv(target)[1], target)


class SnippetSyncTests(unittest.TestCase):
    """The bootstrap is written once and copied verbatim everywhere it is shown."""

    def blocks(self, rel, fence="```make"):
        """Every fenced block of the file as a list of lines."""
        return [b.splitlines() for b in re.findall(fence + r"\n(.*?)```", read(rel), re.S)]

    def assert_one_site(self, rel, site):
        """BOOTSTRAP appears once in rel, on its own line, inside exactly site."""
        text = read(rel)
        self.assertEqual(text.count(BOOTSTRAP), 1, rel)
        lines = text.splitlines()
        i = next(n for n, line in enumerate(lines) if BOOTSTRAP in line)
        self.assertEqual(lines[i : i + len(site)], site, rel)

    def test_header_shows_the_bootstrap_line(self):
        self.assert_one_site(
            "dutchman.mk",
            [
                "#   " + BOOTSTRAP_LINE,
                "#   DUTCHMAN_PROJECTS := prj/*          # where to look for dutchman.toml"
                " (default: .)",
            ],
        )

    def test_docs_blocks_are_exactly_the_bootstrap(self):
        site = {
            "docs/getting-started.md": [BOOTSTRAP_LINE, "DUTCHMAN_PROJECTS := prj/*"],
            "docs/usage-model.md": [
                "# Consumer Makefile",
                BOOTSTRAP_LINE,
                "DUTCHMAN_PROJECTS := prj/*",
                "DUTCHMAN_DEFAULT_PROJECT := controller",
            ],
        }
        for rel, block in site.items():
            with self.subTest(file=rel):
                self.assertIn(block, self.blocks(rel))
                self.assert_one_site(rel, [line for line in block if not line.startswith("#")])

    def test_minimal_readme_shows_no_bootstrap(self):
        self.assertNotIn(BOOTSTRAP, read("README.md"))

    def test_no_doc_shows_a_retired_idiom(self):
        retired = ("dutchman_mf", "HERE :=", "include $(HERE)")
        for rel in (
            "README.md",
            "docs/getting-started.md",
            "docs/usage-model.md",
            "docs/example.md",
            "examples/zybo_demo/Makefile",
        ):
            for text in retired:
                with self.subTest(file=rel, text=text):
                    self.assertNotIn(text, read(rel))

    def test_example_makefile_matches_its_docs_snippet(self):
        lines = [
            line
            for line in read("examples/zybo_demo/Makefile").splitlines()
            if line and not line.startswith("#")
        ]
        self.assertEqual(lines[0], BOOTSTRAP + "../../dutchman.mk")
        snippet = re.search(
            r"## The Makefile\n\n```make\n(.*?)```", read("docs/example.md"), re.S
        ).group(1)
        self.assertEqual(snippet.splitlines(), lines)
        # The only code copy of the line in example.md is that block.
        self.assertEqual(read("docs/example.md").count(BOOTSTRAP), 1)
        self.assertEqual(read("examples/zybo_demo/Makefile").count(BOOTSTRAP), 1)


def _apostrophe_case(base):
    """A test_requests suite rerun under consumer and caller paths with apostrophes."""

    class Case(base):
        folder_name = "it's a  consumer"

        def setUp(self):
            super().setUp()
            os.rmdir(self.caller)
            self.caller = os.path.join(self._tmp, "caller's  dir")
            os.makedirs(self.caller)

    Case.__name__ = Case.__qualname__ = "Apostrophe" + base.__name__
    return Case


ApostropheExplicitInputTests = _apostrophe_case(test_requests.ExplicitInputTests)


class ApostropheBuildRootTests(_apostrophe_case(test_requests.BuildRootTests)):
    def test_repair_command_names_project_and_build_root(self):
        proc = self.make("place", "DUTCHMAN_BUILD_DIR=out")
        self.assertNotEqual(proc.returncode, 0)
        root = os.path.join(self.caller, "out")
        # The repair command quotes the apostrophe for the shell.
        quoted = shlex.quote(f"DUTCHMAN_BUILD_DIR={root}")
        self.assertIn(f"make opt PROJECT=alpha {quoted}", proc.stderr)
        self.assertFalse(os.path.exists(root))


ApostropheDryRunTests = _apostrophe_case(test_requests.DryRunTests)
ApostropheAttemptFormTests = _apostrophe_case(test_requests.AttemptFormTests)
ApostropheStalePwdTests = _apostrophe_case(test_requests.StalePwdTests)


if __name__ == "__main__":
    unittest.main()
