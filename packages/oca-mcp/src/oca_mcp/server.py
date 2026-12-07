"""The MCP server that gives tools to the coordinator agent."""

import os
from importlib.metadata import version
from pathlib import Path

from fastmcp import FastMCP
from oca_core import workspace

mcp = FastMCP(
    "open-crypto-agent",
    instructions="Tools from Open Crypto Agent for the user's repository.",
)


def workspace_path() -> Path:
    """The user's repository. oca-server sets OCA_WORKSPACE."""
    return Path(os.environ.get("OCA_WORKSPACE", Path.cwd()))


@mcp.tool
def about() -> dict[str, str]:
    """Tell which Open Crypto Agent runs and in which folder."""
    return {
        "name": "Open Crypto Agent",
        "version": version("oca-mcp"),
        "workspace": str(workspace_path()),
    }


@mcp.tool
def workspace_status() -> dict[str, object]:
    """Tell what the user's repository has now: git, knowledge, strategies, and app."""
    return workspace.inspect(workspace_path())


def main() -> None:
    mcp.run()
