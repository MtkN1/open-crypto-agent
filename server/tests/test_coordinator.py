import io
import json
import tarfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import httpx2
import pytest
from omnigent_client import OmnigentClient
from open_crypto_agent.coordinator import (
    ChatMessage,
    Coordinator,
    CoordinatorError,
    CoordinatorExistsError,
    Harness,
    KeepAlive,
    MessageDone,
    Model,
    NoCoordinatorError,
    StatusChanged,
    TextDelta,
    bundle_agent,
    harness_status,
    item_to_message,
    stream_event_to_chat_event,
)

REPO_AGENT_DIR = Path(__file__).resolve().parents[2] / "agents" / "coordinator"
AGENT_ID = "agent1"
BASE_URL = "http://omnigent.test"

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def make_agent_dir(tmp_path: Path) -> Path:
    (tmp_path / "config.yaml").write_text("spec_version: 1\nname: coordinator\n")
    (tmp_path / "AGENTS.md").write_text("Be nice.\n")
    return tmp_path


def read_bundle(bundle: bytes) -> dict[str, str]:
    with tarfile.open(fileobj=io.BytesIO(bundle), mode="r:gz") as tar:
        files = {}
        for member in tar.getmembers():
            extracted = tar.extractfile(member)
            assert extracted is not None
            files[member.name] = extracted.read().decode()
        return files


def test_bundle_sets_the_harness(tmp_path: Path) -> None:
    files = read_bundle(bundle_agent(make_agent_dir(tmp_path), "claude-native"))
    assert sorted(files) == ["AGENTS.md", "config.yaml"]
    assert files["config.yaml"] == (
        "spec_version: 1\nname: coordinator\n\n"
        "executor:\n  type: omnigent\n  config:\n    harness: claude-native\n"
    )


def test_bundle_needs_config(tmp_path: Path) -> None:
    with pytest.raises(CoordinatorError):
        bundle_agent(tmp_path, "claude-sdk")


def test_bundle_rejects_an_executor_in_config(tmp_path: Path) -> None:
    (tmp_path / "config.yaml").write_text(
        "name: coordinator\nexecutor:\n  type: omnigent\n"
    )
    with pytest.raises(CoordinatorError, match="executor"):
        bundle_agent(tmp_path, "claude-sdk")


def test_repo_agent_has_no_harness() -> None:
    config = (REPO_AGENT_DIR / "config.yaml").read_text()
    assert "\nname: coordinator\n" in config
    assert "\nexecutor:" not in config
    assert (REPO_AGENT_DIR / "AGENTS.md").is_file()


def test_harness_status() -> None:
    readiness = {"a": True, "b": "needs-auth", "c": False}
    assert harness_status(readiness["a"]) == "ready"
    assert harness_status(readiness["b"]) == "needs-auth"
    assert harness_status(readiness["c"]) == "unavailable"
    assert harness_status(readiness.get("d")) == "unavailable"


def test_user_and_assistant_messages() -> None:
    user = {
        "id": "i1",
        "type": "message",
        "created_at": 5,
        "data": {
            "role": "user",
            "content": [{"type": "input_text", "text": "hi"}],
            "user_authored": True,
        },
    }
    parts = [
        {"type": "output_text", "text": "Hel"},
        {"type": "output_text", "text": "lo"},
    ]
    answer = {
        "id": "i2",
        "type": "message",
        "data": {"role": "assistant", "content": parts},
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
    note = {"role": "user", "content": "[System: model changed to x]"}
    assert item_to_message({"id": "n", "type": "message", "data": note}) is None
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

    error = SimpleNamespace(code="auth", message="Not logged in")
    failed = SimpleNamespace(type="session.status", status="failed", error=error)
    assert stream_event_to_chat_event(failed) == StatusChanged(
        "failed", "Not logged in"
    )

    idle = SimpleNamespace(type="session.status", status="idle", error=None)
    assert stream_event_to_chat_event(idle) == StatusChanged(status="idle")

    beat = SimpleNamespace(type="session.heartbeat")
    assert stream_event_to_chat_event(beat) == KeepAlive()

    presence = SimpleNamespace(type="session.presence")
    assert stream_event_to_chat_event(presence) is None


def session_row(
    session_id: str, labels: dict[str, str], **extra: object
) -> dict[str, object]:
    return {
        "id": session_id,
        "agent_id": AGENT_ID,
        "status": "idle",
        "created_at": 1,
        "updated_at": 1,
        "labels": labels,
        "harness": "claude-native",
        **extra,
    }


COORDINATOR_LABELS = {"oca.role": "coordinator"}


class FakeOmnigent:
    def __init__(
        self, sessions: list[dict[str, object]], *, hosts: bool = True
    ) -> None:
        self.sessions = sessions
        self.hosts = hosts
        self.installed: list[dict[str, str]] = []
        self.created: list[dict[str, Any]] = []
        self.patched: list[dict[str, Any]] = []
        self.posted: list[dict[str, Any]] = []
        self.model: str | None = None

    def route(  # noqa: C901, PLR0911 - one branch per route.
        self, method: str, path: str, content: bytes
    ) -> tuple[int, Any]:
        route = (method, path)
        if route == ("GET", "/v1/agents"):
            agents = [
                {
                    "name": "claude-native-ui",
                    "harness": "claude-native",
                    "builtin": True,
                },
                {"name": "debby", "harness": "claude-sdk", "builtin": True},
                {"name": "polly", "harness": "claude-sdk", "builtin": True},
                {"name": "mine", "harness": "codex", "builtin": False},
            ]
            return 200, ({"data": agents, "has_more": False})
        if route == ("GET", "/v1/harnesses"):
            rows = [{"id": "claude-sdk", "label": "Claude SDK"}, {"id": "codex"}]
            return 200, ({"data": rows, "setup_steps": {}})
        if route == ("POST", "/v1/agents"):
            self.installed.append(read_bundle(_bundle_from(content)))
            return 200, ({"id": AGENT_ID, "name": "coordinator"})
        if route == ("GET", "/v1/hosts"):
            host = {
                "host_id": "h1",
                "status": "online",
                "configured_harnesses": {
                    "claude-native": True,
                    "claude-sdk": "needs-auth",
                },
            }
            return 200, ({"hosts": [host] if self.hosts else []})
        if route == ("GET", "/v1/hosts/h1/harnesses/claude-native/model-options"):
            rows = [
                {
                    "id": "opus",
                    "model": "claude-opus-5-5",
                    "displayName": "Opus",
                    "isDefault": True,
                },
                {"id": "haiku", "model": "claude-haiku-5-5", "displayName": "Haiku"},
            ]
            return 200, ({"models": rows})
        if route == ("GET", "/v1/sessions"):
            return 200, ({"data": self.sessions})
        if route == ("POST", "/v1/sessions"):
            self.created.append(json.loads(content))
            self.sessions = [session_row("new", COORDINATOR_LABELS)]
            return 200, (self.sessions[0])
        if route[1] in {"/v1/sessions/s1", "/v1/sessions/new"} and method == "PATCH":
            self.patched.append(json.loads(content))
            self.model = self.patched[-1]["model_override"]
            return 200, (session_row("s1", COORDINATOR_LABELS))
        if route[1] in {"/v1/sessions/s1", "/v1/sessions/new"}:
            items = [
                {
                    "id": "i1",
                    "type": "message",
                    "data": {"role": "user", "content": "hi", "user_authored": True},
                },
                {"id": "t1", "type": "function_call", "data": {}},
            ]
            session_id = route[1].rsplit("/", 1)[1]
            row = session_row(session_id, COORDINATOR_LABELS, model_override=self.model)
            return 200, (row | {"items": items})
        if route == ("POST", "/v1/sessions/s1/events"):
            self.posted.append(json.loads(content))
            return 202, ({"queued": True, "item_id": "i9"})
        return 404, ({"error": {"message": f"no route {route}"}})

    def handle(self, request: httpx.Request) -> httpx.Response:
        status, body = self.route(request.method, request.url.path, request.content)
        return httpx.Response(status, json=body)

    def handle2(self, request: httpx2.Request) -> httpx2.Response:
        status, body = self.route(request.method, request.url.path, request.read())
        return httpx2.Response(status, json=body)


def _bundle_from(body: bytes) -> bytes:
    start = body.index(b"\r\n\r\n") + 4
    end = body.rindex(b"\r\n--")
    return body[start:end]


def make_coordinator(
    fake: FakeOmnigent, agent_dir: Path
) -> tuple[Coordinator, OmnigentClient]:
    client = OmnigentClient(
        base_url=BASE_URL, transport=httpx.MockTransport(fake.handle)
    )
    coordinator = Coordinator(
        client,
        base_url=BASE_URL,
        agent_dir=agent_dir,
        workspace="/w",
        transport=httpx2.MockTransport(fake.handle2),
    )
    return coordinator, client


async def test_harnesses_come_from_builtin_agents(tmp_path: Path) -> None:
    coordinator, client = make_coordinator(FakeOmnigent([]), make_agent_dir(tmp_path))
    async with client:
        assert await coordinator.harnesses() == [
            Harness(id="claude-native", status="ready"),
            Harness(id="claude-sdk", status="needs-auth", label="Claude SDK"),
        ]


async def test_models(tmp_path: Path) -> None:
    coordinator, client = make_coordinator(FakeOmnigent([]), make_agent_dir(tmp_path))
    async with client:
        assert await coordinator.models("claude-native") == [
            Model(id="claude-opus-5-5", name="Opus", default=True),
            Model(id="claude-haiku-5-5", name="Haiku"),
        ]
        assert await coordinator.models("open-responses") == []


async def test_info_is_none_before_create(tmp_path: Path) -> None:
    fake = FakeOmnigent([session_row("other", {})])
    coordinator, client = make_coordinator(fake, make_agent_dir(tmp_path))
    async with client:
        assert await coordinator.info() is None
        with pytest.raises(NoCoordinatorError):
            await coordinator.send("hi")


async def test_create(tmp_path: Path) -> None:
    fake = FakeOmnigent([])
    coordinator, client = make_coordinator(fake, make_agent_dir(tmp_path))
    async with client:
        info = await coordinator.create("claude-native", "claude-haiku-5-5")
    assert "harness: claude-native" in fake.installed[0]["config.yaml"]
    assert fake.created[0]["agent_id"] == AGENT_ID
    assert fake.created[0]["host_id"] == "h1"
    assert fake.created[0]["labels"] == COORDINATOR_LABELS
    assert fake.patched == [{"model_override": "claude-haiku-5-5", "silent": True}]
    assert info.session_id == "new"
    assert info.model == "claude-haiku-5-5"


async def test_create_rejects_an_unknown_harness(tmp_path: Path) -> None:
    fake = FakeOmnigent([])
    coordinator, client = make_coordinator(fake, make_agent_dir(tmp_path))
    async with client:
        with pytest.raises(CoordinatorError, match="unknown harness"):
            await coordinator.create("codex", None)
    assert fake.installed == []


async def test_create_twice_fails(tmp_path: Path) -> None:
    fake = FakeOmnigent([session_row("s1", COORDINATOR_LABELS)])
    coordinator, client = make_coordinator(fake, make_agent_dir(tmp_path))
    async with client:
        with pytest.raises(CoordinatorExistsError):
            await coordinator.create("claude-native", None)


async def test_create_needs_a_host(tmp_path: Path) -> None:
    coordinator, client = make_coordinator(
        FakeOmnigent([], hosts=False), make_agent_dir(tmp_path)
    )
    async with client:
        with pytest.raises(CoordinatorError, match="omnigent start"):
            await coordinator.create("claude-native", None)


async def test_chat_with_an_existing_coordinator(tmp_path: Path) -> None:
    fake = FakeOmnigent(
        [session_row("other", {}), session_row("s1", COORDINATOR_LABELS)]
    )
    coordinator, client = make_coordinator(fake, make_agent_dir(tmp_path))
    async with client:
        info = await coordinator.info()
        assert info is not None
        assert (info.session_id, info.harness) == ("s1", "claude-native")
        assert await coordinator.messages() == [
            ChatMessage(id="i1", role="user", text="hi")
        ]
        assert await coordinator.send("hello") == "i9"
        assert (await coordinator.set_model(None)).session_id == "s1"
    assert fake.posted[0]["data"]["content"] == [
        {"type": "input_text", "text": "hello"}
    ]
