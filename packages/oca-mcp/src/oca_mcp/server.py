"""The MCP server that gives tools to the coordinator agent."""

import os
from importlib.metadata import version
from pathlib import Path
from typing import Protocol

from fastmcp import FastMCP
from oca_core import workspace


class AgentRunner(Protocol):
    """Something that can run the agents of the repository. oca-server is one."""

    def list_agents(self) -> list[dict[str, str]]: ...

    async def run_agent(self, name: str, task: str) -> str: ...


def create_server(path: Path, runner: AgentRunner | None = None) -> FastMCP:
    """Make the MCP server for the repository at path."""
    mcp = FastMCP(
        "open-crypto-agent",
        instructions="Tools from Open Crypto Agent for the user's repository.",
    )

    @mcp.tool
    def about() -> dict[str, str]:
        """Tell which Open Crypto Agent runs and in which folder."""
        return {"name": "Open Crypto Agent", "version": version("oca-mcp"), "workspace": str(path)}

    @mcp.tool
    def workspace_status() -> dict[str, object]:
        """Tell what the user's repository has now: git, knowledge, strategies, and app."""
        return workspace.inspect(path)

    if runner is not None:

        @mcp.tool
        def list_agents() -> list[dict[str, str]]:
            """List the agents in app/agents/ of the repository."""
            return runner.list_agents()

        @mcp.tool
        async def run_agent(name: str, task: str) -> str:
            """Start the agent called name, give it the task, and wait for its answer."""
            return await runner.run_agent(name, task)

    return mcp


def main() -> None:
    """Run the tools without oca-server, over stdio. The agent tools are not there."""
    create_server(Path(os.environ.get("OCA_WORKSPACE", Path.cwd()))).run()
