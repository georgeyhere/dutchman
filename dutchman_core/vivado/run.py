"""Run generated stage scripts in a fresh tool process and record their results.

One session is one Vivado process running one run-specific driver
(scripts/<run-id>/<name>.tcl) with its own log (logs/<run-id>/<name>.log).
A single-session make hw drives every stage in one session; per-stage and
explicit stage runs drive one stage per session. The run folders are created
exclusively, so a session never overwrites another session's log or driver.

For each stage, in order, before the tool starts: publish a running record in
the stage's result store, then remove only that stage's own declared
products. After the session ends, each stage is verified on its own: its
driver markers for this run must appear in order in this session's log, every
declared product must be a nonempty regular file, its predecessor in the
session must have verified, and a nonzero exit fails the stage that was
running when the session stopped. Only verified stages are recorded as
successes; every other started stage is recorded as failed (in a single
session that includes stages the session never reached, since all of their
records start before the tool does). A crash after route wrote its checkpoint
therefore leaves place current, route failed and bit ineligible.

There is no incremental scheduling here: the caller chooses the stages.
"""

import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

from .. import __version__
from ..shared.build_directory import owned_path, remove_owned
from ..shared.errors import DutchmanError
from ..shared.results import FAILED, SUCCESS, ResultStore, Run, file_identity, record_problem, store
from .generate import StageScript, generate_driver, write_scripts
from .paths import HW, VivadoPaths, new_run_id, required_products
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
    driver: str
    command: Tuple[str, ...]
    stages: Tuple[StageOutcome, ...]

    @property
    def ok(self):
        return self.returncode == 0 and all(s.ok for s in self.stages)

    @property
    def failed(self) -> Optional[StageOutcome]:
        return next((s for s in self.stages if not s.ok), None)

    def run_id(self, stage):
        return next(s.run_id for s in self.stages if s.stage == stage)


@dataclass(frozen=True)
class _SessionContext:
    """Files and tool settings shared by all stages in one Vivado process."""

    paths: VivadoPaths
    run_id: str
    driver: StageScript
    log: str
    cwd: str
    argv: Tuple[str, ...]

    @property
    def console(self) -> str:
        return os.path.join(self.cwd, self.driver.stage + ".stdout")


@dataclass(frozen=True)
class _PreparedStage:
    script: StageScript
    results: ResultStore
    run: Run


def begin_run(paths, ws):
    """Create this invocation's own scripts/<run-id>/ and logs/<run-id>/ folders."""
    for parent in (paths.path("scripts"), paths.path("logs")):
        owned_path(ws, os.path.join(parent, "x"))
        os.makedirs(parent, exist_ok=True)
    while True:
        run_id = new_run_id()
        try:
            os.mkdir(paths.run_logs(run_id))
        except FileExistsError:
            continue
        try:
            os.mkdir(paths.run_scripts(run_id))
        except FileExistsError:
            os.rmdir(paths.run_logs(run_id))
            continue
        return run_id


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


def replay_command(cwd, argv):
    """A shell-safe command line that runs argv from cwd."""
    return f"cd {shlex.quote(cwd)} && " + " ".join(shlex.quote(a) for a in argv)


def git_context(folder):
    """Git revision and dirty state of the consumer, for diagnosis only."""

    def git(*args):
        return subprocess.run(
            ["git", "-C", folder, *args],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=30,
        )

    try:
        head = git("rev-parse", "HEAD")
        if head.returncode != 0:
            return {}
        dirty = git("status", "--porcelain", "--untracked-files=no")
        return {
            "revision": head.stdout.strip(),
            "dirty": bool(dirty.stdout.strip()) if dirty.returncode == 0 else None,
        }
    except (OSError, subprocess.SubprocessError):
        return {}


def run_vivado_session(
    paths,
    ws,
    run_id,
    scripts,
    *,
    chain,
    vivado,
    mode,
    upstream=None,
    provenance=None,
    out=None,
    environ=None,
) -> SessionResult:
    """Run scripts (standalone StageScripts, in order) in one fresh tool process.

    Call inside workspace_writer, passing the Workspace it yields and a run_id
    from begin_run. upstream maps the first stage's predecessor to the run id
    it consumes; provenance is a DCP= input's dcp.Provenance. Returns a
    SessionResult; tool failures are results, refusals raise DutchmanError.

    Every selected stage is prepared (record started, its own outputs
    removed) before Vivado is launched, even in a chain.
    """
    out = out or sys.stdout
    project = paths.project
    # Every product must be removable output, and every stage's records must
    # accept a new run, before any record or file changes.
    for sc in scripts:
        for path in sc.outputs:
            owned_path(ws, path)
    for sc in scripts:
        problem = record_problem(paths, sc.stage)
        if problem:
            raise DutchmanError(f"{project.name}: {problem} Nothing was run.")
    driver = generate_driver(paths, run_id, scripts, chain)
    log = paths.session_log(run_id, driver.stage)
    cwd = paths.run_logs(run_id)
    for path in (driver.path, log):
        if os.path.lexists(path):
            raise DutchmanError(f"Refusing to reuse {path}: it belongs to another session.")
    write_scripts([driver])
    producer = {
        "tool": "vivado",
        "version": project.vivado_version,
        "executable": vivado,
        "generator": f"dutchman {__version__}",
    }
    git = git_context(os.path.dirname(project.config_path))
    argv = tuple(vivado_batch_command(vivado, driver.path, log))

    session = _SessionContext(paths, run_id, driver, log, cwd, argv)
    prepared = []
    try:
        previous = dict(upstream or {})
        # Prepare every selected stage before launching Vivado, even in a chain.
        for stage_script in scripts:
            stage = _start_stage(
                paths,
                stage_script,
                driver,
                mode,
                producer,
                previous,
                git,
                provenance if not prepared else None,
            )
            # Track the record before removal so a preparation failure finalizes it too.
            prepared.append(stage)
            for path in stage_script.outputs:
                remove_owned(ws, path)
            previous = {stage_script.stage: stage.run.run_id}
        returncode = _invoke_vivado(session, scripts, chain, environ, out)
    except BaseException:
        # Finalize every prepared stage as failed, then propagate.
        for stage in prepared:
            _finish(session, stage, FAILED)
        raise

    outcomes = _verify_stages(session, prepared, ws, returncode)
    result = SessionResult(driver.stage, returncode, log, driver.path, argv, outcomes)
    _report(session, result, scripts, out)
    return result


def _start_stage(paths, script, driver, mode, producer, previous, git, provenance):
    results = store(paths, script.stage)
    run = results.start(
        effective_inputs={
            "script": script.path,
            "script_sha256": _text_hash(script.text),
            "inputs": list(script.inputs),
            "session": mode,
            "driver": driver.path,
        },
        producer=producer,
        upstream_run_ids=previous,
        git=git,
        provenance=provenance,
    )
    return _PreparedStage(script, results, run)


def _invoke_vivado(session, scripts, chain, environ, out):
    print(
        f"dutchman: {session.paths.project.name}: "
        + ", ".join(sc.stage for sc in scripts)
        + (" (one session)" if chain else ""),
        file=out,
    )
    print(f"  driver: {session.driver.path}", file=out)
    print(f"  log:    {session.log}", file=out)
    out.flush()
    child_env = child_environment(environ)
    with open(session.console, "w", encoding="utf-8") as console:
        try:
            proc = subprocess.run(
                session.argv,
                cwd=session.cwd,
                env=child_env,
                stdout=console,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
            )
        except OSError as exc:
            raise DutchmanError(
                f"Could not launch Vivado at {session.argv[0]}: {exc}. "
                "Verify that Vivado can run from that installation, then source its "
                "settings64.sh and retry."
            ) from exc
    return proc.returncode


def _verify_stages(session, prepared, ws, returncode):
    names = [stage.script.stage for stage in prepared]
    began, complete = session_progress(session.log, session.run_id, names)
    last_started = began[-1] if began else None
    outcomes = []
    verified = True
    for stage in prepared:
        sc = stage.script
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
            reason = _products_problem(ws, session.paths, sc)
        ok = reason is None
        verified = verified and ok
        metrics = _finish(session, stage, SUCCESS if ok else FAILED)
        outcomes.append(
            StageOutcome(
                sc.stage, ok, stage.run.run_id, reason or "verified", tuple(sorted(metrics.items()))
            )
        )
    return tuple(outcomes)


def _products_problem(ws, paths, sc):
    """None when every declared and required product is a nonempty regular file."""
    outputs = list(sc.outputs)
    outputs += [p for _, p in required_products(paths, sc.stage) if p not in outputs]
    for path in outputs:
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
    sc = stage.script
    run = stage.run
    saved_files = {}
    for name, src in (
        ("log", session.log),
        ("console", session.console),
        ("driver", session.driver.path),
        ("script", sc.path),
    ):
        _save_run_file(run, name, src, saved_files)
    outputs = {}
    metrics = {}
    for kind, path in required_products(session.paths, sc.stage):
        if kind.startswith("report:"):
            _save_run_file(run, kind.replace(":", "_"), path, saved_files)
        if state == SUCCESS:
            outputs[kind] = file_identity(path)
    if state == SUCCESS and sc.stage == "route":
        metrics = parse_timing_summary(session.paths.report("route", "timing"))
    stage.results.finish(
        run, state=state, outputs=outputs, metrics=metrics, evidence_paths=saved_files
    )
    return metrics


def _save_run_file(run, name, src, saved_files):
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


def _text_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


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


def _report(session, result, scripts, out):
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
    sc = next(s for s in scripts if s.stage == bad.stage)
    label = f"{result.name} FAILED at {bad.stage}" if result.name == HW else f"{bad.stage} FAILED"
    print(f"dutchman: {name}: {label} ({bad.reason})", file=out)
    good = [s.stage for s in result.stages if s.ok]
    if good:
        print(f"  verified before the failure: {', '.join(good)}", file=out)
    _report_route_timing(result, paths, out)
    replay_log = os.path.join(session.cwd, f"replay-{bad.stage}.log")
    print(f"  stage:  {bad.stage}", file=out)
    print(f"  log:    {result.log}", file=out)
    print(f"  script: {sc.path}", file=out)
    print(f"  driver: {result.driver}", file=out)
    replay = vivado_batch_command(session.argv[0], sc.path, replay_log)
    print(f"  replay: {replay_command(session.cwd, replay)}", file=out)
    print("  (a replay is diagnostic; rerun the make target to record a result)", file=out)
    out.flush()
