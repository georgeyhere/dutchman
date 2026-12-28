"""The project has one atomically updated build state file."""

from pathlib import Path
from unittest.mock import patch

from dutchman.shared.errors import DutchmanError
from dutchman.shared.results import (
    FAILED,
    RUNNING,
    SUCCESS,
    Result,
    load_build_state,
    save_build_state,
)
from helpers import TempConsumer


class BuildStateTests(TempConsumer):
    def test_only_active_results_survive(self):
        self.assertEqual(load_build_state(self.root), {})
        self.assertEqual(list(Path(self.root).iterdir()), [])
        for status in (RUNNING, FAILED, SUCCESS):
            results = {"place": Result(status, status, None, {"checkpoint": 8})}
            save_build_state(self.root, results)
            self.assertEqual(load_build_state(self.root), results)
        self.assertEqual(list(Path(self.root).iterdir()), [Path(self.root, "build.json")])
        self.assertNotIn(FAILED, Path(self.root, "build.json").read_text())

    def test_interrupted_update_preserves_previous_file(self):
        state = {"route": Result(RUNNING, "new", {"place": "previous"})}
        save_build_state(self.root, state)
        with patch("dutchman.shared.files.os.replace", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                save_build_state(self.root, {})
        self.assertEqual(load_build_state(self.root), state)
        self.assertEqual(list(Path(self.root).iterdir()), [Path(self.root, "build.json")])

    def test_invalid_state_is_refused(self):
        for text in (
            "[]",
            "{}",
            '{"schema":1,"stages":{"project":{}}}',
            '{"schema":1,"stages":[]}',
        ):
            Path(self.root, "build.json").write_text(text)
            with self.assertRaisesRegex(DutchmanError, "Invalid build state"):
                load_build_state(self.root)
