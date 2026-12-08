import json
from http import HTTPStatus
from typing import TYPE_CHECKING

from ag_ui.core import EventType
from fastapi.testclient import TestClient
from open_crypto_agent.app import app

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


class FakeAgent:
    def __init__(self, chunks: list[str], *, fail: bool = False) -> None:
        self.chunks = chunks
        self.fail = fail
        self.calls: list[tuple[str, str]] = []

    async def reply(self, thread_id: str, text: str) -> AsyncIterator[str]:
        self.calls.append((thread_id, text))
        for chunk in self.chunks:
            yield chunk
        if self.fail:
            msg = "omnigent is down"
            raise RuntimeError(msg)


def run(agent: FakeAgent, messages: list[dict[str, str]]) -> list[dict[str, object]]:
    app.state.agent = agent
    body = {"threadId": "t1", "runId": "r1", "messages": messages}
    with TestClient(app) as client:
        response = client.post("/agent", json=body)
    assert response.status_code == HTTPStatus.OK
    assert response.headers["content-type"].startswith("text/event-stream")
    return [
        json.loads(line.removeprefix("data: "))
        for line in response.text.splitlines()
        if line.startswith("data: ")
    ]


USER = {"id": "m1", "role": "user", "content": "hi"}


def test_streams_text_as_agui_events() -> None:
    agent = FakeAgent(["Hel", "lo"])
    events = run(agent, [USER])
    assert [e["type"] for e in events] == [
        EventType.RUN_STARTED,
        EventType.TEXT_MESSAGE_START,
        EventType.TEXT_MESSAGE_CONTENT,
        EventType.TEXT_MESSAGE_CONTENT,
        EventType.TEXT_MESSAGE_END,
        EventType.RUN_FINISHED,
    ]
    assert "".join(str(e["delta"]) for e in events if "delta" in e) == "Hello"
    assert agent.calls == [("t1", "hi")]


def test_sends_only_the_newest_user_message() -> None:
    agent = FakeAgent(["ok"])
    old = {"id": "m0", "role": "user", "content": "old"}
    answer = {"id": "a0", "role": "assistant", "content": "sure"}
    run(agent, [old, answer, USER])
    assert agent.calls == [("t1", "hi")]


def test_agent_error_ends_the_run_with_run_error() -> None:
    events = run(FakeAgent(["partial"], fail=True), [USER])
    assert events[-1]["type"] == EventType.RUN_ERROR
    assert events[-1]["message"] == "omnigent is down"


def test_no_user_message_is_a_run_error() -> None:
    events = run(FakeAgent(["x"]), [])
    assert [e["type"] for e in events] == [EventType.RUN_STARTED, EventType.RUN_ERROR]
