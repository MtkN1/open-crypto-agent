import asyncio
from pathlib import Path
from typing import Any

from fastmcp import Client
from oca_mcp.server import create_server


class FakeRunner:
    def list_agents(self) -> list[dict[str, str]]:
        return [{"name": "scout", "agent": "claude"}]

    async def run_agent(self, name: str, task: str) -> str:
        return f"{name} did {task}"


def call(path: Path, tool: str, arguments: dict[str, Any] | None = None) -> Any:
    async def run() -> Any:
        async with Client(create_server(path, FakeRunner())) as client:
            result = await client.call_tool(tool, arguments or {})
            return result.data

    return asyncio.run(run())


def test_about_tool(tmp_path: Path) -> None:
    assert call(tmp_path, "about")["workspace"] == str(tmp_path)


def test_workspace_status_tool(tmp_path: Path) -> None:
    (tmp_path / "strategies").mkdir()
    data = call(tmp_path, "workspace_status")
    assert data["folders"] == {"knowledge": False, "strategies": True, "app": False}


def test_agent_tools(tmp_path: Path) -> None:
    assert call(tmp_path, "list_agents") == [{"name": "scout", "agent": "claude"}]
    assert call(tmp_path, "run_agent", {"name": "scout", "task": "work"}) == "scout did work"


def test_no_agent_tools_without_runner(tmp_path: Path) -> None:
    async def names() -> list[str]:
        async with Client(create_server(tmp_path)) as client:
            return [tool.name for tool in await client.list_tools()]

    assert asyncio.run(names()) == ["about", "workspace_status"]
