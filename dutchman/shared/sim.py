"""Shared simulation paths, selection, recipe rendering and execution."""

import os
import secrets
import shlex
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from pprint import pformat
from typing import Mapping, TextIO

from ..arguments import Arguments
from .build_directory import Workspace, canonical_root, owned_path, remove_owned
from .config import Project, SimSet
from .errors import DutchmanError
from .results import FAILED, RUNNING, SUCCESS, Result, save_build_state

HEADER_EXTENSIONS = {".svh", ".vh"}
VHDL_EXTENSIONS = {".vhd", ".vhdl"}


class SimPaths:
    """Paths for simulation workspaces, per-tool scripts and logs."""

    def __init__(self, build_root: str, project: Project):
        self.root = canonical_root(build_root, project.name)
        self.sim_dir = os.path.join(self.root, "sim")
        self.scripts_dir = os.path.join(self.root, "scripts")
        self.logs_dir = os.path.join(self.root, "logs")

    def script(self, tool: str) -> str:
        return os.path.join(self.scripts_dir, f"sim_{tool}.py")

    def log(self, tool: str) -> str:
        return os.path.join(self.logs_dir, f"sim_{tool}.log")

    def work_dir(self, sim_name: str, tool: str, *, waves: bool = False) -> str:
        folder = f"{tool}_waves" if waves else tool
        return os.path.join(self.sim_dir, sim_name, folder)

    def case_dir(self, sim_name: str, test_name: str, tool: str, seed: int) -> str:
        return os.path.join(self.sim_dir, sim_name, test_name, tool, str(seed))


@dataclass(frozen=True)
class SimOptions:
    sim: str | None = None
    test: str | None = None
    regression: str | None = None
    seed: int = 1
    simulator: str | None = None
    waves: bool = False


@dataclass(frozen=True)
class SelectedCase:
    test: str
    named: bool
    seed: int
    waves: bool
    timeout_s: int
    case_dir: str
    replay: str

    @property
    def state_key_suffix(self) -> str:
        return f":{self.test}" if self.named else ""


@dataclass(frozen=True)
class SelectedSet:
    sim_set: SimSet
    simulator: str
    work_dir: str
    cases: tuple[SelectedCase, ...]


@dataclass(frozen=True)
class SimRecipe:
    tool: str
    path: str
    log: str
    text: str
    config: dict
    sets: tuple[SelectedSet, ...]


def parse_sim_options(args: Arguments) -> SimOptions:
    values = dict(args.sim)
    seed = int(values["SEED"]) if "SEED" in values else 1
    waves_raw = values.get("WAVES", "0").lower()
    waves = waves_raw in ("1", "true")
    return SimOptions(
        sim=values.get("SIM"),
        test=values.get("TEST"),
        regression=values.get("REGRESSION"),
        seed=seed,
        simulator=values.get("SIMULATOR"),
        waves=waves,
    )


def _format_replay(
    args: Arguments,
    project: Project,
    sim_name: str,
    simulator: str,
    test_name: str,
    *,
    named: bool,
    seed: int,
    waves: bool,
) -> str:
    parts = [
        "make",
        "test",
        f"PROJECT={project.name}",
        f"SIM={sim_name}",
        f"SIMULATOR={simulator}",
    ]
    if named:
        parts.append(f"TEST={test_name}")
    parts.append(f"SEED={seed}")
    if waves:
        parts.append("WAVES=1")
    if args.build_root_given:
        parts.append(f"BUILD_DIR={args.build_root}")
    return " ".join(shlex.quote(p) for p in parts)


def select_sets(project: Project, paths: SimPaths, args: Arguments) -> tuple[SelectedSet, ...]:
    """Resolve SIM=, TEST=, REGRESSION=, SEED=, SIMULATOR= and WAVES= into concrete cases."""
    opts = parse_sim_options(args)
    if not project.sims:
        raise DutchmanError(
            f"{project.name}: no simulation sets configured. Add a [sim.<name>] table in dutchman.toml."
        )

    by_name = {s.name: s for s in project.sims}
    if opts.sim:
        if opts.sim not in by_name:
            raise DutchmanError(
                f"{project.name}: unknown simulation set '{opts.sim}'. "
                f"Available: {', '.join(by_name)}."
            )
        chosen_sets = [by_name[opts.sim]]
    elif opts.test:
        matches = [s for s in project.sims if opts.test in s.tests]
        if not matches:
            available = ", ".join(
                f"{s.name} ({', '.join(s.tests) if s.tests else 'default'})" for s in project.sims
            )
            raise DutchmanError(
                f"{project.name}: unknown test '{opts.test}'. Available sets: {available}."
            )
        if len(matches) > 1:
            names = ", ".join(s.name for s in matches)
            raise DutchmanError(
                f"{project.name}: test '{opts.test}' exists in multiple sets ({names}). "
                "Specify SIM=<name>."
            )
        chosen_sets = matches
    else:
        chosen_sets = list(project.sims)

    selected: list[SelectedSet] = []
    for sim_set in chosen_sets:
        simulator = opts.simulator or sim_set.simulator
        reg_map = dict(sim_set.regressions)
        if opts.regression:
            if opts.regression not in reg_map:
                if reg_map:
                    avail = ", ".join(reg_map)
                    raise DutchmanError(
                        f"{project.name}: unknown regression '{opts.regression}' in [sim.{sim_set.name}]. "
                        f"Available: {avail}."
                    )
                raise DutchmanError(
                    f"{project.name}: [sim.{sim_set.name}] defines no regressions."
                )
            case_specs = [(name, True) for name in reg_map[opts.regression]]
        elif opts.test:
            if not sim_set.tests:
                raise DutchmanError(
                    f"{project.name}: [sim.{sim_set.name}] has no named tests; omit TEST= to run it."
                )
            if opts.test not in sim_set.tests:
                raise DutchmanError(
                    f"{project.name}: unknown test '{opts.test}' in [sim.{sim_set.name}]. "
                    f"Available: {', '.join(sim_set.tests)}."
                )
            case_specs = [(opts.test, True)]
        elif sim_set.tests:
            case_specs = [(name, True) for name in sim_set.tests]
        else:
            case_specs = [("default", False)]

        cases = tuple(
            SelectedCase(
                test=test_name,
                named=named,
                seed=opts.seed,
                waves=opts.waves,
                timeout_s=sim_set.timeout_s,
                case_dir=paths.case_dir(sim_set.name, test_name, simulator, opts.seed),
                replay=_format_replay(
                    args,
                    project,
                    sim_set.name,
                    simulator,
                    test_name,
                    named=named,
                    seed=opts.seed,
                    waves=opts.waves,
                ),
            )
            for test_name, named in case_specs
        )
        selected.append(
            SelectedSet(
                sim_set=sim_set,
                simulator=simulator,
                work_dir=paths.work_dir(sim_set.name, simulator, waves=opts.waves),
                cases=cases,
            )
        )
    return tuple(selected)


def group_by_simulator(sets: tuple[SelectedSet, ...]) -> list[tuple[str, tuple[SelectedSet, ...]]]:
    """Group selected sets by simulator, preserving first-seen simulator order."""
    grouped: dict[str, list[SelectedSet]] = {}
    for entry in sets:
        grouped.setdefault(entry.simulator, []).append(entry)
    return [(tool, tuple(items)) for tool, items in grouped.items()]


def build_config(project: Project, sets: tuple[SelectedSet, ...]) -> dict:
    """Serialize one simulator's selected sets into a plain literal config dict."""
    return {
        "project": project.name,
        "sets": [
            {
                "name": entry.sim_set.name,
                "top": entry.sim_set.top,
                "rtl": list(entry.sim_set.rtl),
                "testbench": list(entry.sim_set.testbench),
                "include": list(entry.sim_set.include),
                "waves": any(case.waves for case in entry.cases),
                "work_dir": entry.work_dir,
                "cases": [
                    {
                        "test": case.test,
                        "named": case.named,
                        "seed": case.seed,
                        "waves": case.waves,
                        "timeout_s": case.timeout_s,
                        "case_dir": case.case_dir,
                        "replay": case.replay,
                    }
                    for case in entry.cases
                ],
            }
            for entry in sets
        ],
    }


def render_recipe(
    tool: str,
    template_path: Path,
    paths: SimPaths,
    sets: tuple[SelectedSet, ...],
    config: dict,
) -> SimRecipe:
    """Append plain Python CONFIG literals to one tool's standalone template."""
    source = template_path.read_text(encoding="utf-8")
    source += f"\n\nCONFIG = {pformat(config, sort_dicts=False, width=100)}\n"
    source += '\nif __name__ == "__main__":\n    sys.exit(run(CONFIG))\n'
    return SimRecipe(
        tool=tool,
        path=paths.script(tool),
        log=paths.log(tool),
        text=source,
        config=config,
        sets=sets,
    )


def _case_keys(recipe: SimRecipe) -> list[str]:
    keys = []
    for entry in recipe.sets:
        for case in entry.cases:
            keys.append(f"sim:{entry.sim_set.name}{case.state_key_suffix}")
    return keys


def run_recipe(
    workspace: Workspace,
    recipe: SimRecipe,
    state: dict[str, Result],
    out: TextIO,
    environ: Mapping[str, str] | None = None,
) -> bool:
    """Run one standalone simulator recipe under the caller's workspace lock."""
    run_id = secrets.token_hex(12)
    keys = _case_keys(recipe)

    owned_path(workspace, recipe.log)
    for entry in recipe.sets:
        owned_path(workspace, entry.work_dir)
        for case in entry.cases:
            owned_path(workspace, case.case_dir)

    for key in keys:
        state[key] = Result(RUNNING, run_id, None)
    save_build_state(workspace.root, state)

    print(f"  script: {recipe.path}\n  log:    {recipe.log}", file=out, flush=True)
    verdicts: dict[str, str] = {}
    code = None
    env = dict(os.environ if environ is None else environ)
    env.pop("DISPLAY", None)
    env["DUTCHMAN_RUN_ID"] = run_id

    try:
        os.makedirs(os.path.dirname(recipe.log), exist_ok=True)
        remove_owned(workspace, recipe.log)
        with open(recipe.log, "x", encoding="utf-8") as log:
            try:
                process = subprocess.Popen(
                    [sys.executable, recipe.path],
                    cwd=os.path.dirname(recipe.log),
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
            except OSError as exc:
                raise DutchmanError(f"Could not launch {recipe.tool} recipe: {exc}") from exc

            with process:
                try:
                    prefix = f"DUTCHMAN: {run_id} "
                    for line in process.stdout:
                        log.write(line)
                        if line.startswith(prefix):
                            parts = line[len(prefix) :].strip().split()
                            if len(parts) == 2 and parts[1] in ("PASS", "FAIL"):
                                verdicts[parts[0]] = parts[1]
                                continue
                        out.write(line)
                        out.flush()
                    code = process.wait()
                except BaseException:
                    process.kill()
                    raise
    finally:
        for key in keys:
            passed = verdicts.get(key) == "PASS"
            state[key] = Result(SUCCESS if passed else FAILED, run_id, None)
        save_build_state(workspace.root, state)

    return code == 0 and all(verdicts.get(k) == "PASS" for k in keys)
