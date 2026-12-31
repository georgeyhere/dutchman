"""Select simulation cases and render one standalone Python simulation recipe."""

import shlex
from dataclasses import dataclass
from pathlib import Path
from pprint import pformat

from ..arguments import Arguments
from ..shared.config import Project, SimSet
from ..shared.errors import DutchmanError
from .paths import SimPaths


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
class Recipe:
    path: str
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


def generate(project: Project, paths: SimPaths, args: Arguments) -> Recipe:
    """Render a standalone executable simulation script for the selected cases."""
    sets = select_sets(project, paths, args)
    config = {
        "project": project.name,
        "sets": [
            {
                "name": entry.sim_set.name,
                "simulator": entry.simulator,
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
    source = Path(__file__).with_name("template.py").read_text(encoding="utf-8")
    source += f"\n\nCONFIG = {pformat(config, sort_dicts=False, width=100)}\n"
    source += '\nif __name__ == "__main__":\n    sys.exit(run(CONFIG))\n'
    return Recipe(paths.script, source, config, sets)
