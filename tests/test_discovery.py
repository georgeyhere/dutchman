import os
import unittest

from dutchman_core.configuration.discovery import (discover_projects, find_configs,
                                                   load_projects, select, select_manifests,
                                                   validate_selection)
from dutchman_core.errors import DutchmanError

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

    def test_glob_search_path_with_bracketed_consumer_root(self):
        bracketed = os.path.join(self.root, "consumer [x]")
        os.makedirs(bracketed)
        self.project("consumer [x]/prj/a", MINIMAL.replace('"demo"', '"alpha"'))
        self.assertEqual(len(find_configs(bracketed, ["prj/*"])), 1)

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


class ScopedDiscoveryTests(TempConsumer):
    def discover(self):
        build_root = os.path.join(self._tmp, "isolated build")
        discovery = discover_projects(self.root, ["."], exclude=[build_root])
        self.assertFalse(os.path.exists(build_root))
        return discovery

    def test_discovery_reports_parse_schema_and_reserved_name_errors_with_paths(self):
        good = self.project("good")
        unknown = self.project("unknown", MINIMAL.replace('"demo"', '"other"') + "bogus = 1\n")
        bad_toml = self.project("syntax", "name = [", files=())
        reserved = self.project("reserved", 'name = "all"\n', files=())
        encoding = self.project("encoding", files=())
        with open(encoding, "wb") as manifest:
            manifest.write(b"\xff")
        discovery = self.discover()
        errors = {e.source: str(e) for e in discovery.diagnostics}
        self.assertIn("bogus", errors[unknown])
        self.assertIn("invalid TOML", errors[bad_toml])
        self.assertIn("reserved", errors[reserved])
        self.assertIn("UTF-8", errors[encoding])
        chosen = select_manifests(discovery, "demo")
        self.assertEqual(validate_selection(chosen, "hw")[0].config_path, good)
        with self.assertRaisesRegex(DutchmanError, "bogus"):
            validate_selection(select_manifests(discovery, "other"), "hw")
        with self.assertRaisesRegex(DutchmanError, "invalid TOML"):
            select_manifests(discovery, "all")

    def test_duplicate_is_listed_and_cannot_be_selected(self):
        first = self.project("first")
        second = self.project("second")
        discovery = self.discover()
        diagnostic, = discovery.diagnostics
        self.assertIn(first, str(diagnostic))
        self.assertIn(second, str(diagnostic))
        for name in ("demo", "all"):
            with self.subTest(name=name), self.assertRaisesRegex(DutchmanError, "both named"):
                select_manifests(discovery, name)

    def test_explicit_selection_overrides_default_and_bad_defaults_fail(self):
        self.project()
        discovery = self.discover()
        self.assertEqual(select_manifests(discovery, "", None)[0].name, "demo")
        self.assertEqual(select_manifests(discovery, "demo", "missing")[0].name, "demo")
        with self.assertRaisesRegex(DutchmanError, "No project named 'missing'"):
            select_manifests(discovery, "", "missing")
        with self.assertRaisesRegex(DutchmanError, "reserved"):
            select_manifests(discovery, "", "all")

    def test_preflight_collects_selected_input_failures_in_name_order(self):
        self.project("a-zeta", MINIMAL.replace('"demo"', '"zeta"'), files=())
        self.project("z-alpha", MINIMAL.replace('"demo"', '"alpha"'), files=())
        self.project("good", MINIMAL.replace('"demo"', '"good"'))
        discovery = self.discover()
        self.assertEqual(discovery.diagnostics, ())
        self.assertEqual(validate_selection(select_manifests(discovery, "good"), "hw")[0].name,
                         "good")
        selected = select_manifests(discovery, "all")
        self.assertEqual([p.name for p in selected], ["alpha", "good", "zeta"])
        with self.assertRaises(DutchmanError) as exc:
            validate_selection(reversed(selected), "hw")
        message = str(exc.exception)
        self.assertIn("file not found", message)
        self.assertLess(message.index("z-alpha"), message.index("a-zeta"))


if __name__ == "__main__":
    unittest.main()
