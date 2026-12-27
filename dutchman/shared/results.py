"""Persistent stage results, independent of the executor and vendor tools.

Mutators require the caller to hold workspace_writer and pass preflight before
start(). Publish start before touching active products. Write logs and reports
under the returned run directory and close them before finish(). Active
products stay at their stage-specific locations. Readers need no lock.

A result's JSON file holds its ordered run history. One atomic replacement
publishes the whole view, so a reader can never fall back to an older success
because a separate index or record was left unpublished.
"""

import hashlib
import json
import math
import os
import re
import secrets
import shutil
import stat
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .errors import DutchmanError

SCHEMA = 1
RUNNING, SUCCESS, FAILED = "running", "success", "failed"
_COMPONENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")
_RUN_ID = re.compile(r"[0-9a-f]{32}")
_FIELDS = {
    "run_id",
    "state",
    "effective_inputs",
    "producer",
    "upstream_run_ids",
    "outputs",
    "metrics",
    "git",
    "evidence_paths",
    "checkpoint_input",
}
# The checkpoint input is part of schema 1. Keep its serialized fields explicit
# so changes to Vivado's runtime types cannot silently change the reader.
_CANDIDATE_FIELDS = {
    "candidate_origin",
    "candidate_build_root",
    "candidate_project",
    "candidate_stage",
    "candidate_status",
}
_PROVENANCE_FIELDS = {
    "origin",
    "path",
    "realpath",
    "sha256",
    "size",
    "certifies_local_ancestry",
    *_CANDIDATE_FIELDS,
}
RESULT = "result"


@dataclass(frozen=True)
class Run:
    run_id: str
    directory: Path


@dataclass(frozen=True)
class ResultHistory:
    status: str  # missing, corrupt, unknown_schema, or valid
    records: tuple = ()

    @property
    def latest(self) -> Optional[dict]:
        return self.records[-1] if self.records else None

    @property
    def last_success(self) -> Optional[dict]:
        """Historical success. A failed rerun may have replaced its output files.

        Use candidate for reuse checks.
        """
        return next(
            (record for record in reversed(self.records) if record["state"] == SUCCESS), None
        )

    @property
    def candidate(self) -> Optional[dict]:
        """Evidence eligible for further input, producer and output checks."""
        latest = self.latest
        return latest if latest and latest["state"] == SUCCESS else None


class ResultStore:
    def __init__(self, build_root, project, stage, result):
        for name in (project, stage, result):
            if not _COMPONENT.fullmatch(name):
                raise DutchmanError(f"Invalid result key component {name!r}.")
        root = Path(build_root).resolve()
        self._key = dict(build_root=str(root), project=project, stage=stage, result=result)
        self._workspace = root / project
        self.path = self._workspace / "evidence" / stage / result / "records.json"

    def read(self):
        """Read one snapshot. Incomplete runs never supply a reuse candidate."""
        try:
            self._check_path(self.path)
            if not stat.S_ISREG(self.path.stat().st_mode):
                return ResultHistory("corrupt")
            with self.path.open(encoding="utf-8") as stream:
                document = json.load(
                    stream,
                    parse_constant=_invalid_constant,
                    object_pairs_hook=_unique_object,
                    parse_float=_finite_float,
                )
            if not isinstance(document, dict) or type(document.get("schema")) is not int:
                return ResultHistory("corrupt")
            if document["schema"] != SCHEMA:
                return ResultHistory("unknown_schema")
            records = document.get("records")
            if document.get("key") != self._key or not self._valid_history(records):
                return ResultHistory("corrupt")
        except FileNotFoundError:
            return ResultHistory("missing")
        except (OSError, ValueError, RuntimeError, DutchmanError):
            return ResultHistory("corrupt")
        return ResultHistory("valid", tuple(records))

    def start(self, *, effective_inputs, producer, upstream_run_ids, git, provenance=None):
        """Start after preflight. A prior unfinished run is retained as failed.

        checkpoint_input.sha256 records the bytes hashed during preflight.
        Certifying the bytes the tool consumed requires a verified handoff.
        """
        history = self._writable_history()
        run_id = uuid.uuid4().hex
        run = Run(run_id, self.path.parent / run_id)
        record = dict(
            run_id=run_id,
            state=RUNNING,
            effective_inputs=effective_inputs,
            producer=producer,
            upstream_run_ids=upstream_run_ids,
            git=git,
            outputs={},
            metrics={},
            evidence_paths={},
            checkpoint_input=provenance.record() if provenance is not None else None,
        )
        if history and history[-1]["state"] == RUNNING:
            history[-1] = dict(history[-1], state=FAILED)
        history.append(record)
        payload = self._encode(history)
        self._check_path(run.directory)
        run.directory.mkdir(parents=True)
        self._publish(payload)
        return run

    def finish(self, run, *, state, outputs, metrics, evidence_paths):
        """Publish the latest run's terminal state after the caller verifies it.

        Outputs map logical names to identities with path, sha256 and size.
        Evidence paths are named absolute paths under run.directory. Logs and
        reports written there can be inspected even without a terminal record.
        """
        history = self._writable_history()
        if (
            not history
            or history[-1]["state"] != RUNNING
            or history[-1]["run_id"] != run.run_id
            or run.directory != self.path.parent / run.run_id
        ):
            raise DutchmanError(f"Run {run.run_id} is not the active run for {self.path}.")
        if state not in (SUCCESS, FAILED):
            raise DutchmanError(f"Invalid terminal run state {state!r}.")
        paths = {name: os.fspath(path) for name, path in evidence_paths.items()}
        for path in paths.values():
            self._check_path(Path(path))
        history[-1] = dict(
            history[-1], state=state, outputs=outputs, metrics=metrics, evidence_paths=paths
        )
        self._publish(self._encode(history))

    def _writable_history(self):
        history = self.read()
        if history.status not in ("missing", "valid"):
            raise DutchmanError(
                f"Cannot publish result record over {history.status} {self.path}. "
                "Restore the valid records from a trusted backup or choose a fresh build root."
            )
        return list(history.records)

    def _check_path(self, path):
        # The enclosing workspace guard validates ownership. Reject symlinks
        # even inside that workspace so results cannot alias one another.
        if not path.is_relative_to(self._workspace) or ".." in path.parts or path.resolve() != path:
            raise DutchmanError(f"Unsafe result record path {path}.")

    def _valid_history(self, records):
        if not isinstance(records, list) or not records:
            return False
        seen = set()
        for index, record in enumerate(records):
            if not isinstance(record, dict) or record.keys() != _FIELDS:
                return False
            run_id = record["run_id"]
            if not isinstance(run_id, str) or not _RUN_ID.fullmatch(run_id) or run_id in seen:
                return False
            seen.add(run_id)
            state = record["state"]
            if state not in (RUNNING, SUCCESS, FAILED):
                return False
            if state == RUNNING and (
                index != len(records) - 1
                or any(record[field] for field in ("outputs", "metrics", "evidence_paths"))
            ):
                return False
            if not self._valid_fields(record):
                return False
        return True

    def _valid_fields(self, record):
        if not all(
            isinstance(record[field], dict)
            for field in (
                "effective_inputs",
                "producer",
                "upstream_run_ids",
                "outputs",
                "metrics",
                "git",
                "evidence_paths",
            )
        ):
            return False
        if not record["producer"] or (record["state"] == SUCCESS and not record["outputs"]):
            return False
        if not all(
            isinstance(run_id, str) and _RUN_ID.fullmatch(run_id)
            for run_id in record["upstream_run_ids"].values()
        ):
            return False
        if not all(_valid_file_identity(identity) for identity in record["outputs"].values()):
            return False
        directory = self.path.parent / record["run_id"]
        for path in record["evidence_paths"].values():
            if (
                not isinstance(path, str)
                or not Path(path).is_relative_to(directory)
                or Path(path) == directory
                or ".." in Path(path).parts
                or "\0" in path
            ):
                return False
        checkpoint = record["checkpoint_input"]
        return checkpoint is None or (
            not record["upstream_run_ids"] and _valid_checkpoint_input(checkpoint)
        )

    def _encode(self, history):
        try:
            payload = json.dumps(
                dict(schema=SCHEMA, key=self._key, records=history), allow_nan=False, indent=2
            )
            records = json.loads(payload, object_pairs_hook=_unique_object)["records"]
        except (TypeError, ValueError, RecursionError) as exc:
            raise DutchmanError(f"Invalid result record for {self.path}: {exc}") from exc
        if not self._valid_history(records):
            raise DutchmanError(f"Invalid result record for {self.path}.")
        return payload + "\n"

    def _publish(self, payload):
        stream = tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=self.path.parent, prefix=".records-", delete=False
        )
        temporary = Path(stream.name)
        try:
            with stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            temporary.unlink(missing_ok=True)
        # Persist the rename and any directories created by the first start.
        for directory in (self.path.parent, *self.path.parent.parents):
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            if directory == self._workspace:
                break


def store(paths, stage: str) -> ResultStore:
    """Open the result store for a stage in this project."""
    return ResultStore(os.path.dirname(paths.root), paths.project.name, stage, RESULT)


def file_identity(path: str | os.PathLike[str]) -> dict:
    """path, sha256 and size of a regular file, read in chunks."""
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
            size += len(chunk)
    return {"path": os.path.abspath(path), "sha256": digest.hexdigest(), "size": size}


def record_problem(paths, stage: str) -> Optional[str]:
    """Why the stage's own records cannot take a new run, or None.

    A corrupt or unknown-schema records.json can neither authorize reuse nor
    accept a new run, so a stage that would run is refused before any write.
    """
    results = store(paths, stage)
    history = results.read()
    if history.status in ("missing", "valid"):
        return None
    return (
        f"{stage} result record {results.path} is {history.status.replace('_', ' ')}; "
        "it cannot authorize reuse or record a new run. Restore the valid records from "
        "a trusted backup or choose a fresh build root."
    )


def _valid_checkpoint_input(checkpoint):
    if (
        not isinstance(checkpoint, dict)
        or checkpoint.keys() != _PROVENANCE_FIELDS
        or checkpoint["origin"] != "external"
        or checkpoint["certifies_local_ancestry"] is not False
        or not _valid_file_identity(checkpoint)
        or not _absolute_path(checkpoint["realpath"])
    ):
        return False
    candidates = [checkpoint[name] for name in _CANDIDATE_FIELDS]
    return all(value is None for value in candidates) or (
        all(isinstance(value, str) and value for value in candidates)
        and checkpoint["candidate_origin"] == "dutchman"
        and checkpoint["candidate_status"] == "unverified"
        and _absolute_path(checkpoint["candidate_build_root"])
    )


def _absolute_path(value):
    return isinstance(value, str) and "\0" not in value and Path(value).is_absolute()


def _valid_file_identity(identity):
    return (
        isinstance(identity, dict)
        and _absolute_path(identity.get("path"))
        and isinstance(identity.get("sha256"), str)
        and re.fullmatch(r"[a-f0-9]{64}", identity["sha256"]) is not None
        and type(identity.get("size")) is int
        and identity["size"] >= 0
    )


def _finite_float(value):
    result = float(value)
    if not math.isfinite(result):
        _invalid_constant(value)
    return result


def _invalid_constant(value):
    raise ValueError(f"Invalid JSON constant {value}.")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key {key!r}.")
        result[key] = value
    return result


def new_run_id() -> str:
    """A readable, sortable, random identifier for one invocation's sessions."""
    return time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)


def save_run_file(run: Run, name: str, src: str, saved_files: dict[str, Path]) -> None:
    """Keep a copy of src in the run's folder.

    A copy, not a hard link: a hand replay may rewrite an active report in
    place, and that must not alter the recorded history.
    """
    if not os.path.isfile(src) or os.path.islink(src):
        return
    dest = Path(run.directory) / f"{name}{os.path.splitext(src)[1]}"
    try:
        shutil.copyfile(src, dest)
    except OSError:
        return
    saved_files[name] = dest


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
