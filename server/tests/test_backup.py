import shutil
import subprocess
import threading
from typing import TYPE_CHECKING

import pytest
from open_crypto_agent.backup import (
    BackupError,
    BackupResult,
    Backups,
    backup,
    ensure_repo,
    git,
)

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def make_remote(tmp_path: Path) -> Path:
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)  # noqa: S603, S607
    return remote


def test_ensure_repo(tmp_path: Path) -> None:
    assert ensure_repo(tmp_path) is True
    assert (tmp_path / ".git").is_dir()
    assert ensure_repo(tmp_path) is False


def test_nothing_to_back_up(tmp_path: Path) -> None:
    ensure_repo(tmp_path)
    result = backup(tmp_path, [])
    assert (result.committed, result.pushed) == (False, False)


def test_commit_without_remote(tmp_path: Path) -> None:
    ensure_repo(tmp_path)
    (tmp_path / "a.md").write_text("hello\n")
    result = backup(tmp_path, ["s3cret"])
    assert (result.committed, result.pushed) == (True, False)
    assert "no origin" in result.message


def test_commit_and_push(tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    ensure_repo(workspace)
    remote = make_remote(tmp_path)
    git(workspace, "remote", "add", "origin", str(remote))
    (workspace / "a.md").write_text("hello\n")
    result = backup(workspace, [])
    assert (result.committed, result.pushed) == (True, True)
    # The next backup with no changes still pushes nothing new, and works.
    again = backup(workspace, [])
    assert (again.committed, again.pushed) == (False, True)


def test_stops_on_a_secret_in_the_changes(tmp_path: Path) -> None:
    ensure_repo(tmp_path)
    (tmp_path / "bot.py").write_text("KEY = 's3cret-value'\n")
    result = backup(tmp_path, ["s3cret-value"])
    assert (result.committed, result.pushed) == (False, False)
    assert "secret" in result.message
    # Nothing stays staged.
    assert git(tmp_path, "diff", "--cached").stdout == ""


def test_stops_on_a_secret_in_a_commit(tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    ensure_repo(workspace)
    git(workspace, "remote", "add", "origin", str(make_remote(tmp_path)))
    (workspace / "bot.py").write_text("KEY = 's3cret-value'\n")
    git(workspace, "add", "--all")
    git(
        workspace,
        "-c",
        "user.name=A",
        "-c",
        "user.email=a@example.com",
        "commit",
        "-m",
        "Agent commit",
    )
    result = backup(workspace, ["s3cret-value"])
    assert result.pushed is False
    assert "commit" in result.message


def test_two_backups_at_once_both_work(tmp_path: Path) -> None:
    workspace = tmp_path
    ensure_repo(workspace)
    backups = Backups(workspace, list)
    results: list[BackupResult] = []
    errors: list[Exception] = []

    def back_up(index: int) -> None:
        (workspace / f"file{index}.md").write_text(f"{index}\n")
        try:
            results.append(backups.run())
        except BackupError as error:
            errors.append(error)

    threads = [threading.Thread(target=back_up, args=(i,)) for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert len(results) == len(threads)
    assert backups.last in results
