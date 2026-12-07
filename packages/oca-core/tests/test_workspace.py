from pathlib import Path

from oca_core.workspace import inspect


def test_empty_folder(tmp_path: Path) -> None:
    result = inspect(tmp_path)
    assert result["git"] is False
    assert result["folders"] == {"knowledge": False, "strategies": False, "app": False}


def test_folders_that_exist(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / "knowledge").mkdir()
    result = inspect(tmp_path)
    assert result["git"] is True
    assert result["folders"] == {"knowledge": True, "strategies": False, "app": False}
