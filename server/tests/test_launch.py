from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import pytest
from open_crypto_agent import __main__ as app_main
from open_crypto_agent import launch
from open_crypto_agent.workspace import WorkspaceError, resolve_workspace

if TYPE_CHECKING:
    from pathlib import Path


def test_resolve_workspace_returns_absolute_folder(tmp_path: Path) -> None:
    assert resolve_workspace(tmp_path) == tmp_path.resolve()


def test_resolve_workspace_expands_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "ws").mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert resolve_workspace("~/ws") == (tmp_path / "ws").resolve()


def test_resolve_workspace_rejects_missing_folder(tmp_path: Path) -> None:
    with pytest.raises(WorkspaceError, match="does not exist"):
        resolve_workspace(tmp_path / "missing")


def test_resolve_workspace_rejects_file(tmp_path: Path) -> None:
    file = tmp_path / "file.txt"
    file.write_text("x")
    with pytest.raises(WorkspaceError, match="not a folder"):
        resolve_workspace(file)


def test_start_commands_pass_workspace_to_app(tmp_path: Path) -> None:
    commands = launch.start_commands("pitchfork", tmp_path)
    assert commands[0] == ["pitchfork", "start", "omnigent", "omnigent-host", "web"]
    app = commands[1]
    assert app[:3] == ["pitchfork", "run", "app"]
    assert app[app.index("--") + 1 :] == [
        sys.executable,
        "-m",
        "open_crypto_agent",
        "--workspace",
        str(tmp_path),
    ]


def test_stop_commands_stop_everything() -> None:
    assert launch.stop_commands("pitchfork") == [
        ["pitchfork", "stop", "app", "web", "omnigent-host", "omnigent"]
    ]


def test_launch_start_fails_on_missing_workspace(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert launch.main(["start", str(tmp_path / "missing")]) == 1
    assert "does not exist" in capsys.readouterr().err


def test_app_main_fails_on_missing_workspace(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert app_main.main(["--workspace", str(tmp_path / "missing")]) == 1
    assert "does not exist" in capsys.readouterr().err


def test_app_main_needs_workspace() -> None:
    with pytest.raises(SystemExit):
        app_main.parse_args([])
