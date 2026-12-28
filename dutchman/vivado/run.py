"""Run one Vivado script and verify the products and completion of each selected stage."""

import os
import re
import stat
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Optional, TextIO, Tuple

from .. import __version__
from ..shared.build_directory import Workspace, owned_path, remove_owned
from ..shared.errors import DutchmanError
from ..shared.git import git_context
from ..shared.process import replay_command
from ..shared.results import (
    FAILED,
    RUNNING,
    SUCCESS,
    ResultStore,
    Run,
    file_identity,
    new_run_id,
    record_problem,
    save_run_file,
    store,
    text_hash,
)
from .generate import Recipe, Stage, previous_stage
from .paths import HW, VivadoPaths, required_products
from .reports import parse_timing_summary


@dataclass(frozen=True)
class StageOutcome:
    stage: str
    ok: bool
    run_id: str  # the result store's run id for this stage
    reason: str
    metrics: Tuple[Tuple[str, float], ...] = ()


@dataclass(frozen=True)
class SessionResult:
    name: str  # "hw" for a single session, else the stage
    returncode: int
    log: str
    script: str
    command: Tuple[str, ...]
    stages: Tuple[StageOutcome, ...]

    @property
    def ok(self):
        return self.returncode == 0 and all(s.ok for s in self.stages)

    @property
    def failed(self) -> Optional[StageOutcome]:
        return next((s for s in self.stages if not s.ok), None)


@dataclass(frozen=True)
class _SessionContext:
    """Files and tool settings shared by all stages in one Vivado process."""

    paths: VivadoPaths
    run_id: str
    recipe: Recipe
    log: str
    cwd: str
    argv: Tuple[str, ...]

    @property
    def console(self) -> str:
        return os.path.join(self.cwd, "vivado.stdout")


@dataclass(frozen=True)
class _PreparedStage:
    step: Stage
    results: ResultStore
    run: Run


def begin_run(paths: VivadoPaths, ws: Workspace) -> str:
    """Reserve a fresh log directory under the writer lock."""
    folder = paths.path("logs")
    owned_path(ws, os.path.join(folder, "x"))
    os.makedirs(folder, exist_ok=True)
    while True:
        run_id = new_run_id()
        try:
            os.mkdir(paths.run_logs(run_id))
            return run_id
        except FileExistsError:
            continue


_EVENT = re.compile(r"^DUTCHMAN: (\S+) (\S+) (starting|complete)\s*$")


def session_progress(log, run_id, stages):
    """Stages that started and completed in this run, read from this session's log.

    Markers of other runs are ignored. The run's markers must follow the
    expected order; reading stops at the first one that does not.
    """
    expected = [(st, ev) for st in stages for ev in ("starting", "complete")]
    seen = []
    try:
        with open(log, encoding="utf-8", errors="replace") as stream:
            for line in stream:
                m = _EVENT.match(line)
                if not m or m.group(1) != run_id:
                    continue
                if len(seen) < len(expected) and (m.group(2), m.group(3)) == expected[len(seen)]:
                    seen.append(expected[len(seen)])
                else:
                    break
    except OSError:
        pass
    started = [st for st, ev in seen if ev == "starting"]
    complete = [st for st, ev in seen if ev == "complete"]
    return started, complete


def vivado_batch_command(vivado: str, script: str, log: str) -> list[str]:
    """Build the command line for a fresh batch Vivado process."""
    return [vivado, "-mode", "batch", "-notrace", "-nojournal", "-log", log, "-source", script]


def child_environment(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """Copy the supplied or current environment and remove DISPLAY for headless execution."""
    env = dict(os.environ if environ is None else environ)
    env.pop("DISPLAY", None)
    return env


def run(
    paths: VivadoPaths,
    ws: Workspace,
    recipe: Recipe,
    upstream: dict[str, str],
    out: TextIO,
    environ: Mapping[str, str] | None = None,
) -> SessionResult:
    """Run the already published Tcl once, preserving partial success and failure evidence."""
    steps = recipe.stages
    project = paths.project
    # Validate all products before removing any of them.
    for sc in steps:
        for path in sc.outputs:
            owned_path(ws, path)
        problem = record_problem(paths, sc.stage)
        if problem:
            raise DutchmanError(f"{project.name}: {problem} Nothing was run.")
    run_id = begin_run(paths, ws)
    log = paths.session_log(run_id, "vivado")
    cwd = paths.run_logs(run_id)
    producer = {"tool": "vivado", "generator": f"dutchman {__version__}"}
    git = git_context(os.path.dirname(project.config_path))
    argv = tuple(vivado_batch_command("vivado", recipe.path, log))
    session = _SessionContext(paths, run_id, recipe, log, cwd, argv)
    script_hash = text_hash(recipe.text)
    prepared = []
    try:
        previous = dict(upstream or {})
        # Prepare every selected stage before launching Vivado, even in a chain.
        for step in steps:
            results = store(paths, step.stage)
            record = results.start(
                effective_inputs={
                    "script": recipe.path,
                    "script_sha256": script_hash,
                    "inputs": list(step.inputs),
                    "external": bool(recipe.dcp and not prepared),
                },
                producer=producer,
                upstream_run_ids=previous,
                git=git,
            )
            stage = _PreparedStage(step, results, record)
            # Track the record before removal so a preparation failure finalizes it too.
            prepared.append(stage)
            for path in step.outputs:
                remove_owned(ws, path)
            previous = {step.stage: stage.run.run_id}
        returncode = _invoke_vivado(session, steps, environ, out)
    except BaseException:
        # Finalize every prepared stage as failed, then propagate.
        for stage in prepared:
            _finish(session, stage, FAILED)
        raise

    outcomes = _verify_stages(session, prepared, ws, returncode)
    result = SessionResult(
        HW if len(steps) > 1 else steps[0].stage, returncode, log, recipe.path, argv, outcomes
    )
    _report(session, result, out)
    return result


def _invoke_vivado(session, steps, environ, out):
    print(
        f"dutchman: {session.paths.project.name}: "
        + ", ".join(sc.stage for sc in steps)
        + " (one session)",
        file=out,
    )
    print(f"  script: {session.recipe.path}", file=out)
    print(f"  log:    {session.log}", file=out)
    out.flush()
    child_env = child_environment(environ)
    child_env["DUTCHMAN_RUN_ID"] = session.run_id
    with open(session.console, "w", encoding="utf-8") as console:
        try:
            proc = subprocess.Popen(
                session.argv,
                cwd=session.cwd,
                env=child_env,
                stdout=console,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
            )
        except OSError as exc:
            raise DutchmanError(
                f"Could not launch Vivado: {exc}. "
                "Put vivado on PATH, for example by sourcing settings64.sh."
            ) from exc
    with proc, open(session.console, encoding="utf-8", errors="replace") as console:
        try:
            running = True
            while running:
                try:
                    proc.wait(timeout=0.5)
                    running = False
                except subprocess.TimeoutExpired:
                    pass
                out.write(console.read())
                out.flush()
        except BaseException:  # never leave Vivado running, for example after Ctrl-C
            proc.kill()
            raise
    return proc.returncode


def _verify_stages(session, prepared, ws, returncode):
    names = [stage.step.stage for stage in prepared]
    began, complete = session_progress(session.log, session.run_id, names)
    last_started = began[-1] if began else None
    outcomes = []
    verified = True
    for stage in prepared:
        sc = stage.step
        reason = None
        if not verified:
            reason = "its predecessor in this session was not verified"
        elif sc.stage not in complete:
            if sc.stage in began:
                reason = f"the session stopped during {sc.stage} (exit status {returncode})"
            elif returncode:
                reason = f"never started; the session stopped earlier (exit status {returncode})"
            else:
                reason = "no completion marker for this run in the session log"
        elif returncode and sc.stage == last_started:
            reason = f"exit status {returncode} after the stage's own Tcl finished"
        else:
            reason = _products_problem(ws, sc)
        ok = reason is None
        verified = verified and ok
        metrics = _finish(session, stage, SUCCESS if ok else FAILED)
        outcomes.append(
            StageOutcome(
                sc.stage, ok, stage.run.run_id, reason or "verified", tuple(sorted(metrics.items()))
            )
        )
    return tuple(outcomes)


def _products_problem(ws, sc):
    """None when every declared and required product is a nonempty regular file."""
    for path in sc.outputs:
        try:
            owned_path(ws, path)
        except DutchmanError as exc:
            return str(exc)
        try:
            st = os.lstat(path)
        except OSError:
            return f"required product {path} was not written"
        if not os.path.isfile(path) or os.path.islink(path):
            return f"required product {path} is not a regular file"
        if st.st_size == 0:
            return f"required product {path} is empty"
    return None


def _finish(session, stage, state):
    sc = stage.step
    run = stage.run
    saved_files = {}
    for name, src in (
        ("log", session.log),
        ("console", session.console),
        ("script", session.recipe.path),
    ):
        save_run_file(run, name, src, saved_files)
    outputs = {}
    metrics = {}
    for kind, path in required_products(session.paths, sc.stage):
        if kind.startswith("report:"):
            save_run_file(run, kind.replace(":", "_"), path, saved_files)
        if state == SUCCESS:
            outputs[kind] = file_identity(path)
    if state == SUCCESS and sc.stage == "route":
        metrics = parse_timing_summary(session.paths.report("route", "timing"))
    stage.results.finish(
        run, state=state, outputs=outputs, metrics=metrics, evidence_paths=saved_files
    )
    return metrics


def _format_slack(value):
    return f"{value:.3f} ns" if isinstance(value, (int, float)) else "unavailable"


def _report_route_timing(result, paths, out):
    route = next((s for s in result.stages if s.stage == "route" and s.ok), None)
    if route is None:
        return
    metrics = dict(route.metrics)
    print(
        f"  timing: WNS {_format_slack(metrics.get('wns'))}, "
        f"WHS {_format_slack(metrics.get('whs'))}",
        file=out,
    )
    print(
        f"  reports: {paths.report('route', 'timing')}, "
        f"{paths.report('route', 'route_status')}, "
        f"{paths.report('route', 'drc')}",
        file=out,
    )


def _report(session, result, out):
    paths = session.paths
    name = paths.project.name
    if result.ok:
        print(f"dutchman: {name}: verified " + ", ".join(s.stage for s in result.stages), file=out)
        _report_route_timing(result, paths, out)
        out.flush()
        return
    bad = result.failed
    if bad is None:  # every stage verified, yet the process failed
        bad = result.stages[-1]
    label = f"{result.name} FAILED at {bad.stage}" if result.name == HW else f"{bad.stage} FAILED"
    print(f"dutchman: {name}: {label} ({bad.reason})", file=out)
    good = [s.stage for s in result.stages if s.ok]
    if good:
        print(f"  verified before the failure: {', '.join(good)}", file=out)
    _report_route_timing(result, paths, out)
    replay_log = os.path.join(session.cwd, f"replay-{bad.stage}.log")
    print(f"  stage:  {bad.stage}", file=out)
    print(f"  log:    {result.log}", file=out)
    print(f"  script: {session.recipe.path}", file=out)
    replay = vivado_batch_command(session.argv[0], session.recipe.path, replay_log)
    print(f"  replay: {replay_command(session.cwd, replay)}", file=out)
    print("  (a replay is diagnostic; rerun the make target to record a result)", file=out)
    out.flush()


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
    if latest["checkpoint_input"] is None and not latest["effective_inputs"].get("external"):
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
