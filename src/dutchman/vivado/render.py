"""Strict text rendering: no I/O beyond installed templates/runtime resources."""

from importlib.resources import files

from jinja2 import Environment, StrictUndefined, TemplateError, Undefined

from ..model import BuildError, data
from .quoting import word


def render(operation: str, context, template: str | None = None) -> str:
    environment = Environment(undefined=StrictUndefined, keep_trailing_newline=True, trim_blocks=True, lstrip_blocks=True)
    def data_word(value):
        if isinstance(value, Undefined):
            str(value)  # StrictUndefined names the missing context field.
        return word(value)
    environment.filters["tcl"] = data_word
    resources = files("dutchman.vivado").joinpath("templates")
    try:
        body = environment.from_string(resources.joinpath((template or operation) + ".tcl.j2").read_text()).render(ctx=data(context))
        return environment.from_string(resources.joinpath("operation.tcl.j2").read_text()).render(operation=operation, body=body)
    except TemplateError as exc:
        raise BuildError("invalid-request", f"Cannot render {operation}: {exc}") from exc


def runtime() -> dict[str, str]:
    root = files("dutchman.vivado").joinpath("runtime")
    return {name: root.joinpath(name).read_text() for name in ("checks.tcl", "observations.tcl")}
