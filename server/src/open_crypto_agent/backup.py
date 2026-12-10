"""Back up the workspace with Git.

The workspace is a Git repository. From time to time, the app commits all
changes and pushes them to the ``origin`` remote, if there is one. Before it
pushes, it checks that no saved secret value is in the commits.
"""

import shutil
import subprocess
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

COMMIT_MESSAGE = "Back up the workspace"
FALLBACK_NAME = "Open Crypto Agent"
FALLBACK_EMAIL = "open-crypto-agent@localhost"


class BackupError(Exception):
    """The backup could not run."""


@dataclass(frozen=True)
class BackupResult:
    """What one backup did. ``message`` says it in words."""

    committed: bool
    pushed: bool
    message: str


def _git() -> str:
    path = shutil.which("git")
    if path is None:
        msg = "git is not installed"
        raise BackupError(msg)
    return path


def git(workspace: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - Fixed git commands.
        [_git(), *args],
        cwd=workspace,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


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


def ensure_repo(workspace: Path) -> bool:
    """Make the workspace a Git repository if it is not one.

    Return ``True`` if this made a new repository.
    """
    if (workspace / ".git").exists():
        return False
    result = git(workspace, "init")
    if result.returncode != 0:
        raise BackupError(result.stderr.strip())
    return True


def _identity(workspace: Path) -> list[str]:
    """Return ``-c`` options for the committer, if Git has none set."""
    if git(workspace, "config", "user.email").stdout.strip():
        return []
    return ["-c", f"user.name={FALLBACK_NAME}", "-c", f"user.email={FALLBACK_EMAIL}"]


def find_secrets(text: str, values: list[str]) -> bool:
    return any(value and value in text for value in values)


def backup(workspace: Path, secret_values: list[str]) -> BackupResult:
    """Commit all changes, then push to ``origin`` if there is one.

    Nothing is committed or pushed if a secret value is in the changes or in
    the commits to push.
    """
    git(workspace, "add", "--all")
    staged = git(workspace, "diff", "--cached", "--no-color").stdout
    committed = False
    if staged:
        if find_secrets(staged, secret_values):
            git(workspace, "reset", "--quiet")
            return BackupResult(
                committed=False,
                pushed=False,
                message="Stopped: a saved secret value is in the changes. "
                "Remove it from the files, then back up again.",
            )
        result = git(workspace, *_identity(workspace), "commit", "-m", COMMIT_MESSAGE)
        if result.returncode != 0:
            raise BackupError(result.stderr.strip() or result.stdout.strip())
        committed = True
    if git(workspace, "rev-parse", "--verify", "--quiet", "HEAD").returncode != 0:
        return BackupResult(
            committed=False, pushed=False, message="Nothing to back up yet."
        )
    if git(workspace, "remote", "get-url", "origin").returncode != 0:
        return BackupResult(
            committed=committed,
            pushed=False,
            message="Committed. Not pushed: the workspace has no origin remote.",
        )
    has_upstream = git(workspace, "rev-parse", "@{upstream}").returncode == 0
    to_push = git(
        workspace,
        "log",
        "-p",
        "--no-color",
        "@{upstream}..HEAD" if has_upstream else "HEAD",
    ).stdout
    if find_secrets(to_push, secret_values):
        return BackupResult(
            committed=committed,
            pushed=False,
            message="Stopped: a saved secret value is in a commit to push. "
            "Remove it from the Git history, then back up again.",
        )
    result = git(workspace, "push", "--set-upstream", "origin", "HEAD")
    if result.returncode != 0:
        raise BackupError(result.stderr.strip())
    return BackupResult(
        committed=committed, pushed=True, message="Committed and pushed."
    )


class Backups:
    """The backups of one workspace, one at a time.

    "Back up now" and the timer can ask at the same moment. Two backups at
    once would run ``git add`` and ``git commit`` on the same repository,
    and one would fail on Git's ``index.lock``. So a second backup waits
    for the first one to end. ``secret_values`` returns the values to look
    for, read again for each backup.
    """

    def __init__(self, workspace: Path, secret_values: Callable[[], list[str]]) -> None:
        self.workspace = workspace
        self._secret_values = secret_values
        self._lock = threading.Lock()
        self.last: BackupResult | None = None
        """What the last backup did, or ``None`` before the first one."""

    def run(self) -> BackupResult:
        """Back up now (see :func:`backup`). Wait if a backup is running."""
        with self._lock:
            result = backup(self.workspace, self._secret_values())
            self.last = result
            return result
