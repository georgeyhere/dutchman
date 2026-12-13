"""Error types. Every user-facing failure is a DutchmanError with a plain message."""


class DutchmanError(Exception):
    """A failure the user can act on. The message is printed as-is."""


class ConfigError(DutchmanError):
    """One or more problems in a project config, reported together."""

    def __init__(self, source, problems):
        self.source = str(source)
        self.problems = list(problems)
        lines = [f"{self.source}: {p}" for p in self.problems]
        super().__init__("\n".join(lines))
