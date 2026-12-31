"""Standalone Verilator simulation recipe.

Project settings and the entry point follow the functions so this file can be
inspected or executed directly with Python 3.
"""

import os
import secrets
import subprocess
import sys
from pathlib import Path

HEADER_EXTENSIONS = {".svh", ".vh"}


def _run_tool(argv: list[str], *, cwd: Path, log_path: Path, timeout_s: int | None = None):
    """Run one tool process, capturing combined stdout/stderr to log_path."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.pop("DISPLAY", None)
    try:
        proc = subprocess.run(
            argv,
            cwd=str(cwd),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
        )
    except FileNotFoundError:
        msg = f"Executable not found: {argv[0]}. Put it on PATH.\n"
        log_path.write_text(msg, encoding="utf-8")
        return -1, msg, f"{argv[0]} not found on PATH"
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout if isinstance(exc.stdout, str) else (
            exc.stdout.decode("utf-8", errors="replace") if exc.stdout else ""
        )
        output += f"\nDUTCHMAN: FAIL timeout after {timeout_s}s\n"
        log_path.write_text(output, encoding="utf-8")
        return -1, output, f"timeout after {timeout_s}s"
    log_path.write_text(proc.stdout, encoding="utf-8")
    return proc.returncode, proc.stdout, None


def _compile_sources(entry: dict) -> list[str]:
    """Exclude header files (.svh/.vh) that are pulled in via -I include paths."""
    out = []
    for path in (*entry["rtl"], *entry["testbench"]):
        if Path(path).suffix.lower() not in HEADER_EXTENSIONS and path not in out:
            out.append(path)
    return out


def compile_verilator(entry: dict, work_dir: Path, log_path: Path):
    obj_dir = work_dir / "obj_dir"
    work_dir.mkdir(parents=True, exist_ok=True)
    argv = [
        "verilator",
        "--binary",
        "--timing",
        "--assert",
        "-j",
        "0",
        "-Mdir",
        str(obj_dir),
        "--top-module",
        entry["top"],
    ]
    if entry["waves"]:
        argv.extend(["--trace-fst", "--trace-structs"])
    for folder in entry["include"]:
        argv.append(f"-I{folder}")
    argv.extend(_compile_sources(entry))

    code, _, err = _run_tool(argv, cwd=work_dir, log_path=log_path)
    if err:
        return None, err
    if code != 0:
        return None, f"verilator compile failed (exit {code})"
    binary = obj_dir / f"V{entry['top']}"
    if not binary.is_file():
        return None, f"missing Verilator executable {binary}"
    return str(binary), None


def run_case(binary: str, case: dict, run_dir: Path, log_path: Path, wave_path: Path):
    argv = [binary, f"+verilator+seed+{case['seed']}", f"+SEED={case['seed']}"]
    if case["named"]:
        argv.append(f"+TEST={case['test']}")
    if case["waves"]:
        argv.append(f"+WAVES={wave_path}")
    return _run_tool(argv, cwd=run_dir, log_path=log_path, timeout_s=case["timeout_s"])


def check_verdict(text: str, case: dict) -> str | None:
    """Return None on an explicit clean pass, otherwise a short failure reason."""
    expected = f"DUTCHMAN: PASS {case['test']}" if case["named"] else "DUTCHMAN: PASS"
    passed = False
    for raw in text.splitlines():
        line = raw.strip()
        if "DUTCHMAN: FAIL" in line:
            return line
        if line.startswith(("Fatal:", "FATAL:", "Error:", "ERROR:", "Failure:", "FAILURE:")):
            return line
        if line == expected or line.startswith(expected + " "):
            passed = True
    if not passed:
        return f"missing pass verdict '{expected}'"
    return None


def _emit_result(run_id: str, entry_name: str, case: dict, passed: bool) -> None:
    key = f"sim:{entry_name}:{case['test']}" if case["named"] else f"sim:{entry_name}"
    verdict = "PASS" if passed else "FAIL"
    print(f"DUTCHMAN: {run_id} {key} {verdict}", flush=True)


def run(config: dict) -> int:
    run_id = os.environ.get("DUTCHMAN_RUN_ID") or secrets.token_hex(6)
    passed_count = 0
    failed_count = 0

    for entry in config["sets"]:
        work_dir = Path(entry["work_dir"])
        compile_log = work_dir / f"compile-{run_id}.log"
        binary, compile_err = compile_verilator(entry, work_dir, compile_log)

        if compile_err:
            for case in entry["cases"]:
                failed_count += 1
                print(
                    f"FAIL  {entry['name']}/{case['test']}  (verilator, seed {case['seed']})  "
                    f"{compile_err}",
                    flush=True,
                )
                print(f"      {compile_log}", flush=True)
                print(f"      Replay with {case['replay']}", flush=True)
                _emit_result(run_id, entry["name"], case, False)
            continue

        for case in entry["cases"]:
            run_dir = Path(case["case_dir"]) / f"run-{run_id}"
            run_dir.mkdir(parents=True, exist_ok=True)
            log_path = run_dir / "run.log"
            wave_path = run_dir / "waves.fst"
            code, text, err = run_case(binary, case, run_dir, log_path, wave_path)

            reason = err
            if reason is None and code != 0:
                reason = f"simulator exited {code}"
            if reason is None:
                reason = check_verdict(text, case)

            if reason is None:
                passed_count += 1
                print(
                    f"PASS  {entry['name']}/{case['test']}  (verilator, seed {case['seed']})",
                    flush=True,
                )
                if case["waves"] and wave_path.is_file():
                    print(f"      waves: {wave_path}", flush=True)
                _emit_result(run_id, entry["name"], case, True)
            else:
                failed_count += 1
                print(
                    f"FAIL  {entry['name']}/{case['test']}  (verilator, seed {case['seed']})  "
                    f"{reason}",
                    flush=True,
                )
                print(f"      {log_path}", flush=True)
                if case["waves"] and wave_path.is_file():
                    print(f"      waves: {wave_path}", flush=True)
                print(f"      Replay with {case['replay']}", flush=True)
                _emit_result(run_id, entry["name"], case, False)

    print(f"{passed_count} passed, {failed_count} failed", flush=True)
    return 0 if failed_count == 0 else 1
