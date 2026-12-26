"""Whether a stage's recorded result may feed the next stage, read-only.

A stage result is current when the latest record in its result store is a
success, its predecessor link still names the predecessor's latest successful
run (recursively, so a rerun anywhere upstream makes every dependent
ineligible), and the products it recorded are still the ones on disk. Phase 2
compares no source content or settings; Phase 3 adds that. An absent,
corrupt, running, failed or mismatched record never qualifies, and a file
without a record never qualifies either.
"""

import hashlib
import os
import stat
from dataclasses import dataclass
from typing import Optional

from ..vivado.generate import required_products
from .results import FAILED, RUNNING, SUCCESS, ResultStore

CURRENT, MISSING, STALE, RUNNING_STATUS, FAILED_STATUS = (
    "current", "missing", "stale", "running", "failed")

# The Vivado project file is a live database: later stages that open the
# project (synth launches synth_1) rewrite it. Its recorded identity is kept
# for diagnosis, but only its presence is required for currency.
MUTABLE_PRODUCTS = frozenset({"project"})

# The logical result name each stage records under.
RESULT = "result"


@dataclass(frozen=True)
class Status:
    stage: str
    status: str                  # CURRENT, MISSING, STALE, RUNNING_STATUS or FAILED_STATUS
    reason: str
    run_id: Optional[str] = None  # the latest run, when a record exists

    @property
    def current(self):
        return self.status == CURRENT


def store(layout, stage):
    """The result store for one stage of the layout's project."""
    return ResultStore(os.path.dirname(layout.root), layout.project.name, stage, RESULT)


def file_identity(path):
    """path, sha256 and size of a regular file, read in chunks."""
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
            size += len(chunk)
    return {"path": os.path.abspath(path), "sha256": digest.hexdigest(), "size": size}


def record_problem(layout, stage):
    """Why the stage's own records cannot take a new run, or None.

    A corrupt or unknown-schema records.json can neither authorize reuse nor
    accept a new run, so a stage that would run is refused before any write.
    """
    results = store(layout, stage)
    history = results.read()
    if history.status in ("missing", "valid"):
        return None
    return (f"{stage} evidence {results.path} is {history.status.replace('_', ' ')}; "
            "it cannot authorize reuse or record a new run. Restore the valid records from "
            "a trusted backup or choose a fresh build root.")


def stage_status(layout, stage):
    """Status of one stage's active result, with a reason a person can act on."""
    return _status(layout, stage, check_outputs=True, seen={})


def _status(layout, stage, check_outputs, seen):
    key = (stage, check_outputs)
    if key in seen:
        return seen[key]
    seen[key] = result = _evaluate(layout, stage, check_outputs, seen)
    return result


def _evaluate(layout, stage, check_outputs, seen):
    history = store(layout, stage).read()
    if history.status == "missing":
        return Status(stage, MISSING, f"{stage} has no recorded result")
    if history.status != "valid":
        return Status(stage, STALE, f"{stage} evidence is {history.status.replace('_', ' ')}; "
                                    "it cannot authorize reuse (restore the valid records "
                                    "from a trusted backup or choose a fresh build root)")
    latest = history.latest
    rid = latest["run_id"]
    if latest["state"] == RUNNING:
        return Status(stage, RUNNING_STATUS,
                      f"{stage} run {rid} has no completion record (it is still running "
                      "or was interrupted)", rid)
    if latest["state"] == FAILED:
        return Status(stage, FAILED_STATUS, f"the last {stage} run {rid} failed", rid)
    assert latest["state"] == SUCCESS
    if latest["checkpoint_input"] is None:
        pred = layout.predecessor(stage)
        recorded = latest["upstream_run_ids"]
        if pred is None:
            if recorded:
                return Status(stage, STALE, f"{stage} run {rid} names upstream results "
                                            f"{sorted(recorded)} it should not have", rid)
        else:
            if set(recorded) != {pred}:
                was = ", ".join(sorted(recorded)) or "nothing"
                return Status(stage, STALE, f"{stage} run {rid} consumed {was}, but its "
                                            f"predecessor is now {pred}", rid)
            up = _status(layout, pred, False, seen)
            if not up.current:
                return Status(stage, STALE, f"{stage} run {rid} depends on {pred}, which is "
                                            f"not current: {up.reason}", rid)
            if up.run_id != recorded[pred]:
                return Status(stage, STALE, f"{stage} run {rid} consumed {pred} run "
                                            f"{recorded[pred]}, but {pred} has since been "
                                            f"rerun as {up.run_id}", rid)
    if check_outputs:
        problem = _outputs_problem(layout, stage, latest["outputs"])
        if problem:
            return Status(stage, STALE, f"{stage} run {rid}: {problem}", rid)
    return Status(stage, CURRENT, f"{stage} run {rid} succeeded", rid)


def _outputs_problem(layout, stage, recorded):
    wanted = required_products(layout, stage)
    if set(recorded) != {kind for kind, _ in wanted}:
        return "its recorded products no longer match the stage's required products"
    for kind, path in wanted:
        identity = recorded[kind]
        if identity["path"] != os.path.abspath(path):
            return f"{kind} was recorded at {identity['path']}, not {path}"
        try:
            st = os.lstat(path)
        except OSError:
            return f"{path} is missing"
        if not stat.S_ISREG(st.st_mode):
            return f"{path} is not a regular file"
        if st.st_size == 0 or identity["size"] == 0:
            return f"{path} is empty"
        if kind in MUTABLE_PRODUCTS:
            continue
        if st.st_size != identity["size"]:
            return f"{path} changed since the run recorded it"
        try:
            if file_identity(path)["sha256"] != identity["sha256"]:
                return f"{path} changed since the run recorded it"
        except OSError as exc:
            return f"{path} is unreadable ({exc.strerror})"
    return None
