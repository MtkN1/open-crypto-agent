import io
import json
import tarfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import httpx2
import pytest
from omnigent.spec import parse
from omnigent_client import OmnigentClient
from open_crypto_agent.agents import (
    ROLES,
    AgentError,
    AgentInfo,
    Agents,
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
    agent_name,
    bundle_agent,
    check_role,
    harness_efforts,
    harness_status,
    item_to_message,
    items_to_messages,
    schedule_from_labels,
    stream_event_to_chat_event,
)

REPO_AGENTS_DIR = Path(__file__).resolve().parents[2] / "agents"
AGENT_ID = "agent1"
BASE_URL = "http://omnigent.test"
CLAUDE_EFFORTS = ("low", "medium", "high", "xhigh", "max")

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def make_agents_dir(tmp_path: Path) -> Path:
    for role in ROLES:
        (tmp_path / role).mkdir()
        (tmp_path / role / "config.yaml").write_text(f"spec_version: 1\nname: {role}\n")
        (tmp_path / role / "AGENTS.md").write_text(f"You are the {role}.\n")
    (tmp_path / "WORKSPACE.md").write_text("# The workspace\n")
    (tmp_path / "OPERATIONS.md").write_text("# Operations\n")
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
    agents_dir = make_agents_dir(tmp_path)
    files = read_bundle(bundle_agent(agents_dir / "worker", "worker", "claude-native"))
    assert sorted(files) == ["AGENTS.md", "config.yaml"]
    assert files["config.yaml"] == (
        "spec_version: 1\nname: worker-claude-native\n\n"
        "executor:\n  type: omnigent\n  config:\n    harness: claude-native\n"
        "\nos_env:\n  type: caller_process\n  sandbox:\n    type: none\n"
    )
    assert files["AGENTS.md"] == "You are the worker.\n"


def test_bundle_adds_the_workspace_rules(tmp_path: Path) -> None:
    agents_dir = make_agents_dir(tmp_path)
    bundle = bundle_agent(
        agents_dir / "research",
        "research",
        "codex",
        rules=[agents_dir / "WORKSPACE.md"],
    )
    files = read_bundle(bundle)
    assert files["AGENTS.md"] == "You are the research.\n\n# The workspace\n"


def test_bundle_adds_the_mcp_server(tmp_path: Path) -> None:
    agents_dir = make_agents_dir(tmp_path)
    url = "http://127.0.0.1:8000/mcp/"
    files = read_bundle(
        bundle_agent(agents_dir / "research", "research", "codex", mcp_url=url)
    )
    assert files["config.yaml"].endswith(
        "    harness: codex\n"
        "\nos_env:\n  type: caller_process\n  sandbox:\n    type: none\n\n"
        "tools:\n  open_crypto_agent:\n    type: mcp\n"
        "    url: http://127.0.0.1:8000/mcp/\n"
    )
    (agents_dir / "research" / "config.yaml").write_text(
        "name: research\ntools:\n  x: {}\n"
    )
    with pytest.raises(AgentError, match="must not set tools"):
        bundle_agent(agents_dir / "research", "research", "codex", mcp_url=url)


def test_bundle_adds_the_operations_rules_after_the_workspace_rules(
    tmp_path: Path,
) -> None:
    agents_dir = make_agents_dir(tmp_path)
    bundle = bundle_agent(
        agents_dir / "worker",
        "worker",
        "codex",
        rules=[agents_dir / "WORKSPACE.md", agents_dir / "OPERATIONS.md"],
    )
    files = read_bundle(bundle)
    assert files["AGENTS.md"] == (
        "You are the worker.\n\n# The workspace\n\n# Operations\n"
    )


def test_bundle_puts_the_mcp_version_in_the_url(tmp_path: Path) -> None:
    agents_dir = make_agents_dir(tmp_path)
    url = "http://127.0.0.1:8000/mcp/"
    files = read_bundle(
        bundle_agent(
            agents_dir / "research",
            "research",
            "codex",
            mcp_url=url,
            mcp_version="abc123",
        )
    )
    assert files["config.yaml"].endswith(
        "    url: http://127.0.0.1:8000/mcp/?v=abc123\n"
    )


def test_bundle_rejects_an_os_env_in_config(tmp_path: Path) -> None:
    (tmp_path / "config.yaml").write_text(
        "name: coordinator\nos_env:\n  type: caller_process\n"
    )
    with pytest.raises(AgentError, match="os_env"):
        bundle_agent(tmp_path, "coordinator", "claude-sdk")


def test_bundle_parses_as_an_omnigent_spec_without_sandbox(tmp_path: Path) -> None:
    agents_dir = tmp_path / "agents"
    agents_dir.mkdir()
    make_agents_dir(agents_dir)
    out = tmp_path / "bundle"
    out.mkdir()
    bundle = bundle_agent(
        agents_dir / "coordinator",
        "coordinator",
        "claude-native",
        mcp_url="http://127.0.0.1:8000/mcp/",
    )
    for name, text in read_bundle(bundle).items():
        (out / name).write_text(text)
    spec = parse(out)
    assert spec.os_env is not None
    assert spec.os_env.sandbox is not None
    assert spec.os_env.sandbox.type == "none"


def test_agent_name_is_per_role_and_harness() -> None:
    assert agent_name("coordinator", "claude-sdk") == "coordinator-claude-sdk"
    assert agent_name("worker", "codex") == "worker-codex"


def test_bundle_needs_the_role_name(tmp_path: Path) -> None:
    (tmp_path / "config.yaml").write_text("spec_version: 1\nname: other\n")
    with pytest.raises(AgentError, match="name: research"):
        bundle_agent(tmp_path, "research", "claude-sdk")


def test_bundle_needs_config(tmp_path: Path) -> None:
    with pytest.raises(AgentError):
        bundle_agent(tmp_path, "coordinator", "claude-sdk")


def test_bundle_rejects_an_executor_in_config(tmp_path: Path) -> None:
    (tmp_path / "config.yaml").write_text(
        "name: coordinator\nexecutor:\n  type: omnigent\n"
    )
    with pytest.raises(AgentError, match="executor"):
        bundle_agent(tmp_path, "coordinator", "claude-sdk")


@pytest.mark.parametrize("role", ROLES)
def test_repo_agents_have_no_harness(role: str) -> None:
    config = (REPO_AGENTS_DIR / role / "config.yaml").read_text()
    assert f"\nname: {role}\n" in config
    assert "\nexecutor:" not in config
    assert (REPO_AGENTS_DIR / role / "AGENTS.md").is_file()


def test_check_role() -> None:
    for role in ROLES:
        check_role(role)
    with pytest.raises(AgentError, match="unknown role 'dashboard'"):
        check_role("dashboard")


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
    onboarding = {
        "role": "user",
        "content": "[Onboarding] The person just created you.",
        "user_authored": True,
    }
    assert item_to_message({"id": "o", "type": "message", "data": onboarding}) is None
    meta = {"role": "user", "content": "context", "is_meta": True}
    assert item_to_message({"id": "m", "type": "message", "data": meta}) is None
    assert item_to_message({"id": "t", "type": "function_call", "data": {}}) is None
    system = {"id": "s", "type": "message", "data": {"role": "system", "content": "x"}}
    assert item_to_message(system) is None


def test_scheduled_run_shows_only_its_first_paragraph() -> None:
    head = "[Scheduled run] 2026-12-09 12:00 UTC. Follow the steps."
    text = head + "\n\n# Steps\n\n1. Check."
    data = {"role": "user", "content": text, "user_authored": True}
    message = item_to_message({"id": "r", "type": "message", "data": data})
    assert message is not None
    assert message.text == head
    # The person's own messages keep all their paragraphs.
    data = {"role": "user", "content": "One.\n\nTwo.", "user_authored": True}
    message = item_to_message({"id": "p", "type": "message", "data": data})
    assert message is not None
    assert message.text == "One.\n\nTwo."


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


def test_stream_tool_calls_thinking_and_usage() -> None:
    # Items on the live stream have their fields at the top level.
    call = {
        "id": "fc_1",
        "type": "function_call",
        "status": "in_progress",
        "name": "sys_os_shell",
        "arguments": '{"command": "ls"}',
        "call_id": "toolu_1",
    }
    done = SimpleNamespace(type="response.output_item.done", item=call)
    assert stream_event_to_chat_event(done) == MessageDone(
        ChatMessage(
            id="toolu_1",
            role="tool",
            text="",
            tool=ToolCall(name="sys_os_shell", input='{"command": "ls"}'),
        )
    )
    output = {
        "id": "fco_1",
        "type": "function_call_output",
        "call_id": "toolu_1",
        "output": "a.md",
    }
    ended = SimpleNamespace(type="response.output_item.done", item=output)
    assert stream_event_to_chat_event(ended) == ToolOutput("toolu_1", "a.md")

    think = SimpleNamespace(type="response.reasoning_text.delta", delta="Hmm")
    assert stream_event_to_chat_event(think) == ReasoningDelta("Hmm")

    usage = SimpleNamespace(
        type="session.usage",
        context_tokens=10,
        context_window=100,
        total_cost_usd=0.5,
        cost_hidden=None,
    )
    assert stream_event_to_chat_event(usage) == UsageChanged(Usage(10, 100, 0.5))


def test_items_to_messages_puts_outputs_in_calls() -> None:
    items = [
        {"id": "u", "type": "message", "data": {"role": "user", "content": "hi"}},
        {
            "id": "r",
            "type": "reasoning",
            "data": {"content": [{"type": "reasoning_text", "text": "Think"}]},
        },
        {
            "id": "c",
            "type": "function_call",
            "created_at": 5,
            "data": {"name": "Read", "arguments": {"path": "a"}, "call_id": "k"},
        },
        {
            "id": "o",
            "type": "function_call_output",
            "data": {"call_id": "k", "output": [{"type": "text", "text": "body"}]},
        },
        {"id": "x", "type": "function_call_output", "data": {"call_id": "gone"}},
    ]
    assert items_to_messages(items) == [
        ChatMessage(id="u", role="user", text="hi"),
        ChatMessage(id="r", role="reasoning", text="Think"),
        ChatMessage(
            id="k",
            role="tool",
            text="",
            created_at=5,
            tool=ToolCall(name="Read", input='{"path": "a"}', output="body"),
        ),
    ]


COORDINATOR_LABELS = {"oca.role": "coordinator", "oca.harness": "claude-native"}
WORKER_LABELS = {"oca.role": "worker", "oca.harness": "codex"}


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
            if "labels" in body:
                # Omnigent merges labels.
                body = body | {"labels": row["labels"] | body["labels"]}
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


def make_agents(
    fake: FakeOmnigent, agents_dir: Path, mcp_url: str | None = None
) -> tuple[Agents, OmnigentClient]:
    client = OmnigentClient(
        base_url=BASE_URL, transport=httpx.MockTransport(fake.handle)
    )
    agents = Agents(
        client,
        base_url=BASE_URL,
        agents_dir=agents_dir,
        workspace="/w",
        mcp_url=mcp_url,
        transport=httpx2.MockTransport(fake.handle2),
    )
    return agents, client


async def test_harnesses_come_from_builtin_agents(tmp_path: Path) -> None:
    agents, client = make_agents(FakeOmnigent(), make_agents_dir(tmp_path))
    async with client:
        assert await agents.harnesses() == [
            Harness(id="claude-native", status="ready", efforts=CLAUDE_EFFORTS),
            Harness(
                id="claude-sdk",
                status="needs-auth",
                label="Claude SDK",
                efforts=CLAUDE_EFFORTS,
            ),
        ]


async def test_models(tmp_path: Path) -> None:
    agents, client = make_agents(FakeOmnigent(), make_agents_dir(tmp_path))
    async with client:
        assert await agents.models("claude-native") == [
            Model(
                id="claude-opus-5-5", name="Opus", default=True, efforts=CLAUDE_EFFORTS
            ),
            Model(id="claude-haiku-5-5", name="Haiku", efforts=("low", "high")),
        ]
        assert await agents.models("open-responses") == []


async def test_list_only_shows_our_agents(tmp_path: Path) -> None:
    fake = FakeOmnigent(
        [
            session_row("other", {}),
            session_row("odd", {"oca.role": "dashboard"}),
            session_row("c1", COORDINATOR_LABELS, title="Main"),
            session_row("w1", WORKER_LABELS),
            session_row("old", COORDINATOR_LABELS, archived=True),
        ]
    )
    agents, client = make_agents(fake, make_agents_dir(tmp_path))
    async with client:
        assert await agents.list_all() == [
            AgentInfo(
                id="c1",
                role="coordinator",
                name="Main",
                harness="claude-native",
                model=None,
                status="idle",
                created_at=1,
            ),
            AgentInfo(
                id="w1",
                role="worker",
                name="Worker",
                harness="codex",
                model=None,
                status="idle",
                created_at=1,
            ),
        ]
        assert [a.id for a in await agents.list_all("worker")] == ["w1"]
        assert await agents.list_all("research") == []
        with pytest.raises(NoAgentError):
            await agents.get("odd")


async def test_create_many(tmp_path: Path) -> None:
    fake = FakeOmnigent()
    agents, client = make_agents(fake, make_agents_dir(tmp_path))
    async with client:
        first = await agents.create(
            "coordinator", "claude-native", "claude-haiku-5-5", "One"
        )
        second = await agents.create("worker", "claude-sdk", None, "Two", "high")
        listed = await agents.list_all()
    names = [files["config.yaml"].split("\n")[1] for files in fake.installed]
    assert names == ["name: coordinator-claude-native", "name: worker-claude-sdk"]
    # Every role gets the workspace rules at the end of its prompt.
    prompts = [files["AGENTS.md"] for files in fake.installed]
    assert prompts == [
        "You are the coordinator.\n\n# The workspace\n\n# Operations\n",
        "You are the worker.\n\n# The workspace\n\n# Operations\n",
    ]
    assert fake.created[0]["agent_id"] == AGENT_ID
    assert fake.created[0]["host_id"] == "h1"
    assert fake.created[0]["title"] == "One"
    assert "reasoning_effort" not in fake.created[0]
    assert fake.created[1]["reasoning_effort"] == "high"
    assert fake.created[1]["labels"] == {
        "oca.role": "worker",
        "oca.harness": "claude-sdk",
        "oca.schedule": "on",
        "oca.schedule.every": "30",
    }
    assert fake.created[0]["labels"]["oca.schedule"] == "off"
    assert first.schedule == Schedule(enabled=False, every=30)
    assert second.schedule == Schedule(enabled=True, every=30)
    assert fake.patched == [
        ("new1", {"model_override": "claude-haiku-5-5", "silent": True})
    ]
    assert (first.id, first.name, first.model) == ("new1", "One", "claude-haiku-5-5")
    assert (second.id, second.role, second.effort) == ("new2", "worker", "high")
    assert [c.name for c in listed] == ["One", "Two"]


async def test_only_some_roles_get_the_mcp_server(tmp_path: Path) -> None:
    fake = FakeOmnigent()
    url = "http://127.0.0.1:8000/mcp/"
    agents, client = make_agents(fake, make_agents_dir(tmp_path), url)
    async with client:
        for role in ROLES:
            await agents.create(role, "claude-native", None, role)
    has_mcp = ["open_crypto_agent" in f["config.yaml"] for f in fake.installed]
    assert has_mcp == [True, True, False]


async def test_update_installed_installs_each_role_and_harness_once(
    tmp_path: Path,
) -> None:
    fake = FakeOmnigent(
        [
            session_row("c1", COORDINATOR_LABELS),
            session_row("c2", COORDINATOR_LABELS),
            session_row("w1", WORKER_LABELS),
            session_row("other", {}),
            session_row("old", {"oca.role": "research"}, archived=True),
        ]
    )
    url = "http://127.0.0.1:8000/mcp/"
    agents, client = make_agents(fake, make_agents_dir(tmp_path), url)
    async with client:
        names = await agents.update_installed()
    assert names == ["coordinator-claude-native", "worker-codex"]
    configs = [files["config.yaml"] for files in fake.installed]
    assert [c.split("\n")[1] for c in configs] == [
        "name: coordinator-claude-native",
        "name: worker-codex",
    ]
    assert ["open_crypto_agent" in c for c in configs] == [True, False]
    assert fake.created == []


async def test_create_rejects_an_unknown_harness(tmp_path: Path) -> None:
    fake = FakeOmnigent()
    agents, client = make_agents(fake, make_agents_dir(tmp_path))
    async with client:
        with pytest.raises(AgentError, match="unknown harness"):
            await agents.create("coordinator", "codex", None, "X")
        with pytest.raises(AgentError, match="unknown role"):
            await agents.create("dashboard", "claude-native", None, "X")
    assert fake.installed == []


async def test_create_rejects_an_effort_the_harness_does_not_take(
    tmp_path: Path,
) -> None:
    fake = FakeOmnigent()
    agents, client = make_agents(fake, make_agents_dir(tmp_path))
    async with client:
        with pytest.raises(AgentError, match="does not take effort 'none'"):
            await agents.create("research", "claude-native", None, "X", "none")
    assert fake.created == []


async def test_create_needs_a_host(tmp_path: Path) -> None:
    agents, client = make_agents(FakeOmnigent(hosts=False), make_agents_dir(tmp_path))
    async with client:
        with pytest.raises(AgentError, match="omnigent start"):
            await agents.create("coordinator", "claude-native", None, "X")


async def test_unknown_or_foreign_session_is_not_found(tmp_path: Path) -> None:
    fake = FakeOmnigent([session_row("other", {})])
    agents, client = make_agents(fake, make_agents_dir(tmp_path))
    async with client:
        for agent_id in ["nope", "other"]:
            with pytest.raises(NoAgentError):
                await agents.get(agent_id)
            with pytest.raises(NoAgentError):
                await agents.send(agent_id, "hi")
            with pytest.raises(NoAgentError):
                await agents.delete(agent_id)
    assert fake.posted == []
    assert fake.deleted == []


async def test_chat_rename_and_delete(tmp_path: Path) -> None:
    fake = FakeOmnigent([session_row("c1", COORDINATOR_LABELS, title="Main")])
    agents, client = make_agents(fake, make_agents_dir(tmp_path))
    async with client:
        assert await agents.messages("c1") == [
            ChatMessage(id="i1", role="user", text="hi")
        ]
        assert await agents.send("c1", "hello") == "i9"
        await agents.interrupt("c1")
        assert (await agents.rename("c1", "Renamed")).name == "Renamed"
        assert (await agents.set_model("c1", "opus")).model == "opus"
        assert (await agents.set_effort("c1", "max")).effort == "max"
        assert (await agents.set_effort("c1", None)).effort is None
        with pytest.raises(AgentError, match="does not take effort"):
            await agents.set_effort("c1", "minimal")
        await agents.delete("c1")
        assert await agents.list_all() == []
    assert fake.posted[0][1]["data"]["content"] == [
        {"type": "input_text", "text": "hello"}
    ]
    assert fake.posted[1][1]["type"] == "interrupt"
    assert fake.patched[0] == ("c1", {"title": "Renamed"})
    # Not silent, so Omnigent passes the effort to the running harness.
    assert ("c1", {"reasoning_effort": "max"}) in fake.patched
    assert ("c1", {"reasoning_effort": "default"}) in fake.patched
    assert fake.deleted == ["c1"]


async def test_set_schedule(tmp_path: Path) -> None:
    fake = FakeOmnigent([session_row("w1", WORKER_LABELS)])
    agents, client = make_agents(fake, make_agents_dir(tmp_path))
    async with client:
        before = await agents.get("w1")
        on = await agents.set_schedule("w1", enabled=True)
        faster = await agents.set_schedule("w1", every=10)
        with pytest.raises(AgentError, match="1 to 1440"):
            await agents.set_schedule("w1", every=0)
        listed = await agents.list_all()
    # A session from before schedules has none.
    assert before.schedule == Schedule(enabled=False, every=30)
    assert on.schedule == Schedule(enabled=True, every=30)
    assert faster.schedule == Schedule(enabled=True, every=10)
    assert listed[0].schedule == faster.schedule
    assert fake.sessions["w1"]["labels"]["oca.role"] == "worker"
    assert fake.patched[-1] == (
        "w1",
        {"labels": {"oca.schedule": "on", "oca.schedule.every": "10"}},
    )


def test_schedule_from_bad_labels() -> None:
    labels = {"oca.schedule": "on", "oca.schedule.every": "soon"}
    assert schedule_from_labels(labels) == Schedule(enabled=True, every=30)
    assert schedule_from_labels({"oca.schedule.every": "99999"}) == Schedule()
