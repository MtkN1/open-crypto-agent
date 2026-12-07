from pathlib import Path
from typing import cast

from fastapi import FastAPI
from fastapi.testclient import TestClient
from oca_server.coordinator import Coordinator

from .test_chat import make_client, receive_until


def coordinator_of(client: TestClient) -> Coordinator:
    return cast(FastAPI, client.app).state.coordinator


def write_agent(tmp_path: Path, name: str, text: str) -> None:
    folder = tmp_path / "app" / "agents"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.md").write_text(text)


def test_list_agents(tmp_path: Path) -> None:
    write_agent(tmp_path, "scout", "---\nagent: codex\n---\nLook for ideas.")
    with make_client(tmp_path) as client:
        coordinator = coordinator_of(client)
        assert coordinator.list_agents() == [
            {"name": "scout", "agent": "codex", "model": "default"}
        ]


def test_run_agent(tmp_path: Path) -> None:
    write_agent(tmp_path, "scout", "Look for ideas.")
    with make_client(tmp_path) as client:
        coordinator = coordinator_of(client)
        assert client.portal is not None
        assert client.portal.call(coordinator.run_agent, "scout", "hello") == "echo: hello"
        # The agent gets its file as the system prompt.
        assert client.portal.call(coordinator.run_agent, "scout", "role") == "Look for ideas."


def test_run_unknown_agent(tmp_path: Path) -> None:
    write_agent(tmp_path, "scout", "---\nagent: nobody\n---\nLook for ideas.")
    with make_client(tmp_path) as client:
        coordinator = coordinator_of(client)
        assert client.portal is not None
        assert "There is no agent" in client.portal.call(coordinator.run_agent, "other", "x")
        assert "Unknown agent" in client.portal.call(coordinator.run_agent, "scout", "x")


def test_agent_asks_permission_on_the_page(tmp_path: Path) -> None:
    write_agent(tmp_path, "scout", "Look for ideas.")
    with make_client(tmp_path) as client, client.websocket_connect("/ws") as ws:
        ws.receive_json()
        coordinator = coordinator_of(client)
        assert client.portal is not None
        result = client.portal.start_task_soon(coordinator.run_agent, "scout", "ask")
        request = receive_until(ws, "permission")[-1]
        assert request["title"] == "scout: Run a command"
        ws.send_json({"type": "permission", "id": request["id"], "optionId": "yes"})
        assert result.result(timeout=10) == "you chose yes"


def test_run_agent_with_a_model(tmp_path: Path) -> None:
    write_agent(tmp_path, "scout", "---\nmodel: Big\n---\nLook for ideas.")
    write_agent(tmp_path, "other", "---\nmodel: huge\n---\nLook for ideas.")
    with make_client(tmp_path) as client:
        coordinator = coordinator_of(client)
        assert client.portal is not None
        assert client.portal.call(coordinator.run_agent, "scout", "model") == "big"
        answer = client.portal.call(coordinator.run_agent, "other", "model")
        assert 'There is no model "huge"' in answer


def test_agents_api(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        body = {"agent": "claude", "model": "big", "prompt": "Look for ideas."}
        assert client.put("/api/agents/scout", json=body).status_code == 200
        assert client.put("/api/agents/Bad Name", json=body).status_code == 400
        data = client.get("/api/agents").json()
        assert data["agents"] == [{"name": "scout", **body}]
        assert data["runtimes"] == ["claude"]
        assert client.delete("/api/agents/scout").status_code == 200
        assert client.delete("/api/agents/scout").status_code == 404
        assert client.get("/api/agents").json()["agents"] == []


def test_run_from_the_page(tmp_path: Path) -> None:
    write_agent(tmp_path, "scout", "Look for ideas.")
    with make_client(tmp_path) as client, client.websocket_connect("/ws") as ws:
        ws.receive_json()
        response = client.post("/api/agents/scout/runs", json={"task": "hello"})
        assert response.json()["status"] == "running"
        while True:
            run = receive_until(ws, "run")[-1]["run"]
            if run["status"] != "running":
                break
        assert run["status"] == "done"
        assert run["answer"] == "echo: hello"
        assert client.post("/api/agents/nobody/runs", json={"task": "x"}).status_code == 404
