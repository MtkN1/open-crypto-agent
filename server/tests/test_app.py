from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING

from fastapi.testclient import TestClient
from open_crypto_agent.app import app
from open_crypto_agent.coordinator import (
    ChatEvent,
    ChatMessage,
    CoordinatorError,
    CoordinatorExistsError,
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
INFO = CoordinatorInfo(
    session_id="s1", harness="claude-native", model=None, status="idle"
)


class FakeCoordinator:
    def __init__(self, *, exists: bool = True) -> None:
        self.exists = exists
        self.sent: list[str] = []
        self.created: list[tuple[str, str | None]] = []
        self.model: str | None = None

    async def harnesses(self) -> list[Harness]:
        return [Harness(id="claude-native", status="ready")]

    async def models(self, harness: str) -> list[Model]:
        if harness == "bad":
            msg = "unknown harness"
            raise CoordinatorError(msg)
        return [Model(id="claude-opus-5-5", name="Opus", default=True)]

    async def info(self) -> CoordinatorInfo | None:
        return (
            CoordinatorInfo("s1", "claude-native", self.model, "idle")
            if self.exists
            else None
        )

    async def create(self, harness: str, model: str | None) -> CoordinatorInfo:
        if self.exists:
            raise CoordinatorExistsError
        self.created.append((harness, model))
        self.exists = True
        self.model = model
        return CoordinatorInfo("s1", harness, model, "idle")

    async def set_model(self, model: str | None) -> CoordinatorInfo:
        if not self.exists:
            raise NoCoordinatorError
        self.model = model
        return CoordinatorInfo("s1", "claude-native", model, "idle")

    async def messages(self) -> list[ChatMessage]:
        return [ChatMessage(id="u1", role="user", text="hi", created_at=3), HELLO]

    async def send(self, text: str) -> str:
        if not self.exists:
            raise NoCoordinatorError
        self.sent.append(text)
        return "u2"

    async def events(self) -> AsyncIterator[ChatEvent]:
        yield StatusChanged(status="running")
        yield KeepAlive()
        yield TextDelta(delta="Hel")
        yield MessageDone(HELLO)


def client_with(coordinator: FakeCoordinator) -> TestClient:
    app.state.coordinator = coordinator
    return TestClient(app)


def test_list_harnesses_and_models() -> None:
    with client_with(FakeCoordinator()) as client:
        assert client.get("/api/harnesses").json() == [
            {"id": "claude-native", "status": "ready", "label": None}
        ]
        models = client.get("/api/harnesses/claude-native/models").json()
        bad = client.get("/api/harnesses/bad/models")
    assert models == [{"id": "claude-opus-5-5", "name": "Opus", "default": True}]
    assert bad.status_code == HTTPStatus.BAD_REQUEST
    assert bad.json() == {"detail": "unknown harness"}


def test_no_coordinator_yet() -> None:
    with client_with(FakeCoordinator(exists=False)) as client:
        assert client.get("/api/coordinator").status_code == HTTPStatus.NOT_FOUND
        response = client.post("/api/coordinator/messages", json={"text": "hi"})
        assert response.status_code == HTTPStatus.NOT_FOUND
        assert client.get("/api/coordinator/stream").status_code == HTTPStatus.NOT_FOUND


def test_create_then_change_model() -> None:
    coordinator = FakeCoordinator(exists=False)
    with client_with(coordinator) as client:
        created = client.post("/api/coordinator", json={"harness": "claude-native"})
        again = client.post("/api/coordinator", json={"harness": "claude-native"})
        patched = client.patch("/api/coordinator", json={"model": "claude-haiku-5-5"})
        current = client.get("/api/coordinator").json()
    assert created.status_code == HTTPStatus.CREATED
    assert created.json() == {
        "session_id": "s1",
        "harness": "claude-native",
        "model": None,
        "status": "idle",
    }
    assert coordinator.created == [("claude-native", None)]
    assert again.status_code == HTTPStatus.CONFLICT
    assert patched.json()["model"] == "claude-haiku-5-5"
    assert current["model"] == "claude-haiku-5-5"


def test_list_messages() -> None:
    with client_with(FakeCoordinator()) as client:
        response = client.get("/api/coordinator/messages")
    assert response.json() == [
        {"id": "u1", "role": "user", "text": "hi", "created_at": 3},
        {"id": "a1", "role": "assistant", "text": "Hello", "created_at": None},
    ]


def test_send_message() -> None:
    coordinator = FakeCoordinator()
    with client_with(coordinator) as client:
        response = client.post("/api/coordinator/messages", json={"text": "hello"})
        empty = client.post("/api/coordinator/messages", json={"text": ""})
    assert response.status_code == HTTPStatus.ACCEPTED
    assert response.json() == {"id": "u2"}
    assert coordinator.sent == ["hello"]
    assert empty.status_code == HTTPStatus.UNPROCESSABLE_CONTENT


def test_stream_sends_server_sent_events() -> None:
    with client_with(FakeCoordinator()) as client:
        response = client.get("/api/coordinator/stream")
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.text == (
        ": connected\n\n"
        'event: status\ndata: {"status": "running", "error": null}\n\n'
        ": keepalive\n\n"
        'event: text_delta\ndata: {"delta": "Hel"}\n\n'
        'event: message\ndata: {"id": "a1", "role": "assistant", "text": "Hello", '
        '"created_at": null}\n\n'
    )
