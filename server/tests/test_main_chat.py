import io
import json
import tarfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from omnigent_client import OmnigentClient
from open_crypto_agent.main_chat import (
    ChatMessage,
    MainChat,
    MainChatError,
    MessageDone,
    StatusChanged,
    TextDelta,
    bundle_agent_dir,
    item_to_message,
    stream_event_to_chat_event,
)

REPO_AGENT_DIR = Path(__file__).resolve().parents[2] / "agents" / "main"
AGENT_ID = "agent1"
BASE_URL = "http://omnigent.test"

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def make_agent_dir(tmp_path: Path) -> Path:
    (tmp_path / "config.yaml").write_text("name: main\n")
    (tmp_path / "AGENTS.md").write_text("Be nice.\n")
    return tmp_path


def test_bundle_has_the_agent_files(tmp_path: Path) -> None:
    bundle = bundle_agent_dir(make_agent_dir(tmp_path))
    with tarfile.open(fileobj=io.BytesIO(bundle), mode="r:gz") as tar:
        assert sorted(tar.getnames()) == ["AGENTS.md", "config.yaml"]


def test_bundle_needs_config(tmp_path: Path) -> None:
    with pytest.raises(MainChatError):
        bundle_agent_dir(tmp_path)


def test_repo_main_agent_is_named_main() -> None:
    config = (REPO_AGENT_DIR / "config.yaml").read_text()
    assert "\nname: main\n" in config
    assert (REPO_AGENT_DIR / "AGENTS.md").is_file()


def test_user_and_assistant_messages() -> None:
    user = {
        "id": "i1",
        "type": "message",
        "created_at": 5,
        "data": {"role": "user", "content": [{"type": "input_text", "text": "hi"}]},
    }
    answer = {
        "id": "i2",
        "type": "message",
        "data": {
            "role": "assistant",
            "content": [
                {"type": "output_text", "text": "Hel"},
                {"type": "output_text", "text": "lo"},
            ],
        },
    }
    assert item_to_message(user) == ChatMessage(
        id="i1", role="user", text="hi", created_at=5
    )
    assert item_to_message(answer) == ChatMessage(
        id="i2", role="assistant", text="Hello"
    )


def test_error_item_is_an_error_message() -> None:
    item = {
        "id": "e1",
        "type": "error",
        "data": {"code": "x", "message": "Not logged in"},
    }
    assert item_to_message(item) == ChatMessage(
        id="e1", role="error", text="Not logged in"
    )


def test_other_items_are_hidden() -> None:
    assert item_to_message({"id": "t", "type": "function_call", "data": {}}) is None
    system = {"id": "s", "type": "message", "data": {"role": "system", "content": "x"}}
    assert item_to_message(system) is None


def test_stream_events() -> None:
    delta = SimpleNamespace(type="response.output_text.delta", delta="He")
    assert stream_event_to_chat_event(delta) == TextDelta(delta="He")

    item = {
        "id": "i",
        "type": "message",
        "data": {"role": "assistant", "content": "ok"},
    }
    done = SimpleNamespace(type="response.output_item.done", item=item)
    assert stream_event_to_chat_event(done) == MessageDone(
        ChatMessage(id="i", role="assistant", text="ok")
    )

    failed = SimpleNamespace(
        type="session.status", status="failed", error={"message": "boom"}
    )
    assert stream_event_to_chat_event(failed) == StatusChanged(
        status="failed", error="boom"
    )

    error = SimpleNamespace(code="auth", message="Not logged in")
    failed = SimpleNamespace(type="session.status", status="failed", error=error)
    assert stream_event_to_chat_event(failed) == StatusChanged(
        "failed", "Not logged in"
    )

    idle = SimpleNamespace(type="session.status", status="idle", error=None)
    assert stream_event_to_chat_event(idle) == StatusChanged(status="idle")

    beat = SimpleNamespace(type="session.heartbeat")
    assert stream_event_to_chat_event(beat) is None


def session_row(session_id: str, labels: dict[str, str]) -> dict[str, object]:
    return {
        "id": session_id,
        "agent_id": AGENT_ID,
        "status": "idle",
        "created_at": 1,
        "updated_at": 1,
        "labels": labels,
    }


class FakeOmnigent:
    def __init__(
        self, sessions: list[dict[str, object]], *, hosts: bool = True
    ) -> None:
        self.sessions = sessions
        self.hosts = hosts
        self.created: list[dict[str, object]] = []
        self.posted: list[dict[str, Any]] = []

    def handle(self, request: httpx.Request) -> httpx.Response:  # noqa: PLR0911 - one return per route.
        route = (request.method, request.url.path)
        if route == ("POST", "/v1/agents"):
            return httpx.Response(
                200, json={"id": AGENT_ID, "name": "main", "version": 1}
            )
        if route == ("GET", "/v1/sessions"):
            return httpx.Response(200, json={"data": self.sessions})
        if route == ("GET", "/v1/hosts"):
            host = {"host_id": "h1", "status": "online", "name": "vm"}
            return httpx.Response(200, json={"hosts": [host] if self.hosts else []})
        if route == ("POST", "/v1/sessions"):
            self.created.append(json.loads(request.content))
            return httpx.Response(200, json=session_row("new", {"oca.role": "main"}))
        if route == ("GET", "/v1/sessions/s1"):
            row = session_row("s1", {}) | {
                "items": [
                    {
                        "id": "i1",
                        "type": "message",
                        "data": {"role": "user", "content": "hi"},
                    },
                    {"id": "t1", "type": "function_call", "data": {}},
                ]
            }
            return httpx.Response(200, json=row)
        if route == ("POST", "/v1/sessions/s1/events"):
            self.posted.append(json.loads(request.content))
            return httpx.Response(202, json={"queued": True, "item_id": "i9"})
        return httpx.Response(404, json={"error": {"message": f"no route {route}"}})


def make_chat(fake: FakeOmnigent, agent_dir: Path) -> tuple[MainChat, OmnigentClient]:
    transport = httpx.MockTransport(fake.handle)
    client = OmnigentClient(base_url=BASE_URL, transport=transport)
    chat = MainChat(
        client,
        base_url=BASE_URL,
        agent_dir=agent_dir,
        workspace="/w",
        transport=transport,
    )
    return chat, client


async def test_ensure_reuses_the_main_session(tmp_path: Path) -> None:
    fake = FakeOmnigent(
        [session_row("other", {}), session_row("s1", {"oca.role": "main"})]
    )
    chat, client = make_chat(fake, make_agent_dir(tmp_path))
    async with client:
        assert await chat.ensure() == "s1"
    assert fake.created == []


async def test_ensure_creates_the_main_session(tmp_path: Path) -> None:
    fake = FakeOmnigent([session_row("other", {})])
    chat, client = make_chat(fake, make_agent_dir(tmp_path))
    async with client:
        assert await chat.ensure() == "new"
    assert fake.created[0]["agent_id"] == AGENT_ID
    assert fake.created[0]["host_id"] == "h1"
    assert fake.created[0]["labels"] == {"oca.role": "main"}


async def test_ensure_fails_without_a_host(tmp_path: Path) -> None:
    chat, client = make_chat(FakeOmnigent([], hosts=False), make_agent_dir(tmp_path))
    async with client:
        with pytest.raises(MainChatError, match="omnigent start"):
            await chat.ensure()


async def test_messages_and_send(tmp_path: Path) -> None:
    fake = FakeOmnigent([session_row("s1", {"oca.role": "main"})])
    chat, client = make_chat(fake, make_agent_dir(tmp_path))
    async with client:
        await chat.ensure()
        assert await chat.messages() == [ChatMessage(id="i1", role="user", text="hi")]
        assert await chat.send("hello") == "i9"
    assert fake.posted[0]["data"]["content"] == [
        {"type": "input_text", "text": "hello"}
    ]
