"""Helpers for ``mise run up``: update and start everything.

``mise run up`` works like ``docker compose up --build``: you can run it
again at any time. It gets the new code with Git, builds what changed,
starts what does not run, and restarts only the app. It never stops
Omnigent on its own, because that ends the turns of running agents.

The command itself is in ``launch.py``. This module has the parts that do
not need pitchfork, so tests can call them.
"""

import hashlib
import json
import subprocess
import urllib.request
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

OMNIGENT_URL = "http://127.0.0.1:6767"
STATE_FILE = "launch.json"
"""The file in the app's config folder where ``up`` keeps its settings."""

BUILD_INPUTS = [
    "client",
    "package.json",
    "pnpm-lock.yaml",
    "pnpm-workspace.yaml",
    "vite.config.ts",
    "tsconfig.json",
    "tsconfig.app.json",
    "tsconfig.node.json",
    "components.json",
]
"""The files that change the built web client."""

BUILD_STAMP = ".build-stamp"
"""The file in ``client/dist`` with the hash of the build inputs."""

BUSY_STATUSES = ("running", "waiting")
"""Session statuses that mean an agent is in the middle of a turn."""


@dataclass(frozen=True)
class State:
    """What ``up`` saved the last time it started the app.

    ``commit`` is ``None`` when the app was started some other way, or
    from a folder with local changes. Then ``up`` always restarts the app.
    """

    workspace: str
    host: str
    commit: str | None = None


def load_state(path: Path) -> State | None:
    """Return the saved state, or ``None`` if there is none."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None
    if not isinstance(raw, dict):
        return None
    workspace = raw.get("workspace")
    host = raw.get("host")
    commit = raw.get("commit")
    if not isinstance(workspace, str) or not isinstance(host, str):
        return None
    return State(workspace, host, commit if isinstance(commit, str) else None)


def save_state(path: Path, state: State) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(state), indent=2) + "\n", encoding="utf-8")


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - Fixed git commands.
        ["git", *args],  # noqa: S607 - git from PATH, like a person would.
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )


def head(repo: Path) -> str | None:
    """Return the commit of ``HEAD``, or ``None`` if ``repo`` has none."""
    result = _git(repo, "rev-parse", "HEAD")
    return result.stdout.strip() if result.returncode == 0 else None


def has_changes(repo: Path) -> bool:
    """Return whether ``repo`` has changes that are not committed."""
    result = _git(repo, "status", "--porcelain", "--untracked-files=no")
    return result.returncode != 0 or bool(result.stdout.strip())


def pull_skip_reason(repo: Path) -> str | None:
    """Return why ``up`` must not pull, or ``None`` if it can.

    ``up`` pulls only a branch with an upstream and no local changes. This
    works on ``main``, and also on a branch from ``gh pr checkout``.
    """
    if _git(repo, "rev-parse", "--git-dir").returncode != 0:
        return "this folder is not a Git repository"
    branch = _git(repo, "symbolic-ref", "--short", "-q", "HEAD")
    if branch.returncode != 0:
        return "HEAD is detached"
    name = branch.stdout.strip()
    upstream = _git(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    if upstream.returncode != 0:
        return f"the branch {name!r} has no upstream"
    if has_changes(repo):
        return "you have local changes"
    return None


def pull(repo: Path) -> tuple[bool, str]:
    """Run ``git pull --ff-only``. Return if ``HEAD`` moved, and a message."""
    before = head(repo)
    result = _git(repo, "pull", "--ff-only")
    if result.returncode != 0:
        error = (result.stderr or result.stdout).strip().splitlines()
        last = error[-1] if error else "unknown error"
        return False, f"git pull failed, so the code was not updated: {last}"
    after = head(repo)
    if before == after:
        return False, "already up to date"
    return True, f"updated {(before or '')[:7]} -> {(after or '')[:7]}"


def build_stamp(repo: Path) -> str:
    """Return a hash of the files that change the built web client.

    It reads the files in the folder, so local changes count too.
    """
    listed = _git(repo, "ls-files", "-z", "--", *BUILD_INPUTS)
    names = sorted(n for n in listed.stdout.split("\0") if n)
    digest = hashlib.sha256()
    for name in names:
        path = repo / name
        digest.update(name.encode())
        digest.update(b"\0")
        if path.is_file():
            digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def build_is_current(dist: Path, stamp: str) -> bool:
    """Return whether ``dist`` was built from the inputs with ``stamp``."""
    if not (dist / "index.html").is_file():
        return False
    try:
        return (dist / BUILD_STAMP).read_text(encoding="utf-8").strip() == stamp
    except OSError:
        return False


def write_build_stamp(dist: Path, stamp: str) -> None:
    (dist / BUILD_STAMP).write_text(stamp + "\n", encoding="utf-8")


def omnigent_is_up(url: str = OMNIGENT_URL) -> bool:
    """Return whether an Omnigent server answers at ``url``."""
    try:
        with urllib.request.urlopen(f"{url}/health", timeout=2):  # noqa: S310
            return True
    except OSError:
        return False


def omnigent_version(url: str = OMNIGENT_URL) -> str | None:
    """Return the version of the Omnigent server at ``url``, if it says."""
    try:
        with urllib.request.urlopen(f"{url}/api/version", timeout=2) as r:  # noqa: S310
            data = json.loads(r.read())
    except OSError, ValueError:
        return None
    version = data.get("version") if isinstance(data, dict) else None
    return version if isinstance(version, str) else None


def restart_reason(
    state: State | None,
    *,
    running: bool,
    workspace: str,
    host: str,
    commit: str | None,
) -> str | None:
    """Return why the app must (re)start, or ``None`` if it can keep running.

    ``commit`` is ``None`` when the code has local changes. Then the app
    always restarts, because the commit does not show what changed.
    """
    if not running:
        return "it does not run"
    if state is None:
        return "it was started some other way"
    checks = [
        (commit is None, "the code has local changes"),
        (state.commit != commit, "the code changed"),
        (state.workspace != workspace, "the workspace changed"),
        (state.host != host, "the host changed"),
    ]
    return next((reason for failed, reason in checks if failed), None)
