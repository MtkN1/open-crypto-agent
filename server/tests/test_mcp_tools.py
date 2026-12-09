from __future__ import annotations

import json
from http import HTTPStatus
from typing import Any

import pytest
from fastapi.testclient import TestClient
from open_crypto_agent.agents import AgentError, AgentInfo, Harness
from open_crypto_agent.app import app
from open_crypto_agent.mcp_tools import (
    Limits,
    build_mcp,
    check_can_create,
    mcp_url,
    pick_harness,
    tools_version,
)
from test_app import FakeAgents, info

pytestmark = pytest.mark.anyio

HEADERS = {"Accept": "application/json, text/event-stream"}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class Agents(FakeAgents):
    def __init__(
        self, *agents: AgentInfo, ready: tuple[str, ...] = ("claude-native",)
    ) -> None:
        super().__init__(*agents)
        self.ready = ready

    async def harnesses(self) -> list[Harness]:
        return [
            Harness(id=h, status="ready" if h in self.ready else "needs-auth")
            for h in ("claude-sdk", "codex-native", "claude-native")
        ]


def call(client: TestClient, tool: str, **arguments: object) -> Any:  # noqa: ANN401
    """Call one tool over HTTP, the way an agent's harness does."""
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool, "arguments": arguments},
    }
    response = client.post("/mcp/", json=body, headers=HEADERS)
    assert response.status_code == HTTPStatus.OK, response.text
    return response.json()["result"]


def result_data(result: dict[str, Any]) -> Any:  # noqa: ANN401
    assert not result.get("isError"), result
    if "structuredContent" in result:
        data = result["structuredContent"]
        return data.get("result", data)
    return json.loads(result["content"][0]["text"])


def client_with(agents: FakeAgents, *, max_workers: int = 5) -> TestClient:
    app.state.agents = agents
    app.state.max_workers = max_workers
    # The MCP server only takes requests for 127.0.0.1 or localhost, to
    # block DNS rebinding.
    return TestClient(app, base_url="http://127.0.0.1:8000")


def test_mcp_url_is_always_local() -> None:
    assert mcp_url(8000) == "http://127.0.0.1:8000/mcp/"


def test_lists_the_tools() -> None:
    with client_with(Agents()) as client:
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        response = client.post("/mcp/", json=body, headers=HEADERS)
    names = {tool["name"] for tool in response.json()["result"]["tools"]}
    assert names == {
        "list_agents",
        "list_harnesses",
        "create_agent",
        "send_to_agent",
        "read_agent",
        "set_schedule",
    }


def test_list_agents() -> None:
    fake = Agents(info("c1"), info("w1", role="worker", name="carry"))
    with client_with(fake) as client:
        everyone = result_data(call(client, "list_agents"))
        workers = result_data(call(client, "list_agents", role="worker"))
        bad = call(client, "list_agents", role="dashboard")
    assert [a["id"] for a in everyone] == ["c1", "w1"]
    assert workers == [
        {
            "id": "w1",
            "role": "worker",
            "name": "carry",
            "harness": "claude-native",
            "status": "idle",
            "schedule": {"enabled": False, "every_minutes": 30},
        }
    ]
    assert bad["isError"] is True
    assert "unknown role" in bad["content"][0]["text"]


def test_create_a_worker_with_a_first_message() -> None:
    fake = Agents(info("c1"), ready=("codex-native", "claude-native"))
    with client_with(fake) as client:
        created = result_data(
            call(
                client,
                "create_agent",
                role="worker",
                name="funding-rate-carry",
                message="You own knowledge/ideas/funding-rate-carry.md.",
            )
        )
    assert created["role"] == "worker"
    assert created["name"] == "funding-rate-carry"
    # Claude Code comes first when it is ready.
    assert created["harness"] == "claude-native"
    assert fake.sent == [
        (created["id"], "You own knowledge/ideas/funding-rate-carry.md.")
    ]


def test_create_with_a_schedule() -> None:
    fake = Agents(info("c1"))
    with client_with(fake) as client:
        default = result_data(call(client, "create_agent", role="research", name="r"))
        custom = result_data(
            call(
                client,
                "create_agent",
                role="worker",
                name="w",
                every_minutes=10,
            )
        )
        off = result_data(
            call(client, "create_agent", role="worker", name="x", scheduled=False)
        )
    assert default["schedule"] == {"enabled": True, "every_minutes": 30}
    assert custom["schedule"] == {"enabled": True, "every_minutes": 10}
    assert off["schedule"] == {"enabled": False, "every_minutes": 30}


def test_set_schedule() -> None:
    fake = Agents(info("w1", role="worker"))
    with client_with(fake) as client:
        on = result_data(call(client, "set_schedule", agent_id="w1", enabled=True))
        faster = result_data(
            call(client, "set_schedule", agent_id="w1", every_minutes=15)
        )
        bad = call(client, "set_schedule", agent_id="w1", every_minutes=0)
        missing = call(client, "set_schedule", agent_id="nope", enabled=False)
    assert on["schedule"] == {"enabled": True, "every_minutes": 30}
    assert faster["schedule"] == {"enabled": True, "every_minutes": 15}
    assert bad["isError"] is True
    assert missing["isError"] is True


def test_agents_cannot_create_coordinators() -> None:
    fake = Agents(info("c1"))
    with client_with(fake) as client:
        result = call(client, "create_agent", role="coordinator", name="X")
    assert result["isError"] is True
    assert list(fake.agents) == ["c1"]


def test_worker_limit() -> None:
    fake = Agents(info("w1", role="worker"), info("w2", role="worker"))
    with client_with(fake, max_workers=2) as client:
        result = call(client, "create_agent", role="worker", name="three")
        research = result_data(call(client, "create_agent", role="research", name="r"))
    assert result["isError"] is True
    assert "the limit is 2" in result["content"][0]["text"]
    assert research["role"] == "research"


def test_send_and_read() -> None:
    fake = Agents(info("w1", role="worker"))
    with client_with(fake) as client:
        sent = result_data(call(client, "send_to_agent", agent_id="w1", text="go"))
        read = result_data(call(client, "read_agent", agent_id="w1", last=2))
        missing = call(client, "read_agent", agent_id="nope")
    assert sent == "sent"
    assert fake.sent == [("w1", "go")]
    assert read["status"] == "idle"
    # The tool call between the two messages is left out.
    assert read["messages"] == [
        {"role": "user", "text": "hi"},
        {"role": "assistant", "text": "Hello"},
    ]
    assert missing["isError"] is True


async def test_pick_harness() -> None:
    assert await pick_harness(Agents(ready=("claude-sdk",))) == "claude-sdk"
    assert await pick_harness(Agents(ready=("claude-sdk", "codex-native"))) == (
        "codex-native"
    )
    with pytest.raises(AgentError, match="no harness is ready"):
        await pick_harness(Agents(ready=()))


async def test_check_can_create() -> None:
    limits = Limits(max_workers=1)
    await check_can_create(Agents(), "worker", limits)
    with pytest.raises(AgentError, match="the limit is 1"):
        await check_can_create(Agents(info("w", role="worker")), "worker", limits)


def test_build_mcp_names_the_server() -> None:
    mcp = build_mcp(Agents, Limits())
    assert mcp.name == "open-crypto-agent"


def test_other_hosts_are_refused() -> None:
    app.state.agents = Agents()
    with TestClient(app, base_url="http://evil.example") as client:
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        response = client.post("/mcp/", json=body, headers=HEADERS)
    assert response.status_code == HTTPStatus.MISDIRECTED_REQUEST


async def test_tools_version_changes_with_the_tools() -> None:
    mcp = build_mcp(Agents, Limits())
    version = await tools_version(mcp)
    assert await tools_version(build_mcp(Agents, Limits())) == version

    @mcp.tool()
    async def ping() -> str:
        """Answer pong."""
        return "pong"

    assert await tools_version(mcp) != version
