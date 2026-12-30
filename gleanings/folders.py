"""The folder of a project, which Claude Code gives only a name made from it."""

import re
from pathlib import PurePosixPath


def as_name(folder: str) -> str:
    """The name that Claude Code gives to a project in this folder."""
    return re.sub("[^A-Za-z0-9]", "-", folder)


def own_folder(project: str, directory: str) -> str:
    """The folder of a project, looked for in a directory that a session was in and those above it.

    The name alone doesn't give it, as "-" stands for several characters. Empty if it isn't there.
    """
    folders = map(str, (PurePosixPath(directory), *PurePosixPath(directory).parents))
    return next((folder for folder in folders if as_name(folder) == project), "")
