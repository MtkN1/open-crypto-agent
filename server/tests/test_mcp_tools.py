"""The MCP tools, called over HTTP like an agent's harness does.

They run on the real ``Agents`` and the Omnigent emulator.
"""

from __future__ import annotations

import json
from http import HTTPStatus
from typing import TYPE_CHECKING, Any

import pytest
from conftest import APP_URL, LOCAL
from fastapi.testclient import TestClient
from open_crypto_agent.errors import AgentError
from open_crypto_agent.mcp_tools import Limits, build_mcp, pick_harness, tools_version
from support.omnigent import OmnigentEmulator, connect

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from fastapi import FastAPI

HEADERS = {"Accept": "application/json, text/event-stream"}
WORKER = {"oca.role": "worker", "oca.harness": "claude-native"}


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


def error_text(result: dict[str, Any]) -> str:
    assert result["isError"] is True, result
    return result["content"][0]["text"]


def test_lists_the_tools(client: TestClient) -> None:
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


def test_list_agents_and_harnesses(
    client: TestClient, omnigent: OmnigentEmulator
) -> None:
    c1 = omnigent.add_session(
        {"oca.role": "coordinator", "oca.harness": "claude-native"}
    )
    w1 = omnigent.add_session(WORKER, title="carry")
    everyone = result_data(call(client, "list_agents"))
    workers = result_data(call(client, "list_agents", role="worker"))
    bad = call(client, "list_agents", role="dashboard")
    harnesses = result_data(call(client, "list_harnesses"))
    assert [a["id"] for a in everyone] == [w1, c1]
    assert workers == [
        {
            "id": w1,
            "role": "worker",
            "name": "carry",
            "harness": "claude-native",
            "status": "idle",
            "schedule": {"enabled": False, "every_minutes": 30},
        }
    ]
    assert "unknown role" in error_text(bad)
    assert harnesses[0] == {"id": "claude-native", "label": None, "status": "ready"}


def test_create_a_worker_with_a_first_message(
    client: TestClient, omnigent: OmnigentEmulator
) -> None:
    omnigent.readiness = {"codex-native": True, "claude-native": True}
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
    assert created["schedule"] == {"enabled": True, "every_minutes": 30}
    assert omnigent.sent_texts(created["id"]) == [
        "You own knowledge/ideas/funding-rate-carry.md."
    ]
    assert omnigent.session(created["id"])["status"] == "running"
    assert created["first_message"] == "sent"


def test_create_still_answers_when_the_first_message_fails(
    client: TestClient, omnigent: OmnigentEmulator
) -> None:
    omnigent.fail_next_on("POST", "/events")
    created = result_data(
        call(client, "create_agent", role="worker", name="w", message="Start.")
    )
    assert created["role"] == "worker"
    assert created["first_message"].startswith("not sent: Omnigent did not answer")
    assert created["first_message"].endswith("Send it again with send_to_agent.")
    # One agent, so a retry with send_to_agent does not make a second one.
    assert len(omnigent.created) == 1
    sent = result_data(
        call(client, "send_to_agent", agent_id=created["id"], text="Start.")
    )
    assert sent == "sent"


def test_create_with_a_schedule(client: TestClient) -> None:
    default = result_data(call(client, "create_agent", role="research", name="r"))
    custom = result_data(
        call(client, "create_agent", role="worker", name="w", every_minutes=10)
    )
    off = result_data(
        call(client, "create_agent", role="worker", name="x", scheduled=False)
    )
    assert default["schedule"] == {"enabled": True, "every_minutes": 30}
    assert custom["schedule"] == {"enabled": True, "every_minutes": 10}
    assert off["schedule"] == {"enabled": False, "every_minutes": 30}


def test_create_with_zero_minutes_is_an_error(
    client: TestClient, omnigent: OmnigentEmulator
) -> None:
    # Like set_schedule and the REST API. Before, this made a 30 minute
    # schedule without a word.
    result = call(client, "create_agent", role="worker", name="w", every_minutes=0)
    assert "1 to 1440" in error_text(result)
    assert omnigent.created == []


def test_set_schedule(client: TestClient, omnigent: OmnigentEmulator) -> None:
    w1 = omnigent.add_session(WORKER)
    on = result_data(call(client, "set_schedule", agent_id=w1, enabled=True))
    faster = result_data(call(client, "set_schedule", agent_id=w1, every_minutes=15))
    bad = call(client, "set_schedule", agent_id=w1, every_minutes=0)
    missing = call(client, "set_schedule", agent_id="nope", enabled=False)
    assert on["schedule"] == {"enabled": True, "every_minutes": 30}
    assert faster["schedule"] == {"enabled": True, "every_minutes": 15}
    assert "1 to 1440" in error_text(bad)
    assert "no agent" in error_text(missing)


def test_agents_cannot_create_coordinators(
    client: TestClient, omnigent: OmnigentEmulator
) -> None:
    result = call(client, "create_agent", role="coordinator", name="X")
    assert "only a person can" in error_text(result)
    assert omnigent.created == []


def test_worker_limit_counts_the_sessions_in_omnigent(
    make_app: Callable[..., FastAPI], omnigent: OmnigentEmulator
) -> None:
    omnigent.add_session(WORKER)
    omnigent.add_session(WORKER)
    with TestClient(make_app(max_workers=2), base_url=APP_URL, client=LOCAL) as client:
        result = call(client, "create_agent", role="worker", name="three")
        research = result_data(call(client, "create_agent", role="research", name="r"))
    assert "the limit is 2" in error_text(result)
    assert research["role"] == "research"


def test_send_and_read(client: TestClient, omnigent: OmnigentEmulator) -> None:
    w1 = omnigent.add_session(WORKER)
    sent = result_data(call(client, "send_to_agent", agent_id=w1, text="go"))
    omnigent.reply(w1, "Done", tool=("Read", "{}", "text"))
    read = result_data(call(client, "read_agent", agent_id=w1, last=2))
    missing = call(client, "read_agent", agent_id="nope")
    assert sent == "sent"
    assert omnigent.sent_texts(w1) == ["go"]
    assert read["status"] == "idle"
    # The tool call between the two messages is left out.
    assert read["messages"] == [
        {"role": "user", "text": "go"},
        {"role": "assistant", "text": "Done"},
    ]
    assert "no agent" in error_text(missing)


@pytest.mark.anyio
async def test_pick_harness(omnigent: OmnigentEmulator, agents_dir: Path) -> None:
    agents, client = connect(omnigent, agents_dir)
    async with client:
        omnigent.readiness = {"claude-sdk": True}
        assert await pick_harness(agents) == "claude-sdk"
        omnigent.readiness = {"claude-sdk": True, "codex-native": True}
        assert await pick_harness(agents) == "codex-native"
        omnigent.readiness = {}
        with pytest.raises(AgentError, match="no harness is ready"):
            await pick_harness(agents)
    await agents.aclose()


def test_other_hosts_are_refused(make_app: Callable[..., FastAPI]) -> None:
    with TestClient(make_app(), base_url="http://evil.example", client=LOCAL) as client:
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        response = client.post("/mcp/", json=body, headers=HEADERS)
    assert response.status_code == HTTPStatus.MISDIRECTED_REQUEST


@pytest.mark.anyio
async def test_tools_version_changes_with_the_tools() -> None:
    mcp = build_mcp(lambda: None, Limits())  # ty: ignore[invalid-argument-type]
    version = await tools_version(mcp)
    assert await tools_version(build_mcp(lambda: None, Limits())) == version  # ty: ignore[invalid-argument-type]

    @mcp.tool()
    async def ping() -> str:
        """Answer pong."""
        return "pong"

    assert await tools_version(mcp) != version


def test_tools_say_when_omnigent_is_down(
    client: TestClient, omnigent: OmnigentEmulator
) -> None:
    omnigent.go_down()
    text = error_text(call(client, "list_agents"))
    assert "Omnigent did not answer" in text
