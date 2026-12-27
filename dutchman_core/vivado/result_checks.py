"""Whether a Vivado result may feed the next stage, read-only.

A stage result is current when the latest record in its result store is a
success, its predecessor link still names the predecessor's latest successful
run (recursively, so a rerun anywhere upstream makes every dependent
ineligible), and the products it recorded are still the ones on disk. Phase 2
compares no source content or settings; Phase 3 adds that. An absent,
corrupt, running, failed or mismatched record never qualifies, and a file
without a record never qualifies either.
"""

import os
import stat
from dataclasses import dataclass
from typing import Optional

from ..shared.results import FAILED, RUNNING, SUCCESS, file_identity, store
from .paths import VivadoPaths, required_products
from .stages import previous_stage

CURRENT, MISSING, STALE, RUNNING_STATUS, FAILED_STATUS = (
    "current",
    "missing",
    "stale",
    "running",
    "failed",
)

# The Vivado project file is a live database: later stages that open the
# project (synth launches synth_1) rewrite it. Its recorded identity is kept
# for diagnosis, but only its presence is required for currency.
MUTABLE_PRODUCTS = frozenset({"project"})


@dataclass(frozen=True)
class Status:
    stage: str
    status: str  # CURRENT, MISSING, STALE, RUNNING_STATUS or FAILED_STATUS
    reason: str
    run_id: Optional[str] = None  # the latest run, when a record exists

    @property
    def current(self):
        return self.status == CURRENT


def stage_status(paths: VivadoPaths, stage: str) -> Status:
    """Status of one stage's active result, with a reason a person can act on."""
    return _check_result(paths, stage, check_outputs=True)


def _check_result(paths: VivadoPaths, stage: str, *, check_outputs: bool) -> Status:
    # Check the files this stage will supply. For earlier stages we only need
    # to know whether the recorded run is still the latest successful run.
    history = store(paths, stage).read()
    if history.status == "missing":
        return Status(stage, MISSING, f"{stage} has no recorded result")
    if history.status != "valid":
        return Status(
            stage,
            STALE,
            f"{stage} result record is {history.status.replace('_', ' ')}; "
            "it cannot authorize reuse (restore the valid records "
            "from a trusted backup or choose a fresh build root)",
        )
    latest = history.latest
    run_id = latest["run_id"]
    if latest["state"] == RUNNING:
        return Status(
            stage,
            RUNNING_STATUS,
            f"{stage} run {run_id} has no completion record (it is still running or was interrupted)",
            run_id,
        )
    if latest["state"] == FAILED:
        return Status(stage, FAILED_STATUS, f"the last {stage} run {run_id} failed", run_id)
    assert latest["state"] == SUCCESS
    if latest["checkpoint_input"] is None:
        predecessor = previous_stage(paths.project, stage)
        recorded = latest["upstream_run_ids"]
        if predecessor is None:
            if recorded:
                return Status(
                    stage,
                    STALE,
                    f"{stage} run {run_id} names upstream results "
                    f"{sorted(recorded)} it should not have",
                    run_id,
                )
        else:
            if set(recorded) != {predecessor}:
                was = ", ".join(sorted(recorded)) or "nothing"
                return Status(
                    stage,
                    STALE,
                    f"{stage} run {run_id} consumed {was}, but its predecessor is now {predecessor}",
                    run_id,
                )
            upstream = _check_result(paths, predecessor, check_outputs=False)
            if not upstream.current:
                return Status(
                    stage,
                    STALE,
                    f"{stage} run {run_id} depends on {predecessor}, which is not current: {upstream.reason}",
                    run_id,
                )
            if upstream.run_id != recorded[predecessor]:
                return Status(
                    stage,
                    STALE,
                    f"{stage} run {run_id} consumed {predecessor} run "
                    f"{recorded[predecessor]}, but {predecessor} has since been "
                    f"rerun as {upstream.run_id}",
                    run_id,
                )
    if check_outputs:
        problem = _outputs_problem(paths, stage, latest["outputs"])
        if problem:
            return Status(stage, STALE, f"{stage} run {run_id}: {problem}", run_id)
    return Status(stage, CURRENT, f"{stage} run {run_id} succeeded", run_id)


def _outputs_problem(paths, stage, recorded):
    wanted = required_products(paths, stage)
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
