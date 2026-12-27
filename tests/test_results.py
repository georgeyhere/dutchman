import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from dutchman_core.artifacts.checkpoint import Provenance, check_input
from dutchman_core.errors import DutchmanError
from dutchman_core.artifacts.results import FAILED, RUNNING, SCHEMA, SUCCESS, ResultStore


class ResultStoreTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "build with spaces"
        self.store = ResultStore(self.root, "controller", "route", "hardware")
        self.output = self.root / "controller" / "route" / "route.dcp"

    def start(self, *, provenance=None, upstream_run_ids=None):
        if upstream_run_ids is None:
            upstream_run_ids = {} if provenance else {"place": "b" * 32}
        return self.store.start(effective_inputs={"strategy": "default"},
                                producer={"tool": "vivado", "version": "2026.2"},
                                upstream_run_ids=upstream_run_ids,
                                git={"commit": "a" * 40, "dirty": True},
                                provenance=provenance)

    def finish(self, run, state=SUCCESS, payload=b"first checkpoint"):
        self.output.parent.mkdir(parents=True, exist_ok=True)
        self.output.write_bytes(payload)
        log = run.directory / "run.log"
        log.write_text(state, encoding="utf-8")
        report = run.directory / "timing.rpt"
        report.write_text("WNS -0.327 ns", encoding="utf-8")
        outputs = {"checkpoint": {"path": str(self.output),
                                  "sha256": hashlib.sha256(payload).hexdigest(),
                                  "size": len(payload)}}
        self.store.finish(run, state=state, outputs=outputs, metrics={"wns": -0.327},
                          evidence_paths={"log": log, "timing": report})

    def test_record_fixture_and_canonical_key(self):
        self.root.mkdir()
        alias = self.root.with_name("alias")
        alias.symlink_to(self.root, target_is_directory=True)
        self.store = ResultStore(alias, "controller", "route", "hardware")
        checkpoint = str(self.root.parent / "remote" / "design" / "place" / "place.dcp")
        provenance = Provenance("external", checkpoint, checkpoint, "f" * 64, 24,
                                candidate_origin="dutchman",
                                candidate_build_root=str(self.root.parent / "remote"),
                                candidate_project="design", candidate_stage="place",
                                candidate_status="unverified")
        run = self.start(provenance=provenance)
        self.finish(run)
        doc = json.loads(self.store.path.read_text())
        self.assertEqual(doc["schema"], SCHEMA)
        self.assertEqual(doc["key"], {"build_root": str(self.root), "project": "controller",
                                      "stage": "route", "result": "hardware"})
        self.assertEqual(doc["records"], [{
            "run_id": run.run_id, "state": SUCCESS, "effective_inputs": {"strategy": "default"},
            "producer": {"tool": "vivado", "version": "2026.2"},
            "upstream_run_ids": {},
            "git": {"commit": "a" * 40, "dirty": True},
            "outputs": {"checkpoint": {"path": str(self.output), "size": 16,
                                       "sha256": hashlib.sha256(b"first checkpoint").hexdigest()}},
            "metrics": {"wns": -0.327},
            "evidence_paths": {"log": str(run.directory / "run.log"),
                               "timing": str(run.directory / "timing.rpt")},
            "checkpoint_input": provenance.record(),
        }])
        canonical = ResultStore(self.root, "controller", "route", "hardware")
        self.assertEqual(canonical.read().candidate, doc["records"][0])

    def test_missing_and_key_isolation(self):
        self.assertEqual(self.store.read().status, "missing")
        self.assertFalse(self.root.exists())
        self.finish(self.start())
        for key in ((self.root / "other", "controller", "route", "hardware"),
                    (self.root, "other", "route", "hardware"),
                    (self.root, "controller", "other", "hardware"),
                    (self.root, "controller", "route", "other")):
            with self.subTest(key=key):
                history = ResultStore(*key).read()
                self.assertEqual(history.status, "missing")
                self.assertIsNone(history.candidate)
                self.assertIsNone(history.last_success)

    def test_preflight_rejection_preserves_success(self):
        self.finish(self.start())
        before = self.store.path.read_bytes()
        history = self.store.read()

        # Exercise the read-only checkpoint preflight before the executor's
        # would-be start call, without needing adapter or Vivado metadata.
        project = SimpleNamespace(name="controller")
        with self.assertRaisesRegex(DutchmanError, "not a regular file"):
            checkpoint = check_input(self.root / "missing.dcp", project, self.root,
                                     "route", adapter=None)
            self.start(provenance=checkpoint.provenance)

        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertEqual(self.store.read(), history)
        self.assertIsNotNone(history.candidate)
        self.assertEqual(self.output.read_bytes(), b"first checkpoint")

    def test_start_precedes_replacement_and_failed_rerun_preserves_history(self):
        first = self.start()
        self.finish(first)
        success = self.store.read().candidate
        second = self.start()
        during = self.store.read()
        self.assertEqual(during.latest["run_id"], second.run_id)
        self.assertEqual(during.latest["state"], RUNNING)
        self.assertEqual(during.last_success, success)
        self.assertIsNone(during.candidate)
        self.assertEqual(self.output.read_bytes(), b"first checkpoint")

        self.finish(second, FAILED, b"partial checkpoint")
        after = self.store.read()
        self.assertEqual(after.latest["state"], FAILED)
        self.assertEqual(after.last_success, success)
        self.assertIsNone(after.candidate)
        for run, state in ((first, SUCCESS), (second, FAILED)):
            self.assertEqual((run.directory / "run.log").read_text(), state)
            self.assertEqual((run.directory / "timing.rpt").read_text(), "WNS -0.327 ns")
        self.assertEqual(list(self.root.rglob("*.dcp")), [self.output])
        self.assertEqual(self.output.read_bytes(), b"partial checkpoint")

    def test_completion_is_atomic_and_interruption_keeps_published_start(self):
        first = self.start()
        self.finish(first)
        second = self.start()
        before = self.store.path.read_bytes()
        replacement = os.replace

        def interrupt(source, destination):
            self.assertEqual(destination, self.store.path)
            self.assertEqual(Path(source).parent, destination.parent)
            self.assertEqual(self.store.path.read_bytes(), before)
            self.assertEqual(json.loads(Path(source).read_text())["records"][-1]["state"],
                             SUCCESS)
            # Leave a temp file like a process killed before rename would.
            destination.with_name(".records-abandoned").write_bytes(Path(source).read_bytes())
            raise OSError("interrupted before rename")

        with patch("dutchman_core.artifacts.results.os.replace", side_effect=interrupt):
            with self.assertRaisesRegex(OSError, "interrupted"):
                self.finish(second)
        interrupted = self.store.read()
        self.assertEqual(interrupted.latest["state"], RUNNING)
        self.assertEqual(interrupted.last_success["run_id"], first.run_id)
        self.assertIsNone(interrupted.candidate)
        third = self.start()
        self.assertEqual(self.store.read().records[-2]["state"], FAILED)
        with self.assertRaisesRegex(DutchmanError, "not the active run"):
            self.store.finish(second, state=SUCCESS, outputs={}, metrics={}, evidence_paths={})

        def publish(source, destination):
            self.assertIsNone(self.store.read().candidate)
            replacement(source, destination)
            self.assertEqual(self.store.read().candidate["run_id"], third.run_id)

        with patch("dutchman_core.artifacts.results.os.replace", side_effect=publish):
            self.finish(third)

    def test_failed_start_publication_leaves_previous_success(self):
        self.finish(self.start())
        success = self.store.read().candidate
        with patch("dutchman_core.artifacts.results.os.replace",
                   side_effect=OSError("write failed")):
            with self.assertRaisesRegex(OSError, "write failed"):
                self.start()
        self.assertEqual(self.store.read().candidate, success)

    def test_invalid_documents_fail_closed(self):
        self.finish(self.start())
        before = self.store.path.read_text()
        doc = json.loads(before)
        bad_record = dict(doc["records"][0], outputs={"checkpoint": {}})
        cases = [
            ("truncated", "{", "corrupt"),
            ("wrong key", json.dumps(dict(doc, key={})), "corrupt"),
            ("bad outputs", json.dumps(dict(doc, records=[bad_record])), "corrupt"),
            ("unknown schema", json.dumps(dict(doc, schema=SCHEMA + 1)), "unknown_schema"),
        ]
        for label, content, status in cases:
            with self.subTest(label=label):
                self.store.path.write_text(content)
                history = self.store.read()
                self.assertEqual(history.status, status)
                self.assertIsNone(history.candidate)
                self.assertIsNone(history.last_success)
                with self.assertRaisesRegex(DutchmanError, f"{status}.*fresh build root"):
                    self.start()
                self.assertEqual(self.store.path.read_text(), content)

    def assert_corrupt_checkpoint_record(self, document):
        content = json.dumps(document)
        self.store.path.write_text(content)
        before = set(self.store.path.parent.iterdir())
        history = self.store.read()
        self.assertEqual(history.status, "corrupt")
        self.assertIsNone(history.candidate)
        self.assertIsNone(history.last_success)
        with self.assertRaisesRegex(DutchmanError, "corrupt.*fresh build root"):
            self.start()
        self.assertEqual(self.store.path.read_text(), content)
        self.assertEqual(set(self.store.path.parent.iterdir()), before)

    def test_external_checkpoint_candidate_fields_must_be_coherent(self):
        path = str(self.root.parent / "remote" / "design" / "place" / "place.dcp")
        provenance = Provenance("external", path, path, "f" * 64, 24,
                                candidate_origin="dutchman",
                                candidate_build_root=str(self.root.parent / "remote"),
                                candidate_project="design", candidate_stage="place",
                                candidate_status="unverified")
        self.finish(self.start(provenance=provenance))
        document = json.loads(self.store.path.read_text())
        valid = provenance.record()
        without_status = dict(valid)
        del without_status["candidate_status"]
        for invalid in (
            dict(valid, candidate_status="verified"),
            dict(valid, extra="unknown"),
            without_status,
            dict(valid, candidate_project=None),
            dict(valid, candidate_project=12),
            dict(valid, candidate_stage=["place"]),
            dict(valid, candidate_build_root=True),
            dict(valid, path=12),
            dict(valid, realpath=["checkpoint"]),
            dict(valid, sha256=12),
        ):
            with self.subTest(checkpoint_input=invalid):
                document["records"][-1]["checkpoint_input"] = invalid
                self.assert_corrupt_checkpoint_record(document)

    def test_external_checkpoint_cannot_record_local_upstream_runs(self):
        path = str(self.root.parent / "external.dcp")
        provenance = Provenance("external", path, path, "f" * 64, 24)
        self.finish(self.start(provenance=provenance))
        before = self.store.path.read_bytes()
        self.assertEqual(self.store.read().candidate["checkpoint_input"], provenance.record())

        upstream = {"place": "b" * 32}
        with self.assertRaisesRegex(DutchmanError, "Invalid result evidence"):
            self.start(provenance=provenance, upstream_run_ids=upstream)
        self.assertEqual(self.store.path.read_bytes(), before)

        document = json.loads(before)
        document["records"][-1]["upstream_run_ids"] = upstream
        self.assert_corrupt_checkpoint_record(document)

    def test_symlink_record_is_rejected(self):
        self.finish(self.start())
        original = self.store.path.with_name("actual.json")
        self.store.path.rename(original)
        self.store.path.symlink_to(original)
        self.assertEqual(self.store.read().status, "corrupt")
        self.assertIsNone(self.store.read().candidate)
        with self.assertRaises(DutchmanError):
            self.start()
