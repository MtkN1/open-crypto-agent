import asyncio

from fastmcp import Client
from oca_mcp.server import mcp


def test_about_tool() -> None:
    async def call() -> dict[str, str]:
        async with Client(mcp) as client:
            result = await client.call_tool("about", {})
            return result.data

    data = asyncio.run(call())
    assert data["name"] == "Open Crypto Agent"
