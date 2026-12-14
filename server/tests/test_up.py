from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest
from open_crypto_agent import launch
from open_crypto_agent import up as updates
from typer.testing import CliRunner

if TYPE_CHECKING:
    from pathlib import Path

runner = CliRunner()


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(  # noqa: S603
        ["git", *args],  # noqa: S607
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def commit_file(repo: Path, name: str, text: str) -> None:
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(text)
    git(repo, "add", name)
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", name)


@pytest.fixture
def clone(tmp_path: Path) -> tuple[Path, Path]:
    """Return a remote repository and a clone of it, both with one commit."""
    remote = tmp_path / "remote"
    remote.mkdir()
    git(remote, "init", "-q", "-b", "main")
    commit_file(remote, "README.md", "one")
    local = tmp_path / "local"
    git(tmp_path, "clone", "-q", str(remote), str(local))
    return remote, local


def test_state_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "launch.json"
    state = updates.State("/ws", "0.0.0.0", "abc")  # noqa: S104
    updates.save_state(path, state)
    assert updates.load_state(path) == state


@pytest.mark.parametrize("text", ["", "[]", '{"workspace": 1}', "{"])
def test_load_state_ignores_bad_files(tmp_path: Path, text: str) -> None:
    path = tmp_path / "launch.json"
    path.write_text(text)
    assert updates.load_state(path) is None


def test_load_state_without_file(tmp_path: Path) -> None:
    assert updates.load_state(tmp_path / "missing.json") is None


def test_pull_skip_reason_allows_clean_branch(clone: tuple[Path, Path]) -> None:
    _, local = clone
    assert updates.pull_skip_reason(local) is None


def test_pull_skip_reason_outside_git(tmp_path: Path) -> None:
    assert updates.pull_skip_reason(tmp_path) == "this folder is not a Git repository"


def test_pull_skip_reason_with_local_changes(clone: tuple[Path, Path]) -> None:
    _, local = clone
    (local / "README.md").write_text("changed")
    assert updates.pull_skip_reason(local) == "you have local changes"


def test_pull_skip_reason_detached(clone: tuple[Path, Path]) -> None:
    _, local = clone
    git(local, "checkout", "-q", "--detach")
    assert updates.pull_skip_reason(local) == "HEAD is detached"


def test_pull_skip_reason_without_upstream(clone: tuple[Path, Path]) -> None:
    _, local = clone
    git(local, "checkout", "-q", "-b", "mine")
    assert updates.pull_skip_reason(local) == "the branch 'mine' has no upstream"


def test_pull_gets_new_commits(clone: tuple[Path, Path]) -> None:
    remote, local = clone
    assert updates.pull(local) == (False, "already up to date")
    commit_file(remote, "new.txt", "two")
    moved, message = updates.pull(local)
    assert moved
    assert message.startswith("updated ")
    assert updates.head(local) == git(remote, "rev-parse", "HEAD")


def test_pull_reports_failure(clone: tuple[Path, Path]) -> None:
    remote, local = clone
    commit_file(remote, "a.txt", "remote")
    commit_file(local, "b.txt", "local")
    moved, message = updates.pull(local)
    assert not moved
    assert message.startswith("git pull failed")


def test_has_changes(clone: tuple[Path, Path]) -> None:
    _, local = clone
    assert not updates.has_changes(local)
    (local / "untracked.txt").write_text("x")
    assert not updates.has_changes(local)
    (local / "README.md").write_text("changed")
    assert updates.has_changes(local)


def test_build_stamp_follows_client_files(clone: tuple[Path, Path]) -> None:
    _, local = clone
    commit_file(local, "client/src/App.tsx", "one")
    first = updates.build_stamp(local)
    (local / "README.md").write_text("not a build input")
    assert updates.build_stamp(local) == first
    (local / "client/src/App.tsx").write_text("two")
    assert updates.build_stamp(local) != first


def test_build_is_current(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    assert not updates.build_is_current(dist, "s1")
    (dist / "index.html").write_text("<html>")
    assert not updates.build_is_current(dist, "s1")
    updates.write_build_stamp(dist, "s1")
    assert updates.build_is_current(dist, "s1")
    assert not updates.build_is_current(dist, "s2")


STATE = updates.State("/ws", "127.0.0.1", "c1")


@pytest.mark.parametrize(
    ("state", "running", "workspace", "host", "commit", "reason"),
    [
        (STATE, True, "/ws", "127.0.0.1", "c1", None),
        (STATE, False, "/ws", "127.0.0.1", "c1", "it does not run"),
        (None, True, "/ws", "127.0.0.1", "c1", "it was started some other way"),
        (STATE, True, "/ws", "127.0.0.1", None, "the code has local changes"),
        (STATE, True, "/ws", "127.0.0.1", "c2", "the code changed"),
        (STATE, True, "/other", "127.0.0.1", "c1", "the workspace changed"),
        (STATE, True, "/ws", "0.0.0.0", "c1", "the host changed"),  # noqa: S104
    ],
)
def test_restart_reason(  # noqa: PLR0913
    state: updates.State | None,
    *,
    running: bool,
    workspace: str,
    host: str,
    commit: str | None,
    reason: str | None,
) -> None:
    assert (
        updates.restart_reason(
            state, running=running, workspace=workspace, host=host, commit=commit
        )
        == reason
    )


def test_omnigent_is_up_without_server() -> None:
    assert not updates.omnigent_is_up("http://127.0.0.1:9")
    assert updates.omnigent_version("http://127.0.0.1:9") is None


def test_up_needs_workspace_the_first_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPEN_CRYPTO_AGENT_CONFIG_DIR", str(tmp_path))
    result = runner.invoke(launch.cli, ["up", "--no-pull"])
    assert result.exit_code == 1
    assert "give the workspace the first time" in result.stderr


def test_up_fails_on_missing_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPEN_CRYPTO_AGENT_CONFIG_DIR", str(tmp_path))
    result = runner.invoke(launch.cli, ["up", str(tmp_path / "missing"), "--no-pull"])
    assert result.exit_code == 1
    assert "does not exist" in result.stderr


def test_ensure_omnigent_uses_other_omnigent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(launch, "daemon_status", lambda _bin, _d: "stopped")
    monkeypatch.setattr(updates, "omnigent_is_up", lambda: True)
    commands: list[list[str]] = []
    monkeypatch.setattr(launch, "run", commands.extend)
    assert launch.ensure_omnigent("pitchfork", restart=False, force=False) == (
        "other",
        False,
    )
    assert commands == []


def test_ensure_omnigent_never_restarts_other_omnigent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(launch, "daemon_status", lambda _bin, _d: "stopped")
    monkeypatch.setattr(updates, "omnigent_is_up", lambda: True)
    with pytest.raises(launch.LaunchError, match="not started by this app"):
        launch.ensure_omnigent("pitchfork", restart=True, force=False)


def test_ensure_omnigent_keeps_our_omnigent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(launch, "daemon_status", lambda _bin, _d: "running")
    commands: list[list[str]] = []
    monkeypatch.setattr(launch, "run", commands.extend)
    assert launch.ensure_omnigent("pitchfork", restart=False, force=False) == (
        "pitchfork",
        False,
    )
    # `pitchfork start` skips daemons that run, so this stops nothing.
    assert commands == [["pitchfork", "start", "omnigent", "omnigent-host"]]


def test_ensure_omnigent_restart_stops_app_and_waits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(launch, "daemon_status", lambda _bin, _d: "running")
    monkeypatch.setattr(launch, "has_process", lambda _bin, _d: True)
    waited: list[int] = []
    monkeypatch.setattr(launch, "wait_until_idle", waited.append)
    commands: list[list[str]] = []
    monkeypatch.setattr(launch, "run", commands.extend)
    assert launch.ensure_omnigent("pitchfork", restart=True, force=False) == (
        "pitchfork",
        True,
    )
    assert waited == [launch.WAIT_FOR_IDLE]
    assert commands == [
        ["pitchfork", "stop", "app"],
        ["pitchfork", "stop", "omnigent-host"],
        ["pitchfork", "stop", "omnigent"],
        ["pitchfork", "start", "omnigent", "omnigent-host"],
    ]
