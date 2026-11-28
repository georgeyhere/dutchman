"""The initial fixed-XSA export is deliberately a single inclusion mode."""

from dataclasses import dataclass

from .project import ProjectContext


@dataclass
class XsaContext:
    project_file: str
    name: str
    part: str
    bd_name: str
    boards: list[str]
    board_part: str
    include_bitstream: bool = False


def prepare(project: ProjectContext) -> XsaContext:
    return XsaContext(project.project_file, project.name, project.part, project.bd["name"], project.boards, project.board_part)
