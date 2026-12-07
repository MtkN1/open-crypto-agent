"""The MCP server that gives tools to the coordinator agent."""

from importlib.metadata import version
from pathlib import Path

from fastmcp import FastMCP

mcp = FastMCP(
    "open-crypto-agent",
    instructions="Tools from Open Crypto Agent. Use them to check the meta harness.",
)


@mcp.tool
def about() -> dict[str, str]:
    """Tell which Open Crypto Agent runs and in which folder."""
    return {"name": "Open Crypto Agent", "version": version("oca-mcp"), "cwd": str(Path.cwd())}


def main() -> None:
    mcp.run()
