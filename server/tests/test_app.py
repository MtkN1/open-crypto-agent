from __future__ import annotations

import dataclasses
import tempfile
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, Any, Self

from fastapi.testclient import TestClient
from open_crypto_agent.agents import (
    AgentError,
    AgentInfo,
    ChatEvent,
    ChatMessage,
    Harness,
    KeepAlive,
    MessageDone,
    Model,
    NoAgentError,
    ReasoningDelta,
    Schedule,
    StatusChanged,
    TextDelta,
    ToolCall,
    ToolOutput,
    Usage,
    UsageChanged,
    check_every,
    default_schedule,
)
from open_crypto_agent.app import AppConfig, create_app
from support.omnigent import OmnigentEmulator

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

HELLO = ChatMessage(id="a1", role="assistant", text="Hello")


def info(agent_id: str = "c1", **changes: object) -> AgentInfo:
    base = AgentInfo(
        id=agent_id,
        role="coordinator",
        name="Claude Code coordinator",
        harness="claude-native",
        model=None,
        status="idle",
        created_at=100,
    )
    return dataclasses.replace(base, **changes)  # type: ignore[arg-type]


class FakeAgents:
    def __init__(self, *agents: AgentInfo) -> None:
        self.agents = {c.id: c for c in agents}
        self.sent: list[tuple[str, str]] = []
        self.interrupted: list[str] = []

    async def harnesses(self) -> list[Harness]:
        return [Harness(id="claude-native", status="ready", efforts=("low", "high"))]

    async def models(self, harness: str) -> list[Model]:
        if harness == "bad":
            msg = "unknown harness"
            raise AgentError(msg)
        return [
            Model(id="claude-opus-5-5", name="Opus", default=True, efforts=("high",))
        ]

    async def list_all(self, role: str | None = None) -> list[AgentInfo]:
        return [a for a in self.agents.values() if role is None or a.role == role]

    async def get(self, agent_id: str) -> AgentInfo:
        if agent_id not in self.agents:
            raise NoAgentError(agent_id)
        return self.agents[agent_id]

    async def create(  # noqa: PLR0913 - optional choices.
        self,
        role: str,
        harness: str,
        model: str | None,
        name: str,
        effort: str | None = None,
        *,
        schedule: Schedule | None = None,
    ) -> AgentInfo:
        new = info(
            f"c{len(self.agents) + 1}",
            role=role,
            harness=harness,
            model=model,
            effort=effort,
            schedule=schedule or default_schedule(role),
        )
        new = dataclasses.replace(new, name=name)
        self.agents[new.id] = new
        return new

    async def rename(self, agent_id: str, name: str) -> AgentInfo:
        current = await self.get(agent_id)
        self.agents[agent_id] = dataclasses.replace(current, name=name)
        return self.agents[agent_id]

    async def set_model(self, agent_id: str, model: str | None) -> AgentInfo:
        current = await self.get(agent_id)
        self.agents[agent_id] = dataclasses.replace(current, model=model)
        return self.agents[agent_id]

    async def set_effort(self, agent_id: str, effort: str | None) -> AgentInfo:
        current = await self.get(agent_id)
        self.agents[agent_id] = dataclasses.replace(current, effort=effort)
        return self.agents[agent_id]

    async def set_schedule(
        self, agent_id: str, *, enabled: bool | None = None, every: int | None = None
    ) -> AgentInfo:
        current = await self.get(agent_id)
        schedule = Schedule(
            enabled=current.schedule.enabled if enabled is None else enabled,
            every=current.schedule.every if every is None else every,
        )
        check_every(schedule.every)
        self.agents[agent_id] = dataclasses.replace(current, schedule=schedule)
        return self.agents[agent_id]

    async def delete(self, agent_id: str) -> None:
        await self.get(agent_id)
        del self.agents[agent_id]

    async def messages(self, agent_id: str) -> list[ChatMessage]:
        await self.get(agent_id)
        tool = ToolCall(name="sys_os_shell", input='{"command": "ls"}', output="a.md")
        return [
            ChatMessage(id="u1", role="user", text="hi", created_at=3),
            ChatMessage(id="call1", role="tool", text="", tool=tool),
            HELLO,
        ]

    async def send(self, agent_id: str, text: str) -> str:
        await self.get(agent_id)
        self.sent.append((agent_id, text))
        return "u2"

    async def interrupt(self, agent_id: str) -> None:
        await self.get(agent_id)
        self.interrupted.append(agent_id)

    async def events(self, agent_id: str) -> AsyncIterator[ChatEvent]:
        assert agent_id in self.agents
        yield StatusChanged(status="running")
        yield KeepAlive()
        yield ReasoningDelta(delta="Hmm")
        yield ToolOutput(call_id="call1", output="a.md")
        yield UsageChanged(Usage(context_tokens=10, context_window=100, cost_usd=0.5))
        yield TextDelta(delta="Hel")
        yield MessageDone(HELLO)


class Started(TestClient):
    """A client whose started app uses fake agents."""

    def __init__(
        self,
        agents: FakeAgents,
        *,
        max_workers: int = 5,
        workspace: Path | None = None,
        base_url: str = "http://127.0.0.1:8000",
    ) -> None:
        workspace = workspace or Path(tempfile.mkdtemp())
        config = AppConfig(
            workspace=workspace,
            config_dir=Path(tempfile.mkdtemp()),
            max_workers=max_workers,
            omnigent=OmnigentEmulator().transports(),
        )
        super().__init__(create_app(config), base_url=base_url)
        self.agents = agents

    def __enter__(self) -> Self:
        super().__enter__()
        self.app.state.services.agents = self.agents  # ty: ignore[missing-attribute]
        return self


def client_with(agents: FakeAgents, **options: Any) -> Started:  # noqa: ANN401
    return Started(agents, **options)


def test_list_harnesses_and_models() -> None:
    with client_with(FakeAgents()) as client:
        assert client.get("/api/harnesses").json() == [
            {
                "id": "claude-native",
                "status": "ready",
                "label": None,
                "efforts": ["low", "high"],
            }
        ]
        models = client.get("/api/harnesses/claude-native/models").json()
        bad = client.get("/api/harnesses/bad/models")
    assert models == [
        {"id": "claude-opus-5-5", "name": "Opus", "default": True, "efforts": ["high"]}
    ]
    assert bad.status_code == HTTPStatus.BAD_REQUEST
    assert bad.json() == {"detail": "unknown harness"}


def test_unknown_agent_is_404() -> None:
    with client_with(FakeAgents()) as client:
        responses = [
            client.get("/api/agents/nope"),
            client.patch("/api/agents/nope", json={"name": "x"}),
            client.delete("/api/agents/nope"),
            client.get("/api/agents/nope/messages"),
            client.post("/api/agents/nope/messages", json={"text": "hi"}),
            client.get("/api/agents/nope/stream"),
        ]
    assert [r.status_code for r in responses] == [HTTPStatus.NOT_FOUND] * 6
    assert responses[0].json() == {"detail": "no agent with id 'nope'"}


def test_create_list_and_get() -> None:
    with client_with(FakeAgents()) as client:
        assert client.get("/api/agents").json() == []
        first = client.post(
            "/api/agents",
            json={"role": "coordinator", "harness": "claude-native", "name": "One"},
        )
        second = client.post(
            "/api/agents",
            json={
                "role": "worker",
                "harness": "claude-sdk",
                "name": "Two",
                "model": "haiku",
                "effort": "high",
            },
        )
        listed = client.get("/api/agents").json()
        got = client.get("/api/agents/c2").json()
        workers = client.get("/api/agents?role=worker").json()
        bad_role = client.get("/api/agents?role=dashboard")
        no_name = client.post(
            "/api/agents", json={"role": "worker", "harness": "claude-native"}
        )
        no_role = client.post(
            "/api/agents", json={"harness": "claude-native", "name": "X"}
        )
    assert first.status_code == HTTPStatus.CREATED
    assert first.json() == {
        "id": "c1",
        "role": "coordinator",
        "name": "One",
        "harness": "claude-native",
        "model": None,
        "effort": None,
        "status": "idle",
        "created_at": 100,
        "schedule": {"enabled": False, "every_minutes": 30},
        "usage": None,
    }
    assert second.json()["harness"] == "claude-sdk"
    assert second.json()["effort"] == "high"
    assert [c["name"] for c in listed] == ["One", "Two"]
    assert got["model"] == "haiku"
    assert [a["id"] for a in workers] == ["c2"]
    assert bad_role.status_code == HTTPStatus.BAD_REQUEST
    assert "unknown role 'dashboard'" in bad_role.json()["detail"]
    assert no_name.status_code == HTTPStatus.UNPROCESSABLE_CONTENT
    assert no_role.status_code == HTTPStatus.UNPROCESSABLE_CONTENT


def test_rename_and_change_model() -> None:
    fake = FakeAgents(info(model="opus"))
    with client_with(fake) as client:
        renamed = client.patch("/api/agents/c1", json={"name": "Main"}).json()
        changed = client.patch("/api/agents/c1", json={"model": "haiku"}).json()
        reset = client.patch("/api/agents/c1", json={"model": None}).json()
        empty = client.patch("/api/agents/c1", json={"name": ""})
    assert (renamed["name"], renamed["model"]) == ("Main", "opus")
    assert (changed["name"], changed["model"]) == ("Main", "haiku")
    assert reset["model"] is None
    assert empty.status_code == HTTPStatus.UNPROCESSABLE_CONTENT


def test_change_effort() -> None:
    fake = FakeAgents(info())
    with client_with(fake) as client:
        changed = client.patch("/api/agents/c1", json={"effort": "high"}).json()
        renamed = client.patch("/api/agents/c1", json={"name": "Main"}).json()
        reset = client.patch("/api/agents/c1", json={"effort": None}).json()
    assert changed["effort"] == "high"
    assert renamed["effort"] == "high"
    assert reset["effort"] is None


def test_delete() -> None:
    fake = FakeAgents(info("c1"), info("c2"))
    with client_with(fake) as client:
        response = client.delete("/api/agents/c1")
        listed = client.get("/api/agents").json()
    assert response.status_code == HTTPStatus.NO_CONTENT
    assert [c["id"] for c in listed] == ["c2"]


def test_list_messages() -> None:
    with client_with(FakeAgents(info())) as client:
        response = client.get("/api/agents/c1/messages")
    assert response.json() == [
        {"id": "u1", "role": "user", "text": "hi", "created_at": 3, "tool": None},
        {
            "id": "call1",
            "role": "tool",
            "text": "",
            "created_at": None,
            "tool": {
                "name": "sys_os_shell",
                "input": '{"command": "ls"}',
                "output": "a.md",
            },
        },
        {
            "id": "a1",
            "role": "assistant",
            "text": "Hello",
            "created_at": None,
            "tool": None,
        },
    ]


def test_interrupt() -> None:
    fake = FakeAgents(info())
    with client_with(fake) as client:
        response = client.post("/api/agents/c1/interrupt")
        missing = client.post("/api/agents/nope/interrupt")
    assert response.status_code == HTTPStatus.NO_CONTENT
    assert fake.interrupted == ["c1"]
    assert missing.status_code == HTTPStatus.NOT_FOUND


def test_send_message() -> None:
    fake = FakeAgents(info())
    with client_with(fake) as client:
        response = client.post("/api/agents/c1/messages", json={"text": "hello"})
        empty = client.post("/api/agents/c1/messages", json={"text": ""})
    assert response.status_code == HTTPStatus.ACCEPTED
    assert response.json() == {"id": "u2"}
    assert fake.sent == [("c1", "hello")]
    assert empty.status_code == HTTPStatus.UNPROCESSABLE_CONTENT


def test_stream_sends_server_sent_events() -> None:
    with client_with(FakeAgents(info())) as client:
        response = client.get("/api/agents/c1/stream")
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.text == (
        ": connected\n\n"
        'event: status\ndata: {"status": "running", "error": null}\n\n'
        ": keepalive\n\n"
        'event: reasoning_delta\ndata: {"delta": "Hmm"}\n\n'
        'event: tool_output\ndata: {"call_id": "call1", "output": "a.md"}\n\n'
        "event: usage\ndata: "
        '{"context_tokens": 10, "context_window": 100, "cost_usd": 0.5}\n\n'
        'event: text_delta\ndata: {"delta": "Hel"}\n\n'
        'event: message\ndata: {"id": "a1", "role": "assistant", "text": "Hello", '
        '"created_at": null, "tool": null}\n\n'
    )


def test_schedule_on_create_and_update() -> None:
    with client_with(FakeAgents()) as client:
        worker = client.post(
            "/api/agents",
            json={"role": "worker", "harness": "claude-native", "name": "W"},
        ).json()
        coordinator = client.post(
            "/api/agents",
            json={
                "role": "coordinator",
                "harness": "claude-native",
                "name": "C",
                "schedule": {"every_minutes": 45},
            },
        ).json()
        off = client.patch(
            f"/api/agents/{worker['id']}", json={"schedule": {"enabled": False}}
        ).json()
        changed = client.patch(
            f"/api/agents/{worker['id']}",
            json={"schedule": {"enabled": True, "every_minutes": 10}},
        ).json()
        too_long = client.patch(
            f"/api/agents/{worker['id']}", json={"schedule": {"every_minutes": 2000}}
        )
    assert worker["schedule"] == {"enabled": True, "every_minutes": 30}
    # The coordinator starts off, even with minutes.
    assert coordinator["schedule"] == {"enabled": False, "every_minutes": 45}
    assert off["schedule"] == {"enabled": False, "every_minutes": 30}
    assert changed["schedule"] == {"enabled": True, "every_minutes": 10}
    assert too_long.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
