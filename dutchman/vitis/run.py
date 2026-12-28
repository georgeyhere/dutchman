"""Execute a generated recipe once and record verified Vitis products."""

import os
import secrets
import subprocess
from typing import Mapping, TextIO

from ..shared.build_directory import Workspace, owned_path, remove_owned
from ..shared.errors import DutchmanError
from ..shared.results import FAILED, RUNNING, SUCCESS, Result, save_build_state
from .generate import Recipe
from .paths import VitisPaths
from .template import valid_product


def vitis_batch_command(script: str) -> list[str]:
    return ["vitis", "-s", script]


def _invoke_vitis(paths, products, run_id, complete, out, environ) -> int:
    """Stream the log and keep completed operations even if a later app fails."""
    stages = iter(products)
    stage = next(stages)
    env = dict(os.environ if environ is None else environ)
    env.pop("DISPLAY", None)
    env["DUTCHMAN_RUN_ID"] = run_id
    with open(paths.log, "x", encoding="utf-8") as log:
        try:
            process = subprocess.Popen(
                vitis_batch_command(paths.script),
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
            raise DutchmanError(f"Could not launch Vitis: {exc}. Put vitis on PATH.") from exc

        with process:
            try:
                for line in process.stdout:
                    log.write(line)
                    out.write(line)
                    out.flush()
                    if stage and line.strip() == f"DUTCHMAN: {run_id} {stage} complete":
                        complete.append(stage)
                        stage = next(stages, None)
                return process.wait()
            except BaseException:
                process.kill()
                raise


def run(
    paths: VitisPaths,
    workspace: Workspace,
    recipe: Recipe,
    state: dict[str, Result],
    out: TextIO,
    environ: Mapping[str, str] | None = None,
) -> bool:
    """Run Vitis under the caller's lock, preserving earlier successful applications."""
    run_id = secrets.token_hex(12)
    products = {"platform": {"xpfm": paths.xpfm, "bsp": paths.bsp}}
    for name in recipe.config["apps"]:
        products[f"app:{name}"] = {"elf": paths.elf(name)}

    owned_path(workspace, paths.log)
    for files in products.values():
        for path in files.values():
            owned_path(workspace, path)

    # Keep unrelated app results only for the same shared platform.
    platform = state.get("platform")
    reuse = platform and platform.state == SUCCESS and recipe.reuse_platform()
    if not reuse:
        for key in list(state):
            if key.startswith("app:"):
                del state[key]
        state["platform"] = Result(RUNNING, run_id, None)
    for stage in products:
        if stage != "platform":
            state[stage] = Result(RUNNING, run_id, {"platform": state["platform"].run_id})
    save_build_state(workspace.root, state)

    print(f"  script: {recipe.path}\n  log:    {paths.log}", file=out, flush=True)
    complete = []
    code = None
    try:
        os.makedirs(os.path.dirname(paths.log), exist_ok=True)
        remove_owned(workspace, paths.log)
        code = _invoke_vitis(paths, products, run_id, complete, out, environ)
    finally:
        verified = True
        for stage, files in products.items():
            if stage == "platform" and reuse and stage not in complete:
                verified = False
                continue
            previous = state[stage]
            verified = (
                verified and stage in complete and all(valid_product(p) for p in files.values())
            )
            if code != 0 and len(complete) == len(products) and stage == complete[-1]:
                verified = False
            sizes = {key: os.path.getsize(p) for key, p in files.items()} if verified else {}
            state[stage] = Result(
                SUCCESS if verified else FAILED, previous.run_id, previous.upstream, sizes
            )
        save_build_state(workspace.root, state)

    if code != 0 or not verified:
        print(
            f"Vitis FAILED (exit {code}). Check {paths.log} for missing products or errors.",
            file=out,
        )
        return False
    print(f"Verified {', '.join(products)}", file=out)
    return True
