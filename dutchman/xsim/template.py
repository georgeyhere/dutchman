"""Standalone Vivado XSim simulation recipe.

Project settings and the entry point follow the functions so this file can be
inspected or executed directly with Python 3.
"""

import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

HEADER_EXTENSIONS = {".svh", ".vh"}
VHDL_EXTENSIONS = {".vhd", ".vhdl"}
VERILOG_EXTENSIONS = {".v"}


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
        output = (
            exc.stdout
            if isinstance(exc.stdout, str)
            else (exc.stdout.decode("utf-8", errors="replace") if exc.stdout else "")
        )
        output += f"\nDUTCHMAN: FAIL timeout after {timeout_s}s\n"
        log_path.write_text(output, encoding="utf-8")
        return -1, output, f"timeout after {timeout_s}s"
    log_path.write_text(proc.stdout, encoding="utf-8")
    return proc.returncode, proc.stdout, None


def _compile_sources(entry: dict) -> list[str]:
    """Exclude header files (.svh/.vh) that are pulled in via -i include paths."""
    out = []
    for path in (*entry["rtl"], *entry["testbench"]):
        if Path(path).suffix.lower() not in HEADER_EXTENSIONS and path not in out:
            out.append(path)
    return out


def compile_xsim(entry: dict, work_dir: Path, log_path: Path):
    """Compile Verilog/SystemVerilog/VHDL sources and elaborate an XSim snapshot."""
    sources = _compile_sources(entry)
    verilog_files = [p for p in sources if Path(p).suffix.lower() in VERILOG_EXTENSIONS]
    vhdl_files = [p for p in sources if Path(p).suffix.lower() in VHDL_EXTENSIONS]
    sv_files = [
        p
        for p in sources
        if Path(p).suffix.lower() not in (VERILOG_EXTENSIONS | VHDL_EXTENSIONS)
    ]

    work_dir.mkdir(parents=True, exist_ok=True)
    # Remove any previous compiled library so renamed or deleted units cannot linger.
    xsim_dir = work_dir / "xsim.dir"
    if xsim_dir.exists():
        shutil.rmtree(xsim_dir)

    logs = []
    if verilog_files:
        argv = ["xvlog", "-relax", "-nolog"]
        for folder in entry["include"]:
            argv.extend(["-i", folder])
        argv.extend(verilog_files)
        code, text, err = _run_tool(argv, cwd=work_dir, log_path=work_dir / "xvlog_v.log")
        logs.append(text)
        if err or code != 0:
            log_path.write_text("".join(logs), encoding="utf-8")
            return None, err or f"xvlog failed (exit {code})"

    if sv_files:
        argv = ["xvlog", "-sv", "-relax", "-nolog"]
        for folder in entry["include"]:
            argv.extend(["-i", folder])
        argv.extend(sv_files)
        code, text, err = _run_tool(argv, cwd=work_dir, log_path=work_dir / "xvlog_sv.log")
        logs.append(text)
        if err or code != 0:
            log_path.write_text("".join(logs), encoding="utf-8")
            return None, err or f"xvlog failed (exit {code})"

    if vhdl_files:
        argv = ["xvhdl", "-2008", "-relax", "-nolog", *vhdl_files]
        code, text, err = _run_tool(argv, cwd=work_dir, log_path=work_dir / "xvhdl.log")
        logs.append(text)
        if err or code != 0:
            log_path.write_text("".join(logs), encoding="utf-8")
            return None, err or f"xvhdl failed (exit {code})"

    snapshot = f"dutchman_{entry['name']}"
    argv = ["xelab", entry["top"], "-s", snapshot, "-relax", "-mt", "auto", "-nolog"]
    if entry["waves"]:
        argv.extend(["-debug", "typical"])
    code, text, err = _run_tool(argv, cwd=work_dir, log_path=work_dir / "xelab.log")
    logs.append(text)
    log_path.write_text("".join(logs), encoding="utf-8")
    if err or code != 0:
        return None, err or f"xelab failed (exit {code})"
    return snapshot, None


def run_case(
    snapshot: str,
    case: dict,
    work_dir: Path,
    run_dir: Path,
    log_path: Path,
    wave_path: Path,
):
    """Run one testcase against an elaborated XSim snapshot."""
    argv = [
        "xsim",
        snapshot,
        "-onfinish",
        "quit",
        "-onerror",
        "quit",
        "-nolog",
        "-sv_seed",
        str(case["seed"]),
        "-testplusarg",
        f"SEED={case['seed']}",
    ]
    if case["named"]:
        argv.extend(["-testplusarg", f"TEST={case['test']}"])
    if case["waves"]:
        tcl_path = run_dir / "run.tcl"
        tcl_path.write_text("log_wave -recursive *\nrun all\nquit\n", encoding="utf-8")
        argv.extend(["-tclbatch", str(tcl_path), "-wdb", str(wave_path)])
    else:
        argv.append("-runall")
    return _run_tool(argv, cwd=work_dir, log_path=log_path, timeout_s=case["timeout_s"])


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
        snapshot, compile_err = compile_xsim(entry, work_dir, compile_log)

        if compile_err:
            for case in entry["cases"]:
                failed_count += 1
                print(
                    f"FAIL  {entry['name']}/{case['test']}  (xsim, seed {case['seed']})  "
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
            wave_path = run_dir / "waves.wdb"
            code, text, err = run_case(snapshot, case, work_dir, run_dir, log_path, wave_path)

            reason = err
            if reason is None and code != 0:
                reason = f"simulator exited {code}"
            if reason is None:
                reason = check_verdict(text, case)

            if reason is None:
                passed_count += 1
                print(
                    f"PASS  {entry['name']}/{case['test']}  (xsim, seed {case['seed']})",
                    flush=True,
                )
                if case["waves"] and wave_path.is_file():
                    print(f"      waves: {wave_path}", flush=True)
                _emit_result(run_id, entry["name"], case, True)
            else:
                failed_count += 1
                print(
                    f"FAIL  {entry['name']}/{case['test']}  (xsim, seed {case['seed']})  "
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
