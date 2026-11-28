import os
import unittest

from dutchman.discovery import find_configs, load_projects, select
from dutchman.errors import DutchmanError

from helpers import MINIMAL, TempConsumer


class DiscoveryTests(TempConsumer):
    def two_projects(self):
        self.project("prj/a", MINIMAL.replace('"demo"', '"alpha"'))
        self.project("prj/nested/b", MINIMAL.replace('"demo"', '"beta"'))

    def test_finds_nested_projects_sorted_by_name(self):
        self.two_projects()
        names = [p.name for p in load_projects(self.root, ["."])]
        self.assertEqual(names, ["alpha", "beta"])

    def test_glob_search_path(self):
        self.two_projects()
        self.assertEqual(len(find_configs(self.root, ["prj/*"])), 2)

    def test_skips_build_hidden_and_excluded_folders(self):
        self.two_projects()
        self.project("build/x", MINIMAL.replace('"demo"', '"inbuild"'))
        self.project(".cache/x", MINIMAL.replace('"demo"', '"hidden"'))
        self.project("dutchman/examples/x", MINIMAL.replace('"demo"', '"vendored"'))
        names = [p.name for p in load_projects(self.root, ["."],
                                               exclude=[os.path.join(self.root, "dutchman")])]
        self.assertEqual(names, ["alpha", "beta"])

    def test_missing_search_path(self):
        with self.assertRaises(DutchmanError):
            find_configs(self.root, ["nope"])

    def test_duplicate_names(self):
        self.project("prj/a")
        self.project("prj/b")
        with self.assertRaises(DutchmanError) as cm:
            load_projects(self.root, ["."])
        self.assertIn("Two projects are both named 'demo'", str(cm.exception))

    def test_config_errors_from_several_projects_reported_together(self):
        self.project("prj/a", MINIMAL.replace('"demo"', '"alpha"') + "bogus = 1\n")
        self.project("prj/b", MINIMAL.replace('"demo"', '"beta"') + "other = 1\n")
        with self.assertRaises(DutchmanError) as cm:
            load_projects(self.root, ["."])
        self.assertIn("bogus", str(cm.exception))
        self.assertIn("other", str(cm.exception))


class SelectTests(TempConsumer):
    def setUp(self):
        super().setUp()
        self.project("prj/a", MINIMAL.replace('"demo"', '"alpha"'))
        self.project("prj/b", MINIMAL.replace('"demo"', '"beta"'))
        self.projects = load_projects(self.root, ["."])

    def names(self, *args):
        return [p.name for p in select(self.projects, *args)]

    def test_named(self):
        self.assertEqual(self.names("beta"), ["beta"])

    def test_all(self):
        self.assertEqual(self.names("all"), ["alpha", "beta"])

    def test_default(self):
        self.assertEqual(self.names("", "beta"), ["beta"])

    def test_several_without_choice_lists_projects(self):
        with self.assertRaises(DutchmanError) as cm:
            select(self.projects, "")
        self.assertIn("alpha", str(cm.exception))
        self.assertIn("PROJECT=<name>", str(cm.exception))

    def test_unknown(self):
        with self.assertRaises(DutchmanError) as cm:
            select(self.projects, "gamma")
        self.assertIn("No project named 'gamma'", str(cm.exception))

    def test_single_project_needs_no_name(self):
        self.assertEqual([p.name for p in select(self.projects[:1], "")], ["alpha"])


if __name__ == "__main__":
    unittest.main()
