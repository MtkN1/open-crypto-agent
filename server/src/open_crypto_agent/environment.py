"""What this machine has: command line tools that agents can use."""

import shutil
from dataclasses import dataclass
from typing import TYPE_CHECKING

from open_crypto_agent.backup import BackupError, git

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
    """Return the URL of the ``origin`` remote of the workspace, if any.

    Git answers, so ``include``, ``insteadOf``, and worktrees work too.
    """
    try:
        result = git(workspace, "remote", "get-url", "origin")
    except BackupError, OSError:
        # No git, or no workspace folder.
        return None
    url = result.stdout.strip()
    return url if result.returncode == 0 and url else None
