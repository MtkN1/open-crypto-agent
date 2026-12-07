import sys
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from oca_server.app import create_app
from starlette.testclient import WebSocketTestSession

ECHO_AGENT = Path(__file__).parent / "echo_agent.py"


def make_client(tmp_path: Path) -> TestClient:
    return TestClient(create_app([sys.executable, str(ECHO_AGENT)], tmp_path))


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
    assert events[0] == {"type": "user", "text": "hello"}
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


def test_mcp_server_knows_the_workspace(tmp_path: Path) -> None:
    with make_client(tmp_path) as client, client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "prompt", "text": "mcp"})
        events = receive_until(ws, "done")
    assert agent_text(events) == f"OCA_WORKSPACE={tmp_path.resolve()}"


def test_new_page_gets_the_chat_so_far(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        with client.websocket_connect("/ws") as ws:
            ws.receive_json()
            ws.send_json({"type": "prompt", "text": "hello"})
            receive_until(ws, "done")
        with client.websocket_connect("/ws") as ws:
            assert ws.receive_json()["type"] == "ready"
            events = receive_until(ws, "done")
    assert events[0] == {"type": "user", "text": "hello"}
    assert agent_text(events) == "echo: hello"
