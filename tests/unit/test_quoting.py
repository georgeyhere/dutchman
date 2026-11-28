import json
import subprocess
from importlib.resources import files

import pytest

from dutchman.model import BuildError
from dutchman.vivado.quoting import word


def evaluate(expression):
    helper = files("dutchman.vivado").joinpath("runtime/observations.tcl")
    script = f"source {word(str(helper))}\nset value {expression}\nputs [dutchman::json_string $value]\n"
    result = subprocess.run(["tclsh"], input=script, text=True, capture_output=True, check=True)
    return json.loads(result.stdout)


@pytest.mark.parametrize("value", ["", "plain", "a b", 'quote\" brace{} backslash\\', "$var [error INJECTED]; #", "\n\r\t", "é 漢字 😀", "".join(chr(n) for n in range(1, 128))])
def test_values_survive_real_tcl(value):
    assert evaluate(word(value)) == value


def test_nested_lists_are_structural():
    expression = word([["a b", "$x"], ["[error INJECTED]", ""]])
    assert evaluate(f"[lindex {expression} 0 1]") == "$x"
    assert evaluate(f"[lindex {expression} 1 0]") == "[error INJECTED]"


def test_reject_invalid_values():
    for value in ["\0", float("nan"), float("inf"), {"code": "raw"}]:
        with pytest.raises(BuildError):
            word(value)
