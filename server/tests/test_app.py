from http import HTTPStatus
from typing import TYPE_CHECKING

from fastapi.testclient import TestClient
from open_crypto_agent.app import app
from open_crypto_agent.main_chat import (
    ChatEvent,
    ChatMessage,
    MessageDone,
    StatusChanged,
    TextDelta,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

HELLO = ChatMessage(id="a1", role="assistant", text="Hello")


class FakeChat:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def messages(self) -> list[ChatMessage]:
        return [ChatMessage(id="u1", role="user", text="hi", created_at=3), HELLO]

    async def send(self, text: str) -> str:
        self.sent.append(text)
        return "u2"

    async def events(self) -> AsyncIterator[ChatEvent]:
        yield StatusChanged(status="running")
        yield TextDelta(delta="Hel")
        yield MessageDone(HELLO)


def client_with(chat: FakeChat) -> TestClient:
    app.state.chat = chat
    return TestClient(app)


def test_list_messages() -> None:
    with client_with(FakeChat()) as client:
        response = client.get("/api/main/messages")
    assert response.json() == [
        {"id": "u1", "role": "user", "text": "hi", "created_at": 3},
        {"id": "a1", "role": "assistant", "text": "Hello", "created_at": None},
    ]


def test_send_message() -> None:
    chat = FakeChat()
    with client_with(chat) as client:
        response = client.post("/api/main/messages", json={"text": "hello"})
    assert response.status_code == HTTPStatus.ACCEPTED
    assert response.json() == {"id": "u2"}
    assert chat.sent == ["hello"]


def test_send_rejects_empty_text() -> None:
    with client_with(FakeChat()) as client:
        response = client.post("/api/main/messages", json={"text": ""})
    assert response.status_code == HTTPStatus.UNPROCESSABLE_CONTENT


def test_stream_sends_server_sent_events() -> None:
    with client_with(FakeChat()) as client:
        response = client.get("/api/main/stream")
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.text == (
        'event: status\ndata: {"status": "running", "error": null}\n\n'
        'event: text_delta\ndata: {"delta": "Hel"}\n\n'
        'event: message\ndata: {"id": "a1", "role": "assistant", "text": "Hello", '
        '"created_at": null}\n\n'
    )
