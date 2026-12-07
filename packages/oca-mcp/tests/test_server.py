import asyncio
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client
from oca_mcp.server import mcp


def call(tool: str) -> Any:
    async def run() -> Any:
        async with Client(mcp) as client:
            result = await client.call_tool(tool, {})
            return result.data

    return asyncio.run(run())


def test_about_tool() -> None:
    assert call("about")["name"] == "Open Crypto Agent"


def test_workspace_status_tool(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OCA_WORKSPACE", str(tmp_path))
    (tmp_path / "strategies").mkdir()
    data = call("workspace_status")
    assert data["path"] == str(tmp_path)
    assert data["folders"] == {"knowledge": False, "strategies": True, "app": False}
