"""One active result per stage in the project's build.json."""

import json
import os
from dataclasses import asdict, dataclass, field

from .errors import DutchmanError
from .files import read_text, write_if_changed

RUNNING = "running"
SUCCESS = "success"
FAILED = "failed"


@dataclass(frozen=True)
class Result:
    state: str
    run_id: str
    upstream: dict[str, str] | None
    outputs: dict[str, int] = field(default_factory=dict)


def load_build_state(root: str) -> dict[str, Result]:
    """Return an empty state for new workspaces and refuse unreadable records."""
    path = os.path.join(root, "build.json")
    text = read_text(path)
    if text is None:
        return {}

    try:
        data = json.loads(text)
        if not isinstance(data, dict) or data.get("schema") != 1:
            raise ValueError("unknown schema")
        results = {}
        if not isinstance(data.get("stages"), dict):
            raise ValueError("missing stages")
        for stage, record in data["stages"].items():
            result = Result(**record)
            if result.state not in (RUNNING, SUCCESS, FAILED):
                raise ValueError(f"invalid state for {stage}")
            if not isinstance(result.run_id, str) or not result.run_id:
                raise ValueError(f"invalid run ID for {stage}")
            if result.upstream is not None and (
                not isinstance(result.upstream, dict)
                or not all(isinstance(value, str) for value in result.upstream.values())
            ):
                raise ValueError(f"invalid predecessor for {stage}")
            if not isinstance(result.outputs, dict) or not all(
                type(size) is int and size > 0 for size in result.outputs.values()
            ):
                raise ValueError(f"invalid outputs for {stage}")
            results[stage] = result
        return results
    except (TypeError, ValueError, RecursionError) as exc:
        raise DutchmanError(
            f"Invalid build state {path}: {exc}. Clean the project or choose a fresh build root."
        ) from None


def save_build_state(root: str, results: dict[str, Result]) -> None:
    """Replace the project's active state atomically under the writer lock."""
    stages = {name: asdict(result) for name, result in results.items()}
    text = json.dumps({"schema": 1, "stages": stages}, indent=2) + "\n"
    write_if_changed(os.path.join(root, "build.json"), text)
