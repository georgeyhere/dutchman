"""Project config: read one dutchman.toml, validate it, and resolve its paths.

The config is plain data. Every problem found is collected and reported
together, before any tool starts. Relative paths are relative to the folder
that holds the dutchman.toml.
"""

import difflib
import glob
import os
import re
import shlex
from dataclasses import dataclass, field
from typing import Collection, Iterable, Dict, Optional, Tuple

from .errors import ConfigError

try:
    import tomllib as _toml
except ModuleNotFoundError:  # Python 3.10
    try:
        import tomli as _toml
    except ModuleNotFoundError as exc:
        raise SystemExit(
            "Dutchman needs Python 3.11+, or the 'tomli' package on Python 3.10."
        ) from exc

CONFIG_NAME = "dutchman.toml"
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")

# Implementation steps that run from a checkpoint, in flow order.
CHECKPOINT_STEPS = ("opt", "place", "phys_opt", "route")

# Both legacy values are accepted. Each build runs a single batch script.
HW_SESSIONS = ("single", "per_stage")

# synth_design arguments settable on a project synthesis run. Each maps to the
# run property STEPS.SYNTH_DESIGN.ARGS.<NAME>, using Vivado's own names.
SYNTH_ARGS = {
    "directive": "DIRECTIVE",
    "flatten_hierarchy": "FLATTEN_HIERARCHY",
    "gated_clock_conversion": "GATED_CLOCK_CONVERSION",
    "bufg": "BUFG",
    "fanout_limit": "FANOUT_LIMIT",
    "retiming": "RETIMING",
    "fsm_extraction": "FSM_EXTRACTION",
    "keep_equivalent_registers": "KEEP_EQUIVALENT_REGISTERS",
    "resource_sharing": "RESOURCE_SHARING",
    "control_set_opt_threshold": "CONTROL_SET_OPT_THRESHOLD",
    "no_lc": "NO_LC",
    "no_srlextract": "NO_SRLEXTRACT",
    "shreg_min_size": "SHREG_MIN_SIZE",
    "max_bram": "MAX_BRAM",
    "max_uram": "MAX_URAM",
    "max_dsp": "MAX_DSP",
    "max_bram_cascade_height": "MAX_BRAM_CASCADE_HEIGHT",
    "max_uram_cascade_height": "MAX_URAM_CASCADE_HEIGHT",
    "cascade_dsp": "CASCADE_DSP",
    "assert": "ASSERT",
    "more_options": "MORE OPTIONS",
}

# Phase 1 keys that no longer mean anything. They fail with migration guidance
# so an old manifest cannot silently select or clean a different scope.
_ATTEMPTS_GONE = (
    "is obsolete: each build root now keeps one active result per stage, so named "
    "attempts no longer exist. Remove it. To keep a second set of results, use a separate "
    "build root (BUILD_DIR=build/<name>); to start from a legacy checkpoint, "
    "supply it on one stage with DCP=<file>. Start with a fresh build root.")
_QUALITY_GONE = (
    "is obsolete: Dutchman no longer has a timing gate, thresholds, or waivers. "
    "Remove [quality] (and require_timing_met). Route WNS/WHS are always reported "
    "and negative slack alone does not stop write_bitstream; Vivado still enforces "
    "fatal DRCs.")
OBSOLETE_KEYS = {"attempts": _ATTEMPTS_GONE, "attempt": _ATTEMPTS_GONE, "quality": _QUALITY_GONE}
OBSOLETE_BUILD_KEYS = {"attempt": _ATTEMPTS_GONE, "attempts": _ATTEMPTS_GONE}

HDL_EXTENSIONS = {".v": "verilog", ".sv": "systemverilog", ".vh": "verilog header",
                  ".svh": "systemverilog header", ".vhd": "vhdl", ".vhdl": "vhdl"}
SIMULATORS = ("verilator", "xsim")


@dataclass(frozen=True)
class Hooks:
    pre: Tuple[str, ...] = ()
    post: Tuple[str, ...] = ()


@dataclass(frozen=True)
class BlockDesign:
    script: str
    # "exported": a write_bd_tcl script whose nonzero integer result means failure.
    # "authored": a hand-written script; its result is ignored.
    format: str = "exported"


@dataclass(frozen=True)
class Step:
    directive: Optional[str] = None
    hooks: Hooks = Hooks()
    enabled: bool = True
    args: Tuple[Tuple[str, object], ...] = ()  # synth only: (PROPERTY_NAME, value)


@dataclass(frozen=True)
class App:
    name: str
    sources: Tuple[str, ...]
    include: Tuple[str, ...] = ()
    cflags: Tuple[str, ...] = ()


@dataclass(frozen=True)
class Platform:
    cpu: Optional[str] = None
    os: str = "standalone"
    bsp: Tuple[Tuple[str, object], ...] = ()


@dataclass(frozen=True)
class SimSet:
    name: str
    simulator: str
    top: str
    rtl: Tuple[str, ...]
    testbench: Tuple[str, ...]
    include: Tuple[str, ...] = ()
    tests: Tuple[str, ...] = ()
    regressions: Tuple[Tuple[str, Tuple[str, ...]], ...] = ()
    timeout_s: int = 60
    filelists: Tuple[str, ...] = ()


@dataclass(frozen=True)
class Project:
    name: str
    config_path: str           # absolute path of the dutchman.toml
    root: str                  # absolute folder holding the dutchman.toml
    description: str
    vivado_version: str
    vitis_version: Optional[str]
    part: str
    board_part: Optional[str]
    board_repos: Tuple[str, ...]
    ip_repos: Tuple[str, ...]
    top: str
    rtl: Tuple[str, ...]
    constraints: Tuple[str, ...]
    ip: Tuple[str, ...]
    block_designs: Tuple[BlockDesign, ...]
    jobs: int
    steps: Dict[str, Step] = field(hash=False)
    platform: Optional[Platform] = None
    apps: Tuple[App, ...] = ()
    hw_session: str = "single"
    rtl_include: Tuple[str, ...] = ()
    filelists: Tuple[str, ...] = ()
    sims: Tuple[SimSet, ...] = ()

    def step(self, name: str) -> Step:
        return self.steps[name]


class _Table:
    """Reads one TOML table, recording problems instead of stopping at the first."""

    def __init__(self, data, label, problems):
        self.data = data if isinstance(data, dict) else {}
        self.label = label
        self.problems = problems
        self.used = set()
        if data is not None and not isinstance(data, dict):
            self.problem(None, "must be a table")

    def where(self, key):
        if key is None:
            return f"[{self.label}]" if self.label else "top level"
        return f"[{self.label}] {key}" if self.label else key

    def problem(self, key, message):
        self.problems.append(f"{self.where(key)}: {message}")

    def has(self, key):
        return key in self.data

    def get(self, key, kind, default=None, required=False):
        self.used.add(key)
        if key not in self.data:
            if required:
                self.problem(key, "is required")
            return default
        value = self.data[key]
        ok = isinstance(value, kind) and not (kind is int and isinstance(value, bool))
        if not ok:
            names = kind.__name__ if isinstance(kind, type) else "/".join(k.__name__ for k in kind)
            self.problem(key, f"must be {_kind_name(names)}, got {_describe(value)}")
            return default
        return value

    def string(self, key, default=None, required=False):
        value = self.get(key, str, default, required)
        if isinstance(value, str) and not value.strip() and key in self.data:
            self.problem(key, "must not be empty")
            return default
        return value

    def strings(self, key):
        value = self.get(key, list, [])
        out = []
        for i, item in enumerate(value):
            if not isinstance(item, str) or not item:
                self.problem(key, f"item {i + 1} must be a non-empty string, got {_describe(item)}")
            else:
                out.append(item)
        return out

    def table(self, key, label=None):
        self.used.add(key)
        return _Table(self.data.get(key), label or _join(self.label, key), self.problems)

    def finish(self, allowed=None):
        allowed = set(allowed if allowed is not None else self.used)
        for key in self.data:
            if key not in allowed:
                hint = difflib.get_close_matches(key, sorted(allowed), n=1)
                extra = f" (did you mean '{hint[0]}'?)" if hint else ""
                self.problem(key, f"unknown key{extra}")


def _join(label, key):
    return f"{label}.{key}" if label else key


def _kind_name(names):
    return {"str": "a string", "int": "an integer", "bool": "true or false",
            "list": "a list", "dict": "a table"}.get(names, names)


def _describe(value):
    if isinstance(value, bool):
        return "true/false"
    return {str: "a string", int: "an integer", float: "a number", list: "a list",
            dict: "a table"}.get(type(value), type(value).__name__)


def _hooks(step_table, root, validate, *, expand=True):
    hooks = step_table.table("hooks")
    pre = resolve_files(
        hooks, "pre", root, hooks.strings("pre"), {".tcl"}, validate=validate, expand=expand
    )
    post = resolve_files(
        hooks, "post", root, hooks.strings("post"), {".tcl"}, validate=validate, expand=expand
    )
    hooks.finish(["pre", "post"])
    return Hooks(tuple(pre), tuple(post))


def _scalar_ok(value):
    return isinstance(value, (str, int, bool)) and not isinstance(value, float)


def _read_name(top):
    name = top.string("name", required=True)
    if name == "all":
        top.problem("name", "'all' is reserved for project selection")
    elif isinstance(name, str) and not NAME_RE.fullmatch(name):
        top.problem("name", "must start with a letter and use only letters, digits, '_' and '-'")
    return name


def manifest_name(path, data):
    problems = []
    name = _read_name(_Table(data, "", problems))
    if problems:
        raise ConfigError(path, problems)
    return name


def _glob_matches(root, pattern):
    """Expand pattern relative to root without treating glob characters in root as magic."""
    return sorted(
        path
        for match in glob.glob(pattern, root_dir=root, recursive=True)
        if os.path.isfile(path := os.path.normpath(os.path.join(root, match)))
    )


def resolve_files(
    table: "_Table",
    key: str,
    root: str,
    patterns: Iterable[str],
    kinds: Collection[str] | None = None,
    *,
    validate: bool = True,
    expand: bool = True,
) -> list[str]:
    """Normalize paths, expanding and checking globs for active inputs.

    When validate is False and expand is True, existing glob matches are still
    expanded best-effort without failing on missing files or extensions so
    workspace overlap checks see the real consumer files on disk.
    """
    if not expand:
        return [os.path.normpath(os.path.join(root, pattern)) for pattern in patterns]
    out = []
    for pattern in patterns:
        full = os.path.normpath(os.path.join(root, pattern))
        if os.path.isfile(full):
            matches = [full]
        elif glob.has_magic(pattern):
            matches = _glob_matches(root, pattern)
            if not matches and validate:
                table.problem(key, f"'{pattern}' matches no files")
        else:
            matches = []
            if validate:
                table.problem(key, f"file not found: {pattern}")
        if not matches and not validate:
            matches = [full]
        for m in matches:
            if validate and kinds and os.path.splitext(m)[1].lower() not in kinds:
                table.problem(
                    key,
                    f"'{os.path.relpath(m, root)}' has an unsupported extension "
                    f"(expected one of {', '.join(sorted(kinds))})",
                )
            elif m not in out:
                out.append(m)
    return out


def _strip_filelist_comment(line: str) -> str:
    """Remove # and // comments from one .f filelist line."""
    for marker in ("//", "#"):
        idx = line.find(marker)
        if idx != -1:
            line = line[:idx]
    return line.strip()


def _expand_filelist(
    table: "_Table",
    key: str,
    root: str,
    filelist_path: str,
    *,
    validate: bool,
    out_files: list[str],
    out_includes: list[str],
    out_filelists: list[str],
    stack: tuple[str, ...],
) -> None:
    real = os.path.realpath(filelist_path)
    rel = os.path.relpath(filelist_path, root)
    if real in stack:
        if validate:
            table.problem(key, f"filelist cycle involving '{rel}'")
        return
    if filelist_path not in out_filelists:
        out_filelists.append(filelist_path)
    try:
        with open(filelist_path, encoding="utf-8") as stream:
            lines = stream.readlines()
    except UnicodeDecodeError:
        if validate:
            table.problem(key, f"filelist '{rel}' must be UTF-8")
        return
    except OSError as exc:
        if validate:
            table.problem(key, f"cannot read filelist '{rel}': {exc.strerror}")
        return

    base = os.path.dirname(filelist_path)
    next_stack = stack + (real,)
    for lineno, raw in enumerate(lines, 1):
        cleaned = _strip_filelist_comment(raw)
        if not cleaned:
            continue
        try:
            tokens = shlex.split(cleaned)
        except ValueError as exc:
            if validate:
                table.problem(key, f"filelist '{rel}' line {lineno}: {exc}")
            continue
        idx = 0
        while idx < len(tokens):
            tok = tokens[idx]
            idx += 1
            if tok.startswith("+incdir+"):
                dirs = [part for part in tok[len("+incdir+"):].split("+") if part]
                if not dirs:
                    if validate:
                        table.problem(key, f"filelist '{rel}' line {lineno}: empty +incdir+ entry")
                    continue
                for entry in dirs:
                    full = os.path.normpath(os.path.join(base, entry))
                    if validate and not os.path.isdir(full):
                        table.problem(
                            key,
                            f"filelist '{rel}' line {lineno}: include folder not found: {entry}",
                        )
                    elif full not in out_includes:
                        out_includes.append(full)
            elif tok in ("-f", "-F"):
                if idx >= len(tokens):
                    if validate:
                        table.problem(key, f"filelist '{rel}' line {lineno}: '{tok}' requires a path")
                    continue
                nested = tokens[idx]
                idx += 1
                full = os.path.normpath(os.path.join(base, nested))
                if not os.path.isfile(full):
                    if validate:
                        table.problem(
                            key, f"filelist '{rel}' line {lineno}: filelist not found: {nested}"
                        )
                    elif full not in out_filelists:
                        out_filelists.append(full)
                else:
                    _expand_filelist(
                        table,
                        key,
                        root,
                        full,
                        validate=validate,
                        out_files=out_files,
                        out_includes=out_includes,
                        out_filelists=out_filelists,
                        stack=next_stack,
                    )
            elif tok.startswith(("-", "+")):
                if validate:
                    table.problem(
                        key, f"filelist '{rel}' line {lineno}: unsupported filelist option '{tok}'"
                    )
            else:
                _resolve_hdl_entry(
                    table,
                    key,
                    root,
                    base,
                    tok,
                    validate=validate,
                    out_files=out_files,
                    out_includes=out_includes,
                    out_filelists=out_filelists,
                    stack=next_stack,
                    origin=f"filelist '{rel}' line {lineno}: ",
                )


def _resolve_hdl_entry(
    table: "_Table",
    key: str,
    root: str,
    base: str,
    pattern: str,
    *,
    validate: bool,
    out_files: list[str],
    out_includes: list[str],
    out_filelists: list[str],
    stack: tuple[str, ...],
    origin: str = "",
) -> None:
    full = os.path.normpath(os.path.join(base, pattern))
    if os.path.isfile(full):
        matches = [full]
    elif glob.has_magic(pattern):
        matches = _glob_matches(base, pattern)
        if not matches and validate:
            table.problem(key, f"{origin}'{pattern}' matches no files")
    else:
        matches = []
        if validate:
            table.problem(key, f"{origin}file not found: {pattern}")
    if not matches and not validate:
        if pattern.lower().endswith(".f"):
            if full not in out_filelists:
                out_filelists.append(full)
        elif full not in out_files:
            out_files.append(full)
        return
    for m in matches:
        ext = os.path.splitext(m)[1].lower()
        if ext == ".f":
            _expand_filelist(
                table,
                key,
                root,
                m,
                validate=validate,
                out_files=out_files,
                out_includes=out_includes,
                out_filelists=out_filelists,
                stack=stack,
            )
        elif validate and ext not in HDL_EXTENSIONS:
            table.problem(
                key,
                f"{origin}'{os.path.relpath(m, root)}' has an unsupported extension "
                f"(expected one of {', '.join(sorted((*HDL_EXTENSIONS, '.f')))})",
            )
        elif m not in out_files:
            out_files.append(m)


def resolve_hdl_files(
    table: "_Table",
    key: str,
    root: str,
    patterns: Iterable[str],
    *,
    validate: bool = True,
    expand: bool = True,
) -> tuple[list[str], list[str], list[str]]:
    """Resolve HDL files, globs and .f filelists, returning (files, include_dirs, filelists)."""
    if not expand:
        files = []
        filelists = []
        for pattern in patterns:
            full = os.path.normpath(os.path.join(root, pattern))
            if pattern.lower().endswith(".f"):
                filelists.append(full)
            else:
                files.append(full)
        return files, [], filelists
    files: list[str] = []
    includes: list[str] = []
    filelists: list[str] = []
    for pattern in patterns:
        _resolve_hdl_entry(
            table,
            key,
            root,
            root,
            pattern,
            validate=validate,
            out_files=files,
            out_includes=includes,
            out_filelists=filelists,
            stack=(),
        )
    return files, includes, filelists


def resolve_dirs(
    table: "_Table", key: str, root: str, paths: Iterable[str], *, validate: bool = True
) -> list[str]:
    """Resolve declared directories and report missing ones for active inputs."""
    out = []
    for p in paths:
        full = os.path.normpath(os.path.join(root, p))
        if validate and not os.path.isdir(full):
            table.problem(key, f"folder not found: {p}")
        else:
            out.append(full)
    return out


def read_manifest(path: str) -> dict:
    """Read a TOML file and return its table, raising ConfigError on bad syntax."""
    try:
        with open(path, "rb") as f:
            return _toml.load(f)
    except _toml.TOMLDecodeError as exc:
        raise ConfigError(path, [f"invalid TOML: {exc}"]) from None
    except UnicodeDecodeError:
        raise ConfigError(path, ["manifest must be UTF-8"]) from None
    except OSError as exc:
        raise ConfigError(path, [f"cannot read file: {exc.strerror}"]) from None


def load_project(path: str, *, operation: str | None = None) -> Project:
    """Validate a project's schema and the inputs required by the operation.

    With no operation, check all declared inputs.
    Scoped results carry unresolved declarations for inactive stages; generate
    and execute only the stages covered by the operation.
    """
    path = os.path.abspath(path)
    return _parse_project(path, read_manifest(path), operation)


def load_config(path: str, data: dict) -> Project:
    """Expand all declared paths for workspace protection before choosing stages."""
    return _parse_project(path, data, "config")


def validate_manifest_schema(path, data):
    """Check structure and unknown keys without consulting input paths."""
    _parse_project(path, data, "discovery")


def _read_sources(src, root, *, validate_inputs, validate_rtl=None, require_top=None, expand=True):
    if require_top is None:
        require_top = validate_inputs
    if validate_rtl is None:
        validate_rtl = validate_inputs
    top_name = src.string("top", required=require_top)
    rtl, rtl_include, filelists = resolve_hdl_files(
        src,
        "rtl",
        root,
        src.strings("rtl"),
        validate=validate_rtl,
        expand=expand,
    )
    constraints = resolve_files(
        src,
        "constraints",
        root,
        src.strings("constraints"),
        {".xdc", ".tcl"},
        validate=validate_inputs,
        expand=expand,
    )
    ip = resolve_files(
        src,
        "ip",
        root,
        src.strings("ip"),
        {".xci", ".xcix", ".tcl"},
        validate=validate_inputs,
        expand=expand,
    )
    bds = []
    for i, entry in enumerate(src.get("block_designs", list, [])):
        if isinstance(entry, str):
            entry = {"script": entry}
        if not isinstance(entry, dict):
            src.problem("block_designs", f"item {i + 1} must be a path or a table")
            continue
        bd = _Table(entry, f"sources.block_designs.{i + 1}", src.problems)
        script = bd.string("script", required=True)
        fmt = bd.string("format", "exported")
        if fmt not in ("exported", "authored"):
            bd.problem("format", "must be 'exported' or 'authored'")
        bd.finish()
        if script:
            found = resolve_files(
                bd, "script", root, [script], {".tcl"}, validate=validate_inputs, expand=expand
            )
            if len(found) == 1:
                bds.append(BlockDesign(found[0], fmt))
            elif len(found) > 1:
                bd.problem("script", "must name exactly one file, not a pattern")
    if validate_inputs and not (rtl or bds or ip) and src.has("top"):
        src.problem(None, "declares no rtl, ip or block_designs")
    src.finish()
    return top_name, rtl, rtl_include, filelists, constraints, ip, bds


def _read_steps(top, root, *, stages, full, expand=True):
    steps = {}

    # Project setup
    project_table = top.table("project")
    hooks = _hooks(project_table, root, "project" in stages, expand=expand)
    project_table.finish(["hooks"])
    steps["project"] = Step(hooks=hooks)

    # Synthesis
    synth = top.table("synth")
    args = []
    for key in list(synth.data):
        if key in SYNTH_ARGS:
            synth.used.add(key)
            value = synth.data[key]
            if not _scalar_ok(value):
                synth.problem(
                    key, f"must be a string, integer or true/false, got {_describe(value)}"
                )
            else:
                args.append((SYNTH_ARGS[key], value))
    hooks = _hooks(synth, root, "synth" in stages, expand=expand)
    synth.finish(list(SYNTH_ARGS) + ["hooks"])
    directive = dict(args).get("DIRECTIVE")
    steps["synth"] = Step(directive=directive, hooks=hooks, args=tuple(sorted(args)))

    # Implementation
    for step_name in CHECKPOINT_STEPS:
        t = top.table(step_name)
        directive = t.string("directive")
        enabled = t.get("enabled", bool, step_name != "phys_opt")
        if step_name != "phys_opt" and t.has("enabled"):
            t.problem("enabled", f"is only allowed for phys_opt; {step_name} always runs")
            enabled = True
        hooks = _hooks(
            t, root, full or (enabled and step_name in stages), expand=expand
        )
        t.finish(["directive", "hooks"] + (["enabled"] if step_name == "phys_opt" else []))
        if not full and step_name in stages and not enabled:
            t.problem("enabled", f"stage '{step_name}' is disabled in the config")
        steps[step_name] = Step(directive=directive, hooks=hooks, enabled=enabled)

    # Bitstream generation
    bit = top.table("bitstream")
    hooks = _hooks(
        bit, root, "bitstream" in stages, expand=expand
    )
    bit.finish(["hooks"])
    steps["bitstream"] = Step(hooks=hooks)

    return steps


def _read_platform(top, *, require_cpu):
    if not top.has("platform"):
        return None
    pt = top.table("platform")
    cpu = pt.string("cpu", required=require_cpu)
    if cpu and not NAME_RE.fullmatch(cpu):
        pt.problem("cpu", "must be a processor name")
    os_name = pt.string("os", "standalone")
    if pt.has("xsa"):
        pt.used.add("xsa")
        pt.problem("xsa", "is obsolete. Use FLOW=sw XSA=<file> instead.")
    bsp_t = pt.table("bsp")
    bsp = []
    for key, value in bsp_t.data.items():
        bsp_t.used.add(key)
        if not _scalar_ok(value):
            bsp_t.problem(key, f"must be a string, integer or true/false, got {_describe(value)}")
        else:
            bsp.append((key, value))
    pt.finish(["cpu", "os", "bsp"])
    return Platform(cpu=cpu, os=os_name, bsp=tuple(sorted(bsp)))


def _read_apps(apps_t, root, *, software, full, selected, expand=True):
    apps = []
    for app_name in sorted(apps_t.data):
        validate_inputs = software and (not selected or selected == app_name)
        apps_t.used.add(app_name)
        at = apps_t.table(app_name)
        if not NAME_RE.fullmatch(app_name):
            apps_t.problem(app_name, "app names use only letters, digits, '_' and '-'")
        sources = resolve_files(
            at,
            "sources",
            root,
            at.strings("sources"),
            {".c", ".h", ".cpp", ".cc", ".hpp", ".s"},
            validate=validate_inputs,
            expand=expand,
        )
        if validate_inputs and not at.has("sources"):
            at.problem("sources", "is required")
        elif validate_inputs and not full and at.data.get("sources") == []:
            at.problem("sources", "requires at least one source file")
        include = resolve_dirs(
            at, "include", root, at.strings("include"), validate=validate_inputs
        )
        cflags = at.strings("cflags")
        at.finish(["sources", "include", "cflags"])
        apps.append(App(app_name, tuple(sources), tuple(include), tuple(cflags)))
    apps_t.finish()
    return apps


def _read_sims(
    sims_t,
    root,
    default_rtl,
    default_rtl_include,
    default_filelists,
    *,
    sim_active,
    full,
    selected_sim,
    expand=True,
):
    sims = []
    for sim_name in sorted(sims_t.data):
        validate_inputs = full or (sim_active and (not selected_sim or selected_sim == sim_name))
        sims_t.used.add(sim_name)
        st = sims_t.table(sim_name)
        if not NAME_RE.fullmatch(sim_name):
            sims_t.problem(sim_name, "simulation names use only letters, digits, '_' and '-'")
        simulator = st.string("simulator", required=True)
        if simulator and simulator not in SIMULATORS:
            st.problem("simulator", f"must be one of {', '.join(repr(s) for s in SIMULATORS)}")
        top_mod = st.string("top", required=True)
        if st.has("rtl"):
            rtl_files, rtl_inc, rtl_fl = resolve_hdl_files(
                st, "rtl", root, st.strings("rtl"), validate=validate_inputs, expand=expand
            )
        else:
            rtl_files = list(default_rtl)
            rtl_inc = list(default_rtl_include)
            rtl_fl = list(default_filelists)
        tb_files, tb_inc, tb_fl = resolve_hdl_files(
            st, "testbench", root, st.strings("testbench"), validate=validate_inputs, expand=expand
        )
        if validate_inputs and not st.has("testbench"):
            st.problem("testbench", "is required")
        elif validate_inputs and not tb_files:
            st.problem("testbench", "requires at least one testbench file")
        explicit_inc = resolve_dirs(
            st, "include", root, st.strings("include"), validate=validate_inputs
        )
        merged_inc: list[str] = []
        for folder in (*explicit_inc, *rtl_inc, *tb_inc):
            if folder not in merged_inc:
                merged_inc.append(folder)
        for path in (*rtl_files, *tb_files):
            if os.path.splitext(path)[1].lower() in (".svh", ".vh"):
                folder = os.path.dirname(path)
                if folder not in merged_inc:
                    merged_inc.append(folder)

        tests_raw = st.strings("tests")
        tests: list[str] = []
        for case in tests_raw:
            if not NAME_RE.fullmatch(case):
                st.problem("tests", f"test name '{case}' uses only letters, digits, '_' and '-'")
            elif case in tests:
                st.problem("tests", f"duplicate test '{case}'")
            else:
                tests.append(case)

        timeout_s = st.get("timeout_s", int, 60)
        if isinstance(timeout_s, int) and timeout_s < 1:
            st.problem("timeout_s", "must be at least 1")
            timeout_s = 60

        reg_t = st.table("regressions")
        regressions = []
        for reg_name in sorted(reg_t.data):
            reg_t.used.add(reg_name)
            if not NAME_RE.fullmatch(reg_name):
                reg_t.problem(
                    reg_name, "regression names use only letters, digits, '_' and '-'"
                )
            members = reg_t.strings(reg_name)
            if not members:
                reg_t.problem(reg_name, "requires at least one test name")
            else:
                dedup: list[str] = []
                for member in members:
                    if member not in tests:
                        reg_t.problem(
                            reg_name,
                            f"unknown test '{member}' (must be listed in [sim.{sim_name}] tests)",
                        )
                    elif member not in dedup:
                        dedup.append(member)
                regressions.append((reg_name, tuple(dedup)))
        reg_t.finish()

        st.finish(
            ["simulator", "top", "rtl", "testbench", "include", "tests", "timeout_s", "regressions"]
        )
        filelists = tuple(dict.fromkeys((*rtl_fl, *tb_fl)))
        sims.append(
            SimSet(
                name=sim_name,
                simulator=simulator or "",
                top=top_mod or "",
                rtl=tuple(rtl_files),
                testbench=tuple(tb_files),
                include=tuple(merged_inc),
                tests=tuple(tests),
                regressions=tuple(regressions),
                timeout_s=timeout_s,
                filelists=filelists,
            )
        )
    sims_t.finish()
    return sims


def validate_inputs(
    path: str,
    data: dict,
    stages: tuple[str, ...],
    *,
    software: bool = False,
    app: str | None = None,
    sim: bool = False,
    sim_name: str | None = None,
) -> Project:
    """Check the files consumed by the resolved recipe, including saved ranges."""
    if sim:
        return _parse_project(path, data, "test", (), sim_name)
    return _parse_project(path, data, "sw" if software else "recipe", stages, app)


def _parse_project(path, data, operation, stages=(), selected=None):
    root = os.path.dirname(path)
    full = operation is None
    sim_active = operation == "test"
    if full or operation in {"hw", "build", "all", "generate"}:
        stages = ("project", "synth", *CHECKPOINT_STEPS, "bitstream")
        phys_opt = data.get("phys_opt")
        if not full and not (isinstance(phys_opt, dict) and phys_opt.get("enabled")):
            stages = tuple(stage for stage in stages if stage != "phys_opt")
    elif operation in {"project", "synth", *CHECKPOINT_STEPS, "bitstream", "bit"}:
        stages = ("bitstream" if operation == "bit" else operation,)

    project_inputs = "project" in stages
    software = full or operation == "sw" or (operation == "all" and bool(data.get("apps")))
    problems = []
    top = _Table(data, "", problems)

    name = _read_name(top)
    description = top.string("description", "")

    tools = top.table("tools")
    vivado = tools.string("vivado")
    vitis = tools.string("vitis")
    tools.finish()

    device = top.table("device")
    part = device.string("part", required=bool(set(stages) - {"synth"}))
    board_part = device.string("board_part")
    device.finish()

    repos = top.table("repositories")
    board_paths = repos.strings("boards")
    ip_repos = resolve_dirs(repos, "ip", root, repos.strings("ip"), validate=project_inputs)
    repos.finish()

    sim_table_raw = data.get("sim")
    sim_needs_default_rtl = False
    if sim_active and isinstance(sim_table_raw, dict):
        for sname, sdata in sim_table_raw.items():
            if (not selected or selected == sname) and isinstance(sdata, dict) and "rtl" not in sdata:
                sim_needs_default_rtl = True

    expand_existing = operation != "discovery"
    top_name, rtl, rtl_include, filelists, constraints, ip, bds = _read_sources(
        top.table("sources"),
        root,
        validate_inputs=project_inputs,
        validate_rtl=project_inputs or sim_needs_default_rtl,
        require_top=project_inputs or "bitstream" in stages,
        expand=expand_existing,
    )

    uses_boards = bool(board_part or bds)
    check_boards = full or (uses_boards and (project_inputs or "synth" in stages))
    board_repos = resolve_dirs(repos, "boards", root, board_paths, validate=check_boards)
    if not full and not uses_boards:
        board_repos = []

    build = top.table("build")
    jobs = build.get("jobs", int, 4)
    if isinstance(jobs, int) and jobs < 1:
        build.problem("jobs", "must be at least 1")
        jobs = 1
    for key, guidance in OBSOLETE_BUILD_KEYS.items():
        if build.has(key):
            build.used.add(key)
            build.problem(key, guidance)
    hw_session = build.string("hw_session", "single")
    if hw_session not in HW_SESSIONS:
        build.problem("hw_session", f"must be one of {', '.join(repr(m) for m in HW_SESSIONS)}")
        hw_session = "single"
    build.finish()

    steps = _read_steps(top, root, stages=stages, full=full, expand=expand_existing)

    platform = _read_platform(top, require_cpu=software)

    apps = _read_apps(
        top.table("apps"),
        root,
        software=software,
        full=full,
        selected=None if sim_active else selected,
        expand=expand_existing,
    )
    if operation == "sw" and not apps:
        top.problem("apps", "software requires at least one configured application")
    if software and apps and platform is None:
        top.problem("apps", "need a [platform] table")

    sims = _read_sims(
        top.table("sim"),
        root,
        rtl,
        rtl_include,
        filelists,
        sim_active=sim_active,
        full=full,
        selected_sim=selected if sim_active else None,
        expand=expand_existing,
    )

    for key, guidance in OBSOLETE_KEYS.items():
        if top.has(key):
            top.used.add(key)
            top.problem(key, guidance)
    top.finish()
    if problems:
        raise ConfigError(path, problems)

    return Project(
        name=name, config_path=path, root=root, description=description,
        vivado_version=vivado, vitis_version=vitis, part=part, board_part=board_part,
        board_repos=tuple(board_repos), ip_repos=tuple(ip_repos), top=top_name,
        rtl=tuple(rtl), constraints=tuple(constraints), ip=tuple(ip),
        block_designs=tuple(bds), jobs=jobs, steps=steps,
        platform=platform, apps=tuple(apps), hw_session=hw_session,
        rtl_include=tuple(rtl_include), filelists=tuple(filelists), sims=tuple(sims),
    )
