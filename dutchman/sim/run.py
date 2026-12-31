"""Execute a generated simulation recipe and record per-case verdicts."""

import os
import secrets
import subprocess
import sys
from typing import Mapping, TextIO

from ..shared.build_directory import Workspace, owned_path, remove_owned
from ..shared.errors import DutchmanError
from ..shared.results import FAILED, RUNNING, SUCCESS, Result, save_build_state
from .generate import Recipe
from .paths import SimPaths


def _case_keys(recipe: Recipe) -> list[str]:
    keys = []
    for entry in recipe.sets:
        for case in entry.cases:
            keys.append(f"sim:{entry.sim_set.name}{case.state_key_suffix}")
    return keys


def run(
    paths: SimPaths,
    workspace: Workspace,
    recipe: Recipe,
    state: dict[str, Result],
    out: TextIO,
    environ: Mapping[str, str] | None = None,
) -> bool:
    """Run the standalone simulation recipe under the caller's workspace lock."""
    run_id = secrets.token_hex(12)
    keys = _case_keys(recipe)

    owned_path(workspace, paths.log)
    for entry in recipe.sets:
        owned_path(workspace, entry.work_dir)
        for case in entry.cases:
            owned_path(workspace, case.case_dir)

    for key in keys:
        state[key] = Result(RUNNING, run_id, None)
    save_build_state(workspace.root, state)

    print(f"  script: {recipe.path}\n  log:    {paths.log}", file=out, flush=True)
    verdicts: dict[str, str] = {}
    code = None
    env = dict(os.environ if environ is None else environ)
    env.pop("DISPLAY", None)
    env["DUTCHMAN_RUN_ID"] = run_id

    try:
        os.makedirs(os.path.dirname(paths.log), exist_ok=True)
        remove_owned(workspace, paths.log)
        with open(paths.log, "x", encoding="utf-8") as log:
            try:
                process = subprocess.Popen(
                    [sys.executable, paths.script],
                    cwd=os.path.dirname(paths.log),
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
            except OSError as exc:
                raise DutchmanError(f"Could not launch simulation recipe: {exc}") from exc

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
