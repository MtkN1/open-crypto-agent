"""What this machine has: command line tools that agents can use."""

import shutil
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

TOOLS: dict[str, str] = {
    "git": "Git. Commit your work in the workspace.",
    "gh": "GitHub CLI. Create repositories and push.",
    "docker": "Docker. Build and run containers.",
    "aws": "AWS CLI. Deploy to AWS.",
    "gcloud": "Google Cloud CLI. Deploy to Google Cloud.",
}
"""The tools the app looks for, with what they are for."""


@dataclass(frozen=True)
class Tool:
    """A command line tool, and where it is if this machine has it."""

    name: str
    purpose: str
    path: str | None


def find_tools() -> list[Tool]:
    """Return each tool in :data:`TOOLS`, found or not.

    This only checks that the command is on ``PATH``. It does not check that
    you are logged in. Agents can check that themselves.
    """
    return [
        Tool(name=name, purpose=purpose, path=shutil.which(name))
        for name, purpose in TOOLS.items()
    ]


def git_remote(workspace: Path) -> str | None:
    """Return the URL of the ``origin`` remote of the workspace, if any."""
    config = workspace / ".git" / "config"
    if not config.is_file():
        return None
    in_origin = False
    for raw in config.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if line.startswith("["):
            in_origin = line == '[remote "origin"]'
        elif in_origin and line.startswith("url"):
            return line.partition("=")[2].strip()
    return None
