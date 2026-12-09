from __future__ import annotations

import dataclasses
from http import HTTPStatus
from typing import TYPE_CHECKING

from fastapi.testclient import TestClient
from open_crypto_agent.app import app
from open_crypto_agent.coordinator import (
    ChatEvent,
    ChatMessage,
    CoordinatorError,
    CoordinatorInfo,
    Harness,
    KeepAlive,
    MessageDone,
    Model,
    NoCoordinatorError,
    StatusChanged,
    TextDelta,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

HELLO = ChatMessage(id="a1", role="assistant", text="Hello")


def info(coordinator_id: str = "c1", **changes: object) -> CoordinatorInfo:
    base = CoordinatorInfo(
        id=coordinator_id,
        name="Claude Code coordinator",
        harness="claude-native",
        model=None,
        status="idle",
        created_at=100,
    )
    return dataclasses.replace(base, **changes)  # type: ignore[arg-type]


class FakeCoordinators:
    def __init__(self, *coordinators: CoordinatorInfo) -> None:
        self.coordinators = {c.id: c for c in coordinators}
        self.sent: list[tuple[str, str]] = []

    async def harnesses(self) -> list[Harness]:
        return [Harness(id="claude-native", status="ready", efforts=("low", "high"))]

    async def models(self, harness: str) -> list[Model]:
        if harness == "bad":
            msg = "unknown harness"
            raise CoordinatorError(msg)
        return [
            Model(id="claude-opus-5-5", name="Opus", default=True, efforts=("high",))
        ]

    async def list_all(self) -> list[CoordinatorInfo]:
        return list(self.coordinators.values())

    async def get(self, coordinator_id: str) -> CoordinatorInfo:
        if coordinator_id not in self.coordinators:
            raise NoCoordinatorError(coordinator_id)
        return self.coordinators[coordinator_id]

    async def create(
        self, harness: str, model: str | None, name: str, effort: str | None = None
    ) -> CoordinatorInfo:
        new = info(
            f"c{len(self.coordinators) + 1}",
            harness=harness,
            model=model,
            effort=effort,
        )
        new = dataclasses.replace(new, name=name)
        self.coordinators[new.id] = new
        return new

    async def rename(self, coordinator_id: str, name: str) -> CoordinatorInfo:
        current = await self.get(coordinator_id)
        self.coordinators[coordinator_id] = dataclasses.replace(current, name=name)
        return self.coordinators[coordinator_id]

    async def set_model(
        self, coordinator_id: str, model: str | None
    ) -> CoordinatorInfo:
        current = await self.get(coordinator_id)
        self.coordinators[coordinator_id] = dataclasses.replace(current, model=model)
        return self.coordinators[coordinator_id]

    async def set_effort(
        self, coordinator_id: str, effort: str | None
    ) -> CoordinatorInfo:
        current = await self.get(coordinator_id)
        self.coordinators[coordinator_id] = dataclasses.replace(current, effort=effort)
        return self.coordinators[coordinator_id]

    async def delete(self, coordinator_id: str) -> None:
        await self.get(coordinator_id)
        del self.coordinators[coordinator_id]

    async def messages(self, coordinator_id: str) -> list[ChatMessage]:
        await self.get(coordinator_id)
        return [ChatMessage(id="u1", role="user", text="hi", created_at=3), HELLO]

    async def send(self, coordinator_id: str, text: str) -> str:
        await self.get(coordinator_id)
        self.sent.append((coordinator_id, text))
        return "u2"

    async def events(self, coordinator_id: str) -> AsyncIterator[ChatEvent]:
        assert coordinator_id in self.coordinators
        yield StatusChanged(status="running")
        yield KeepAlive()
        yield TextDelta(delta="Hel")
        yield MessageDone(HELLO)


def client_with(coordinators: FakeCoordinators) -> TestClient:
    app.state.coordinators = coordinators
    return TestClient(app)


def test_list_harnesses_and_models() -> None:
    with client_with(FakeCoordinators()) as client:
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


def test_unknown_coordinator_is_404() -> None:
    with client_with(FakeCoordinators()) as client:
        responses = [
            client.get("/api/coordinators/nope"),
            client.patch("/api/coordinators/nope", json={"name": "x"}),
            client.delete("/api/coordinators/nope"),
            client.get("/api/coordinators/nope/messages"),
            client.post("/api/coordinators/nope/messages", json={"text": "hi"}),
            client.get("/api/coordinators/nope/stream"),
        ]
    assert [r.status_code for r in responses] == [HTTPStatus.NOT_FOUND] * 6
    assert responses[0].json() == {"detail": "no coordinator with id 'nope'"}


def test_create_list_and_get() -> None:
    with client_with(FakeCoordinators()) as client:
        assert client.get("/api/coordinators").json() == []
        first = client.post(
            "/api/coordinators", json={"harness": "claude-native", "name": "One"}
        )
        second = client.post(
            "/api/coordinators",
            json={
                "harness": "claude-sdk",
                "name": "Two",
                "model": "haiku",
                "effort": "high",
            },
        )
        listed = client.get("/api/coordinators").json()
        got = client.get("/api/coordinators/c2").json()
        no_name = client.post("/api/coordinators", json={"harness": "claude-native"})
    assert first.status_code == HTTPStatus.CREATED
    assert first.json() == {
        "id": "c1",
        "name": "One",
        "harness": "claude-native",
        "model": None,
        "effort": None,
        "status": "idle",
        "created_at": 100,
    }
    assert second.json()["harness"] == "claude-sdk"
    assert second.json()["effort"] == "high"
    assert [c["name"] for c in listed] == ["One", "Two"]
    assert got["model"] == "haiku"
    assert no_name.status_code == HTTPStatus.UNPROCESSABLE_CONTENT


def test_rename_and_change_model() -> None:
    fake = FakeCoordinators(info(model="opus"))
    with client_with(fake) as client:
        renamed = client.patch("/api/coordinators/c1", json={"name": "Main"}).json()
        changed = client.patch("/api/coordinators/c1", json={"model": "haiku"}).json()
        reset = client.patch("/api/coordinators/c1", json={"model": None}).json()
        empty = client.patch("/api/coordinators/c1", json={"name": ""})
    assert (renamed["name"], renamed["model"]) == ("Main", "opus")
    assert (changed["name"], changed["model"]) == ("Main", "haiku")
    assert reset["model"] is None
    assert empty.status_code == HTTPStatus.UNPROCESSABLE_CONTENT


def test_change_effort() -> None:
    fake = FakeCoordinators(info())
    with client_with(fake) as client:
        changed = client.patch("/api/coordinators/c1", json={"effort": "high"}).json()
        renamed = client.patch("/api/coordinators/c1", json={"name": "Main"}).json()
        reset = client.patch("/api/coordinators/c1", json={"effort": None}).json()
    assert changed["effort"] == "high"
    assert renamed["effort"] == "high"
    assert reset["effort"] is None


def test_delete() -> None:
    fake = FakeCoordinators(info("c1"), info("c2"))
    with client_with(fake) as client:
        response = client.delete("/api/coordinators/c1")
        listed = client.get("/api/coordinators").json()
    assert response.status_code == HTTPStatus.NO_CONTENT
    assert [c["id"] for c in listed] == ["c2"]


def test_list_messages() -> None:
    with client_with(FakeCoordinators(info())) as client:
        response = client.get("/api/coordinators/c1/messages")
    assert response.json() == [
        {"id": "u1", "role": "user", "text": "hi", "created_at": 3},
        {"id": "a1", "role": "assistant", "text": "Hello", "created_at": None},
    ]


def test_send_message() -> None:
    fake = FakeCoordinators(info())
    with client_with(fake) as client:
        response = client.post("/api/coordinators/c1/messages", json={"text": "hello"})
        empty = client.post("/api/coordinators/c1/messages", json={"text": ""})
    assert response.status_code == HTTPStatus.ACCEPTED
    assert response.json() == {"id": "u2"}
    assert fake.sent == [("c1", "hello")]
    assert empty.status_code == HTTPStatus.UNPROCESSABLE_CONTENT


def test_stream_sends_server_sent_events() -> None:
    with client_with(FakeCoordinators(info())) as client:
        response = client.get("/api/coordinators/c1/stream")
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.text == (
        ": connected\n\n"
        'event: status\ndata: {"status": "running", "error": null}\n\n'
        ": keepalive\n\n"
        'event: text_delta\ndata: {"delta": "Hel"}\n\n'
        'event: message\ndata: {"id": "a1", "role": "assistant", "text": "Hello", '
        '"created_at": null}\n\n'
    )
