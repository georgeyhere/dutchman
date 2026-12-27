"""Project config: read one dutchman.toml, validate it, and resolve its paths.

The config is plain data. Every problem found is collected and reported
together, before any tool starts. Relative paths are relative to the folder
that holds the dutchman.toml.
"""

import difflib
import glob
import os
import re
from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple

from . import toml
from ..errors import ConfigError

CONFIG_NAME = "dutchman.toml"
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")

# Implementation steps that run from a checkpoint, in flow order.
CHECKPOINT_STEPS = ("opt", "place", "phys_opt", "route")

# How `make hw` runs the stages: "single" chains them in one Vivado session
# (hw.tcl), handing the open design from stage to stage; "per_stage" runs each
# stage in its own fresh process, as single-stage targets always do.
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
    "build root (DUTCHMAN_BUILD_DIR=build/<name>); to start from a legacy checkpoint, "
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
    xsa: Optional[str] = None
    bsp: Tuple[Tuple[str, object], ...] = ()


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
    project_hooks: Hooks
    steps: Dict[str, Step] = field(hash=False)
    bitstream_hooks: Hooks = Hooks()
    platform: Optional[Platform] = None
    apps: Tuple[App, ...] = ()
    hw_session: str = "single"

    def step(self, name):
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


def _glob_matches(root, pattern):
    """Expand pattern relative to root without treating glob characters in root as magic."""
    return sorted(
        path
        for match in glob.glob(pattern, root_dir=root, recursive=True)
        if os.path.isfile(path := os.path.normpath(os.path.join(root, match)))
    )


def _resolve_files(table, key, root, patterns, kinds=None, *, validate=True, expand=True):
    """Normalize paths, expanding and checking globs for active inputs.

    When validate is False and expand is True, existing glob matches are still
    expanded best-effort without failing on missing files or extensions so
    workspace overlap checks see the real consumer files on disk.
    """
    if not validate:
        if not expand:
            return [os.path.normpath(os.path.join(root, pattern)) for pattern in patterns]
        out = []
        for pattern in patterns:
            full = os.path.normpath(os.path.join(root, pattern))
            if os.path.isfile(full):
                candidates = [full]
            elif glob.has_magic(pattern):
                candidates = _glob_matches(root, pattern) or [full]
            else:
                candidates = [full]
            for m in candidates:
                if m not in out:
                    out.append(m)
        return out
    out = []
    for pattern in patterns:
        full = os.path.normpath(os.path.join(root, pattern))
        if os.path.isfile(full):
            matches = [full]
        elif glob.has_magic(pattern):
            matches = _glob_matches(root, pattern)
            if not matches:
                table.problem(key, f"'{pattern}' matches no files")
        else:
            table.problem(key, f"file not found: {pattern}")
            matches = []
        for m in matches:
            if kinds and os.path.splitext(m)[1].lower() not in kinds:
                table.problem(key, f"'{os.path.relpath(m, root)}' has an unsupported extension "
                                   f"(expected one of {', '.join(sorted(kinds))})")
            elif m not in out:
                out.append(m)
    return out


def _resolve_dirs(table, key, root, paths, *, validate=True):
    out = []
    for p in paths:
        full = os.path.normpath(os.path.join(root, p))
        if validate and not os.path.isdir(full):
            table.problem(key, f"folder not found: {p}")
        else:
            out.append(full)
    return out


def _hooks(step_table, root, validate, *, expand=True):
    hooks = step_table.table("hooks")
    pre = _resolve_files(
        hooks, "pre", root, hooks.strings("pre"), {".tcl"}, validate=validate, expand=expand
    )
    post = _resolve_files(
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


def read_manifest(path):
    try:
        return toml.load(path)
    except UnicodeDecodeError:
        raise ConfigError(path, ["manifest must be UTF-8"]) from None


def load_project(path, *, operation=None):
    """Validate a project's schema and the inputs required by the operation.

    With no operation, retain full Phase 1 validation for existing callers.
    Scoped results carry unresolved declarations for inactive stages; generate
    and execute only the stages covered by the operation.
    """
    path = os.path.abspath(path)
    return _parse_project(path, read_manifest(path), operation)


def validate_manifest_schema(path, data):
    """Check structure and unknown keys without consulting input paths."""
    _parse_project(path, data, "discovery")


def _read_sources(src, root, *, validate_inputs, require_top=None, expand=True):
    if require_top is None:
        require_top = validate_inputs
    top_name = src.string("top", required=require_top)
    rtl = _resolve_files(
        src,
        "rtl",
        root,
        src.strings("rtl"),
        set(HDL_EXTENSIONS),
        validate=validate_inputs,
        expand=expand,
    )
    constraints = _resolve_files(
        src,
        "constraints",
        root,
        src.strings("constraints"),
        {".xdc", ".tcl"},
        validate=validate_inputs,
        expand=expand,
    )
    ip = _resolve_files(
        src,
        "ip",
        root,
        src.strings("ip"),
        {".xci", ".xcix"},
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
            found = _resolve_files(
                bd, "script", root, [script], {".tcl"}, validate=validate_inputs, expand=expand
            )
            if len(found) == 1:
                bds.append(BlockDesign(found[0], fmt))
            elif len(found) > 1:
                bd.problem("script", "must name exactly one file, not a pattern")
    if validate_inputs and not (rtl or bds or ip) and src.has("top"):
        src.problem(None, "declares no rtl, ip or block_designs")
    src.finish()
    return top_name, rtl, constraints, ip, bds


def _read_steps(top, root, *, operation, full, aggregate_hw, project_inputs, expand=True):
    project_table = top.table("project")
    project_hooks = _hooks(project_table, root, project_inputs, expand=expand)
    project_table.finish(["hooks"])

    steps = {}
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
    synth_hooks = _hooks(synth, root, full or aggregate_hw or operation == "synth", expand=expand)
    synth.finish(list(SYNTH_ARGS) + ["hooks"])
    directive = dict(args).get("DIRECTIVE")
    steps["synth"] = Step(directive=directive, hooks=synth_hooks, args=tuple(sorted(args)))

    for step_name in CHECKPOINT_STEPS:
        t = top.table(step_name)
        directive = t.string("directive")
        enabled = t.get("enabled", bool, step_name != "phys_opt")
        if step_name != "phys_opt" and t.has("enabled"):
            t.problem("enabled", f"is only allowed for phys_opt; {step_name} always runs")
            enabled = True
        hooks = _hooks(
            t, root, full or (enabled and (aggregate_hw or operation == step_name)), expand=expand
        )
        t.finish(["directive", "hooks"] + (["enabled"] if step_name == "phys_opt" else []))
        if operation == step_name and not enabled:
            t.problem("enabled", f"stage '{step_name}' is disabled in the config")
        steps[step_name] = Step(directive=directive, hooks=hooks, enabled=enabled)

    bit = top.table("bitstream")
    bitstream_hooks = _hooks(
        bit, root, full or aggregate_hw or operation in {"bit", "bitstream"}, expand=expand
    )
    bit.finish(["hooks"])
    return project_hooks, steps, bitstream_hooks


def _read_platform(top, root, *, require_cpu, validate_xsa, expand=True):
    if not top.has("platform"):
        return None
    pt = top.table("platform")
    cpu = pt.string("cpu", required=require_cpu)
    os_name = pt.string("os", "standalone")
    xsa = pt.string("xsa")
    if xsa:
        found = _resolve_files(
            pt, "xsa", root, [xsa], {".xsa"}, validate=validate_xsa, expand=expand
        )
        xsa = found[0] if found else None
    bsp_t = pt.table("bsp")
    bsp = []
    for key, value in bsp_t.data.items():
        bsp_t.used.add(key)
        if not _scalar_ok(value):
            bsp_t.problem(key, f"must be a string, integer or true/false, got {_describe(value)}")
        else:
            bsp.append((key, value))
    pt.finish(["cpu", "os", "xsa", "bsp"])
    return Platform(cpu=cpu, os=os_name, xsa=xsa, bsp=tuple(sorted(bsp)))


def _read_apps(apps_t, root, *, validate_inputs, require_nonempty_sources, expand=True):
    apps = []
    for app_name in sorted(apps_t.data):
        apps_t.used.add(app_name)
        at = apps_t.table(app_name)
        if not NAME_RE.match(app_name):
            apps_t.problem(app_name, "app names use only letters, digits, '_' and '-'")
        sources = _resolve_files(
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
        elif require_nonempty_sources and at.data.get("sources") == []:
            at.problem("sources", "requires at least one source file")
        include = _resolve_dirs(
            at, "include", root, at.strings("include"), validate=validate_inputs
        )
        cflags = at.strings("cflags")
        at.finish(["sources", "include", "cflags"])
        apps.append(App(app_name, tuple(sources), tuple(include), tuple(cflags)))
    apps_t.finish()
    return apps


def _parse_project(path, data, operation):
    root = os.path.dirname(path)
    full = operation is None
    aggregate_hw = operation in {"hw", "all", "generate", "tcl"}
    project_inputs = full or aggregate_hw or operation == "project"
    hardware = project_inputs or operation in {"synth", "bit", "bitstream", *CHECKPOINT_STEPS}
    software = full or operation == "sw" or (operation == "all" and bool(data.get("apps")))
    problems = []
    top = _Table(data, "", problems)

    name = _read_name(top)
    description = top.string("description", "")

    tools = top.table("tools")
    vivado = tools.string("vivado", required=hardware)
    vitis = tools.string("vitis", required=software and not full)
    tools.finish()

    device = top.table("device")
    part = device.string("part", required=hardware and operation != "synth")
    board_part = device.string("board_part")
    device.finish()

    repos = top.table("repositories")
    board_paths = repos.strings("boards")
    ip_repos = _resolve_dirs(repos, "ip", root, repos.strings("ip"), validate=project_inputs)
    repos.finish()

    expand_existing = operation != "discovery"
    top_name, rtl, constraints, ip, bds = _read_sources(
        top.table("sources"),
        root,
        validate_inputs=project_inputs,
        require_top=project_inputs or operation in {"bit", "bitstream"},
        expand=expand_existing,
    )

    uses_boards = bool(board_part or bds)
    check_boards = full or (uses_boards and (project_inputs or operation == "synth"))
    board_repos = _resolve_dirs(repos, "boards", root, board_paths, validate=check_boards)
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

    project_hooks, steps, bitstream_hooks = _read_steps(
        top,
        root,
        operation=operation,
        full=full,
        aggregate_hw=aggregate_hw,
        project_inputs=project_inputs,
        expand=expand_existing,
    )

    platform = _read_platform(
        top, root, require_cpu=software, validate_xsa=full, expand=expand_existing
    )

    apps = _read_apps(
        top.table("apps"),
        root,
        validate_inputs=software,
        require_nonempty_sources=software and not full,
        expand=expand_existing,
    )
    if operation == "sw" and not apps:
        top.problem("apps", "software requires at least one configured application")
    if software and apps and platform is None:
        top.problem("apps", "need a [platform] table")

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
        block_designs=tuple(bds), jobs=jobs, project_hooks=project_hooks, steps=steps,
        bitstream_hooks=bitstream_hooks,
        platform=platform, apps=tuple(apps), hw_session=hw_session,
    )
