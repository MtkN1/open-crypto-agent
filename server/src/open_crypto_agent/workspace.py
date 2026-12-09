"""The workspace: the folder where all agents do their work."""

from pathlib import Path


class WorkspaceError(Exception):
    """The workspace folder is not usable."""


def resolve_workspace(path: str | Path) -> Path:
    """Return ``path`` as an absolute folder path.

    ``~`` is expanded. Raise ``WorkspaceError`` if the folder does not exist.
    The app never creates the workspace, so a typo does not start agents in a
    new empty folder.
    """
    folder = Path(path).expanduser().resolve()
    if not folder.exists():
        msg = f"workspace folder does not exist: {folder}"
        raise WorkspaceError(msg)
    if not folder.is_dir():
        msg = f"workspace is not a folder: {folder}"
        raise WorkspaceError(msg)
    return folder
