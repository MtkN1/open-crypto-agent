import sys
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from oca_server.app import create_app
from starlette.testclient import WebSocketTestSession

ECHO_AGENT = Path(__file__).parent / "echo_agent.py"


ECHO = [sys.executable, str(ECHO_AGENT)]
MCP_URL = "http://127.0.0.1:8000/mcp/"


def make_client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(ECHO, tmp_path, runtimes={"claude": ECHO}, mcp_url=MCP_URL))


def receive_until(ws: WebSocketTestSession, event_type: str) -> list[dict[str, Any]]:
    events = []
    while True:
        event = ws.receive_json()
        events.append(event)
        if event["type"] == event_type:
            return events


def agent_text(events: list[dict[str, Any]]) -> str:
    return "".join(event["text"] for event in events if event["type"] == "text")


def test_chat_page(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert "Open Crypto Agent" in response.text


def test_one_round_of_chat(tmp_path: Path) -> None:
    with make_client(tmp_path) as client, client.websocket_connect("/ws") as ws:
        assert ws.receive_json() == {"type": "ready", "agent": "Echo"}
        ws.send_json({"type": "prompt", "text": "hello"})
        events = receive_until(ws, "done")
    assert events[0]["type"] == "config"
    assert events[1] == {"type": "user", "text": "hello"}
    assert agent_text(events) == "echo: hello"


def test_agent_gets_coordinator_role(tmp_path: Path) -> None:
    with make_client(tmp_path) as client, client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "prompt", "text": "role"})
        events = receive_until(ws, "done")
    assert "You are the coordinator of Open Crypto Agent." in agent_text(events)


def test_permission(tmp_path: Path) -> None:
    with make_client(tmp_path) as client, client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "prompt", "text": "ask"})
        request = receive_until(ws, "permission")[-1]
        assert request["title"] == "Run a command"
        assert [option["id"] for option in request["options"]] == ["yes", "no"]
        ws.send_json({"type": "permission", "id": request["id"], "optionId": "yes"})
        events = receive_until(ws, "done")
    assert agent_text(events) == "you chose yes"


def test_auth_status(tmp_path: Path) -> None:
    with make_client(tmp_path) as client, client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "prompt", "text": "auth"})
        events = receive_until(ws, "done")
    assert {"type": "auth", "state": "unauthenticated"} in events


def test_coordinator_gets_the_mcp_server(tmp_path: Path) -> None:
    with make_client(tmp_path) as client, client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "prompt", "text": "mcp"})
        events = receive_until(ws, "done")
    assert agent_text(events) == MCP_URL


def test_mcp_endpoint(tmp_path: Path) -> None:
    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"},
        },
    }
    headers = {"Accept": "application/json, text/event-stream"}
    with make_client(tmp_path) as client:
        response = client.post("/mcp/", json=request, headers=headers)
    assert response.status_code == 200
    assert "open-crypto-agent" in response.text


def test_new_page_gets_the_chat_so_far(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        with client.websocket_connect("/ws") as ws:
            ws.receive_json()
            ws.send_json({"type": "prompt", "text": "hello"})
            receive_until(ws, "done")
        with client.websocket_connect("/ws") as ws:
            assert ws.receive_json()["type"] == "ready"
            events = receive_until(ws, "done")
    assert events[0]["type"] == "config"
    assert events[1] == {"type": "user", "text": "hello"}
    assert agent_text(events) == "echo: hello"


def test_choose_the_model(tmp_path: Path) -> None:
    with make_client(tmp_path) as client, client.websocket_connect("/ws") as ws:
        ws.receive_json()
        config = receive_until(ws, "config")[-1]
        assert config["options"][0]["value"] == "small"
        assert [c["value"] for c in config["options"][0]["options"]] == ["small", "big"]
        ws.send_json({"type": "config", "id": "model", "value": "big"})
        assert receive_until(ws, "config")[-1]["options"][0]["value"] == "big"
        ws.send_json({"type": "prompt", "text": "model"})
        assert agent_text(receive_until(ws, "done")) == "big"
