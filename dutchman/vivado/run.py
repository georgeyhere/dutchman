"""Run one Vivado script and verify the products and completion of each selected stage."""

import os
import re
import secrets
import shlex
import stat
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Optional, TextIO, Tuple

from ..shared.build_directory import Workspace, owned_path, remove_owned
from ..shared.errors import DutchmanError
from ..shared.results import FAILED, RUNNING, SUCCESS, Result, load_build_state, save_build_state
from .generate import Recipe, previous_stage
from .paths import HW, VivadoPaths, required_products
from .reports import parse_timing_summary


@dataclass(frozen=True)
class StageOutcome:
    stage: str
    ok: bool
    reason: str


@dataclass(frozen=True)
class SessionResult:
    returncode: int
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
    state: dict[str, Result],
    out: TextIO,
    environ: Mapping[str, str] | None = None,
) -> SessionResult:
    """Publish running state before replacing any active output."""
    steps = recipe.stages
    run_id = secrets.token_hex(12)
    log = paths.log
    argv = tuple(vivado_batch_command("vivado", recipe.path, log))
    session = _SessionContext(paths, run_id, recipe, log, paths.log_dir, argv)

    # Validate every destination before removing the previous run's files.
    files = [log, session.console]
    for step in steps:
        files.extend(step.outputs)
    for path in files:
        owned_path(ws, path)

    #--------------------------#
    # Stage Preparation        #
    #--------------------------#

    # A checkpoint supplied by the caller starts an independent chain.
    predecessor = previous_stage(paths.project, steps[0].stage)
    upstream = {}
    if recipe.dcp:
        upstream = None
    elif predecessor:
        upstream = {predecessor: state[predecessor].run_id}

    for step in steps:
        state[step.stage] = Result(RUNNING, run_id, upstream)
        upstream = {step.stage: run_id}
    save_build_state(ws.root, state)

    try:
        os.makedirs(session.cwd, exist_ok=True)
        for path in files:
            remove_owned(ws, path)

        # Run one Tcl recipe and keep the verified prefix if a later stage fails.
        returncode = _invoke_vivado(session, steps, environ, out)
        outcomes = _verify_stages(session, steps, ws, returncode)
        for outcome in outcomes:
            outputs = {}
            if outcome.ok:
                for kind, path in required_products(paths, outcome.stage):
                    outputs[kind] = os.path.getsize(path)
            upstream = state[outcome.stage].upstream
            state[outcome.stage] = Result(
                SUCCESS if outcome.ok else FAILED, run_id, upstream, outputs
            )
    except BaseException:
        for step in steps:
            state[step.stage] = Result(FAILED, run_id, state[step.stage].upstream)
        raise
    finally:
        save_build_state(ws.root, state)

    result = SessionResult(returncode, outcomes)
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
    with open(session.console, "x", encoding="utf-8") as console:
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


def _verify_stages(session, steps, ws, returncode):
    names = [step.stage for step in steps]
    began, complete = session_progress(session.log, session.run_id, names)
    last_started = began[-1] if began else None
    outcomes = []
    verified = True
    for sc in steps:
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
        outcomes.append(StageOutcome(sc.stage, ok, reason or "verified"))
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


def _format_slack(value):
    return (
        f"{value:.3f} ns"
        if isinstance(value, (int, float)) and not isinstance(value, bool)
        else "unavailable"
    )


def _format_timing_status(met: bool | None) -> str:
    if met is True:
        return "timing met"
    if met is False:
        return "timing NOT MET"
    return "timing (status unknown)"


def _report_route_timing(result, paths, out):
    route = next((s for s in result.stages if s.stage == "route" and s.ok), None)
    if route is None:
        return
    metrics = parse_timing_summary(paths.report("route", "timing"))
    print(
        f"  {_format_timing_status(metrics.get('met'))}: "
        f"WNS {_format_slack(metrics.get('wns'))}, "
        f"WHS {_format_slack(metrics.get('whs'))}, "
        f"WPWS {_format_slack(metrics.get('wpws'))}",
        file=out,
    )
    print(
        f"  reports: {paths.report('route', 'timing')}, "
        f"{paths.report('route', 'route_status')}, "
        f"{paths.report('route', 'drc')}",
        file=out,
    )


_ERROR_LINE_LIMIT = 5
_ERROR_LINE_LENGTH = 200


def _log_errors(
    log: str, limit: int = _ERROR_LINE_LIMIT, max_length: int = _ERROR_LINE_LENGTH
) -> tuple[list[str], int]:
    """Return up to ``limit`` distinct ERROR lines from ``log`` and the remaining count.

    Preserves first-seen order, ignores CRITICAL WARNING and other non-ERROR lines,
    truncates long lines to ``max_length`` characters, and returns ``([], 0)`` if the
    log cannot be read.
    """
    seen: set[str] = set()
    errors: list[str] = []
    more = 0
    try:
        with open(log, encoding="utf-8", errors="replace") as stream:
            for raw in stream:
                line = raw.strip()
                if not line.startswith("ERROR:") or line in seen:
                    continue
                seen.add(line)
                if len(errors) < limit:
                    if len(line) > max_length:
                        line = line[: max_length - 3] + "..."
                    errors.append(line)
                else:
                    more += 1
    except OSError:
        return [], 0
    return errors, more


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
    if len(result.stages) > 1:
        label = f"{HW} FAILED at {bad.stage}"
    else:
        label = f"{bad.stage} FAILED"
    print(f"dutchman: {name}: {label} ({bad.reason})", file=out)
    good = [s.stage for s in result.stages if s.ok]
    if good:
        print(f"  verified before the failure: {', '.join(good)}", file=out)
    _report_route_timing(result, paths, out)
    replay_log = os.path.join(session.cwd, f"replay-{bad.stage}.log")
    print(f"  stage:  {bad.stage}", file=out)
    print(f"  log:    {session.log}", file=out)
    print(f"  script: {session.recipe.path}", file=out)
    errors, more = _log_errors(session.log)
    if errors:
        print("  errors:", file=out)
        for line in errors:
            print(f"    {line}", file=out)
        if more:
            noun = "error" if more == 1 else "errors"
            print(f"    ... and {more} more distinct {noun} in the log", file=out)
    replay = vivado_batch_command(session.argv[0], session.recipe.path, replay_log)
    print(f"  replay: cd {shlex.quote(session.cwd)} && {shlex.join(replay)}", file=out)
    print("  (a replay is diagnostic; rerun the make target to record a result)", file=out)
    out.flush()


CURRENT, MISSING, STALE, RUNNING_STATUS, FAILED_STATUS = (
    "current",
    "missing",
    "stale",
    "running",
    "failed",
)

@dataclass(frozen=True)
class Status:
    stage: str
    status: str  # CURRENT, MISSING, STALE, RUNNING_STATUS or FAILED_STATUS
    reason: str
    run_id: Optional[str] = None  # the latest run, when a record exists

    @property
    def current(self):
        return self.status == CURRENT


def stage_status(paths: VivadoPaths, stage: str, state: dict[str, Result] | None = None) -> Status:
    """Check the requested files and the active run IDs along their local chain."""
    if state is None:
        state = load_build_state(paths.root)
    if stage not in state:
        return Status(stage, MISSING, f"{stage} has no recorded result")

    result = state[stage]
    run_id = result.run_id
    if result.state == RUNNING:
        return Status(
            stage, RUNNING_STATUS, f"{stage} run {run_id} is running or was interrupted", run_id
        )
    if result.state == FAILED:
        return Status(stage, FAILED_STATUS, f"the last {stage} run {run_id} failed", run_id)

    current = stage
    while state[current].upstream is not None:
        predecessor = previous_stage(paths.project, current)
        if predecessor is None:
            break
        previous = state.get(predecessor)
        if not previous or previous.state != SUCCESS:
            return Status(stage, STALE, f"{predecessor} has no current result", run_id)
        if state[current].upstream != {predecessor: previous.run_id}:
            reason = f"{current} needs the current {predecessor} run"
            if predecessor in state[current].upstream:
                reason = (
                    f"{predecessor} run {state[current].upstream[predecessor]} has since been rerun"
                )
            return Status(stage, STALE, reason, run_id)
        current = predecessor

    problem = _outputs_problem(paths, stage, result.outputs)
    if problem:
        return Status(stage, STALE, f"{stage} run {run_id}: {problem}", run_id)
    return Status(stage, CURRENT, f"{stage} run {run_id} succeeded", run_id)


def _outputs_problem(paths, stage, recorded):
    wanted = required_products(paths, stage)
    if set(recorded) != {kind for kind, _ in wanted}:
        return "its recorded products no longer match the stage's required products"
    for kind, path in wanted:
        try:
            st = os.lstat(path)
        except OSError:
            return f"{path} is missing"
        if not stat.S_ISREG(st.st_mode):
            return f"{path} is not a regular file"
        if not st.st_size:
            return f"{path} is empty"
        # Vivado rewrites the project database when it opens the project.
        if kind != "project" and st.st_size != recorded[kind]:
            return f"{path} changed since the run recorded it"
    return None
