"""TOML loading: the standard library on Python 3.11+, tomli on 3.10."""

try:
    import tomllib as _toml
except ModuleNotFoundError:  # Python 3.10
    try:
        import tomli as _toml
    except ModuleNotFoundError as exc:
        raise SystemExit(
            "Dutchman needs Python 3.11+, or the 'tomli' package on Python 3.10."
        ) from exc

from ..errors import ConfigError

TOMLDecodeError = _toml.TOMLDecodeError


def load(path):
    """Read a TOML file and return its table, raising ConfigError on bad syntax."""
    try:
        with open(path, "rb") as f:
            return _toml.load(f)
    except _toml.TOMLDecodeError as exc:
        raise ConfigError(path, [f"invalid TOML: {exc}"]) from None
    except OSError as exc:
        raise ConfigError(path, [f"cannot read file: {exc.strerror}"]) from None
