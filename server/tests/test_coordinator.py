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
    CoordinatorError,
    CoordinatorInfo,
    Coordinators,
    Harness,
    KeepAlive,
    MessageDone,
    Model,
    NoCoordinatorError,
    StatusChanged,
    TextDelta,
    agent_name,
    bundle_agent,
    harness_efforts,
    harness_status,
    item_to_message,
    stream_event_to_chat_event,
)

REPO_AGENT_DIR = Path(__file__).resolve().parents[2] / "agents" / "coordinator"
AGENT_ID = "agent1"
BASE_URL = "http://omnigent.test"
CLAUDE_EFFORTS = ("low", "medium", "high", "xhigh", "max")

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


def test_bundle_sets_the_harness_and_name(tmp_path: Path) -> None:
    files = read_bundle(bundle_agent(make_agent_dir(tmp_path), "claude-native"))
    assert sorted(files) == ["AGENTS.md", "config.yaml"]
    assert files["config.yaml"] == (
        "spec_version: 1\nname: coordinator-claude-native\n\n"
        "executor:\n  type: omnigent\n  config:\n    harness: claude-native\n"
    )


def test_agent_name_is_per_harness() -> None:
    assert agent_name("claude-sdk") == "coordinator-claude-sdk"


def test_bundle_needs_the_coordinator_name(tmp_path: Path) -> None:
    (tmp_path / "config.yaml").write_text("spec_version: 1\nname: other\n")
    with pytest.raises(CoordinatorError, match="name: coordinator"):
        bundle_agent(tmp_path, "claude-sdk")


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


def test_harness_efforts() -> None:
    assert harness_efforts("claude-native") == CLAUDE_EFFORTS
    assert harness_efforts("codex") == (
        "none",
        "minimal",
        "low",
        "medium",
        "high",
        "xhigh",
    )
    assert harness_efforts("cursor") == ()
    assert harness_efforts("not-a-harness") == ()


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


def test_native_user_message_without_flag_is_shown() -> None:
    # claude-native copies the message from its terminal without
    # user_authored.
    data = {"role": "user", "content": [{"type": "input_text", "text": "hi"}]}
    assert item_to_message({"id": "u", "type": "message", "data": data}) == (
        ChatMessage(id="u", role="user", text="hi")
    )


def test_other_items_are_hidden() -> None:
    for text in [
        "[System: model changed to x]",
        "[System: model reset to the agent default]",
        "[Request interrupted by user]",
        "[Request interrupted by user for tool use]",
    ]:
        note = {"role": "user", "content": text}
        assert item_to_message({"id": "n", "type": "message", "data": note}) is None
    meta = {"role": "user", "content": "context", "is_meta": True}
    assert item_to_message({"id": "m", "type": "message", "data": meta}) is None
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


COORDINATOR_LABELS = {"oca.role": "coordinator", "oca.harness": "claude-native"}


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
        "title": None,
        "model_override": None,
        **extra,
    }


ITEMS = [
    {
        "id": "i1",
        "type": "message",
        "data": {"role": "user", "content": "hi", "user_authored": True},
    },
    {"id": "t1", "type": "function_call", "data": {}},
]


class FakeOmnigent:
    def __init__(
        self, sessions: list[dict[str, Any]] | None = None, *, hosts: bool = True
    ) -> None:
        self.sessions = {str(row["id"]): row for row in sessions or []}
        self.hosts = hosts
        self.installed: list[dict[str, str]] = []
        self.created: list[dict[str, Any]] = []
        self.patched: list[tuple[str, dict[str, Any]]] = []
        self.posted: list[tuple[str, dict[str, Any]]] = []
        self.deleted: list[str] = []

    def route(  # noqa: PLR0911 - one branch per route.
        self, method: str, path: str, content: bytes
    ) -> tuple[int, Any]:
        if path.startswith("/v1/sessions"):
            return self.session_route(method, path, content)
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
            return 200, ({"id": AGENT_ID, "name": "coordinator-x"})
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
                {
                    "id": "haiku",
                    "model": "claude-haiku-5-5",
                    "displayName": "Haiku",
                    # Some harnesses list the efforts of each model.
                    "supportedReasoningEfforts": [
                        {"reasoningEffort": "low"},
                        {"reasoningEffort": "high", "description": "Deep"},
                    ],
                },
            ]
            return 200, ({"models": rows})
        return 404, ({"error": {"message": f"no route {route}"}})

    def session_route(  # noqa: PLR0911 - one branch per route.
        self, method: str, path: str, content: bytes
    ) -> tuple[int, Any]:
        parts = path.split("/")[3:]  # after /v1/sessions
        if not parts:
            if method == "GET":
                return 200, ({"data": list(self.sessions.values())})
            body = json.loads(content)
            self.created.append(body)
            row = session_row(
                f"new{len(self.created)}",
                body["labels"],
                title=body["title"],
                reasoning_effort=body.get("reasoning_effort"),
            )
            self.sessions[str(row["id"])] = row
            return 200, row
        row = self.sessions.get(parts[0])
        if row is None:
            return 404, ({"error": {"message": "Session not found"}})
        if parts[1:] == ["events"]:
            self.posted.append((parts[0], json.loads(content)))
            return 202, ({"queued": True, "item_id": "i9"})
        if method == "PATCH":
            body = json.loads(content)
            self.patched.append((parts[0], body))
            # Omnigent clears a field when it gets "default".
            row.update(
                {
                    k: None if v == "default" else v
                    for k, v in body.items()
                    if k != "silent"
                }
            )
            return 200, row
        if method == "DELETE":
            self.deleted.append(parts[0])
            del self.sessions[parts[0]]
            return 200, ({"deleted": True})
        return 200, (row | {"items": ITEMS})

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


def make_coordinators(
    fake: FakeOmnigent, agent_dir: Path
) -> tuple[Coordinators, OmnigentClient]:
    client = OmnigentClient(
        base_url=BASE_URL, transport=httpx.MockTransport(fake.handle)
    )
    coordinators = Coordinators(
        client,
        base_url=BASE_URL,
        agent_dir=agent_dir,
        workspace="/w",
        transport=httpx2.MockTransport(fake.handle2),
    )
    return coordinators, client


async def test_harnesses_come_from_builtin_agents(tmp_path: Path) -> None:
    coordinators, client = make_coordinators(FakeOmnigent(), make_agent_dir(tmp_path))
    async with client:
        assert await coordinators.harnesses() == [
            Harness(id="claude-native", status="ready", efforts=CLAUDE_EFFORTS),
            Harness(
                id="claude-sdk",
                status="needs-auth",
                label="Claude SDK",
                efforts=CLAUDE_EFFORTS,
            ),
        ]


async def test_models(tmp_path: Path) -> None:
    coordinators, client = make_coordinators(FakeOmnigent(), make_agent_dir(tmp_path))
    async with client:
        assert await coordinators.models("claude-native") == [
            Model(
                id="claude-opus-5-5", name="Opus", default=True, efforts=CLAUDE_EFFORTS
            ),
            Model(id="claude-haiku-5-5", name="Haiku", efforts=("low", "high")),
        ]
        assert await coordinators.models("open-responses") == []


async def test_list_only_shows_coordinators(tmp_path: Path) -> None:
    fake = FakeOmnigent(
        [
            session_row("other", {}),
            session_row("c1", COORDINATOR_LABELS, title="Main"),
            session_row("old", COORDINATOR_LABELS, archived=True),
        ]
    )
    coordinators, client = make_coordinators(fake, make_agent_dir(tmp_path))
    async with client:
        assert await coordinators.list_all() == [
            CoordinatorInfo(
                id="c1",
                name="Main",
                harness="claude-native",
                model=None,
                status="idle",
                created_at=1,
            )
        ]


async def test_create_many(tmp_path: Path) -> None:
    fake = FakeOmnigent()
    coordinators, client = make_coordinators(fake, make_agent_dir(tmp_path))
    async with client:
        first = await coordinators.create("claude-native", "claude-haiku-5-5", "One")
        second = await coordinators.create("claude-sdk", None, "Two", "high")
        listed = await coordinators.list_all()
    names = [files["config.yaml"].split("\n")[1] for files in fake.installed]
    assert names == ["name: coordinator-claude-native", "name: coordinator-claude-sdk"]
    assert fake.created[0]["agent_id"] == AGENT_ID
    assert fake.created[0]["host_id"] == "h1"
    assert fake.created[0]["title"] == "One"
    assert "reasoning_effort" not in fake.created[0]
    assert fake.created[1]["reasoning_effort"] == "high"
    assert fake.created[1]["labels"] == {
        "oca.role": "coordinator",
        "oca.harness": "claude-sdk",
    }
    assert fake.patched == [
        ("new1", {"model_override": "claude-haiku-5-5", "silent": True})
    ]
    assert (first.id, first.name, first.model) == ("new1", "One", "claude-haiku-5-5")
    assert (second.id, second.model, second.effort) == ("new2", None, "high")
    assert [c.name for c in listed] == ["One", "Two"]


async def test_create_rejects_an_unknown_harness(tmp_path: Path) -> None:
    fake = FakeOmnigent()
    coordinators, client = make_coordinators(fake, make_agent_dir(tmp_path))
    async with client:
        with pytest.raises(CoordinatorError, match="unknown harness"):
            await coordinators.create("codex", None, "X")
    assert fake.installed == []


async def test_create_rejects_an_effort_the_harness_does_not_take(
    tmp_path: Path,
) -> None:
    fake = FakeOmnigent()
    coordinators, client = make_coordinators(fake, make_agent_dir(tmp_path))
    async with client:
        with pytest.raises(CoordinatorError, match="does not take effort 'none'"):
            await coordinators.create("claude-native", None, "X", "none")
    assert fake.created == []


async def test_create_needs_a_host(tmp_path: Path) -> None:
    coordinators, client = make_coordinators(
        FakeOmnigent(hosts=False), make_agent_dir(tmp_path)
    )
    async with client:
        with pytest.raises(CoordinatorError, match="omnigent start"):
            await coordinators.create("claude-native", None, "X")


async def test_unknown_or_foreign_session_is_not_found(tmp_path: Path) -> None:
    fake = FakeOmnigent([session_row("other", {})])
    coordinators, client = make_coordinators(fake, make_agent_dir(tmp_path))
    async with client:
        for coordinator_id in ["nope", "other"]:
            with pytest.raises(NoCoordinatorError):
                await coordinators.get(coordinator_id)
            with pytest.raises(NoCoordinatorError):
                await coordinators.send(coordinator_id, "hi")
            with pytest.raises(NoCoordinatorError):
                await coordinators.delete(coordinator_id)
    assert fake.posted == []
    assert fake.deleted == []


async def test_chat_rename_and_delete(tmp_path: Path) -> None:
    fake = FakeOmnigent([session_row("c1", COORDINATOR_LABELS, title="Main")])
    coordinators, client = make_coordinators(fake, make_agent_dir(tmp_path))
    async with client:
        assert await coordinators.messages("c1") == [
            ChatMessage(id="i1", role="user", text="hi")
        ]
        assert await coordinators.send("c1", "hello") == "i9"
        assert (await coordinators.rename("c1", "Renamed")).name == "Renamed"
        assert (await coordinators.set_model("c1", "opus")).model == "opus"
        assert (await coordinators.set_effort("c1", "max")).effort == "max"
        assert (await coordinators.set_effort("c1", None)).effort is None
        with pytest.raises(CoordinatorError, match="does not take effort"):
            await coordinators.set_effort("c1", "minimal")
        await coordinators.delete("c1")
        assert await coordinators.list_all() == []
    assert fake.posted[0][1]["data"]["content"] == [
        {"type": "input_text", "text": "hello"}
    ]
    assert fake.patched[0] == ("c1", {"title": "Renamed"})
    # Not silent, so Omnigent passes the effort to the running harness.
    assert ("c1", {"reasoning_effort": "max"}) in fake.patched
    assert ("c1", {"reasoning_effort": "default"}) in fake.patched
    assert fake.deleted == ["c1"]
