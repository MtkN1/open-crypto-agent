from pathlib import Path
from types import SimpleNamespace

import pytest
from omnigent.spec import parse
from open_crypto_agent.agents import (
    ROLES,
    AgentError,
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
from support.omnigent import OmnigentEmulator, connect, read_bundle

REPO_AGENTS_DIR = Path(__file__).resolve().parents[2] / "agents"
CLAUDE_EFFORTS = ("low", "medium", "high", "xhigh", "max")

pytestmark = pytest.mark.anyio


def test_bundle_sets_the_harness_and_name(agents_dir: Path) -> None:
    files = read_bundle(bundle_agent(agents_dir / "worker", "worker", "claude-native"))
    assert sorted(files) == ["AGENTS.md", "config.yaml"]
    assert files["config.yaml"] == (
        "spec_version: 1\nname: worker-claude-native\n\n"
        "executor:\n  type: omnigent\n  config:\n    harness: claude-native\n"
        "\nos_env:\n  type: caller_process\n  sandbox:\n    type: none\n"
    )
    assert files["AGENTS.md"] == "You are the worker.\n"


def test_bundle_adds_the_workspace_rules(agents_dir: Path) -> None:
    bundle = bundle_agent(
        agents_dir / "research",
        "research",
        "codex",
        rules=[agents_dir / "WORKSPACE.md"],
    )
    files = read_bundle(bundle)
    assert files["AGENTS.md"] == "You are the research.\n\n# The workspace\n"


def test_bundle_adds_the_mcp_server(agents_dir: Path) -> None:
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
    agents_dir: Path,
) -> None:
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


def test_bundle_puts_the_mcp_version_in_the_url(agents_dir: Path) -> None:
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


def test_bundle_parses_as_an_omnigent_spec_without_sandbox(
    tmp_path: Path, agents_dir: Path
) -> None:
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


async def test_harnesses_come_from_builtin_agents(
    omnigent: OmnigentEmulator, agents_dir: Path
) -> None:
    agents, client = connect(omnigent, agents_dir)
    async with client:
        assert await agents.harnesses() == [
            Harness(id="claude-native", status="ready", efforts=CLAUDE_EFFORTS),
            Harness(
                id="claude-sdk",
                status="needs-auth",
                label="Claude SDK",
                efforts=CLAUDE_EFFORTS,
            ),
            Harness(
                id="codex-native",
                status="unavailable",
                efforts=harness_efforts("codex-native"),
            ),
        ]


async def test_models(omnigent: OmnigentEmulator, agents_dir: Path) -> None:
    agents, client = connect(omnigent, agents_dir)
    async with client:
        assert await agents.models("claude-native") == [
            Model(
                id="claude-opus-5-5", name="Opus", default=True, efforts=CLAUDE_EFFORTS
            ),
            Model(id="claude-haiku-5-5", name="Haiku", efforts=("low", "high")),
        ]
        assert await agents.models("open-responses") == []


async def test_list_only_shows_our_agents(
    omnigent: OmnigentEmulator, agents_dir: Path
) -> None:
    omnigent.add_session({})
    odd = omnigent.add_session({"oca.role": "dashboard"})
    c1 = omnigent.add_session(COORDINATOR_LABELS, title="Main")
    w1 = omnigent.add_session(WORKER_LABELS)
    omnigent.add_session(COORDINATOR_LABELS, archived=True)
    agents, client = connect(omnigent, agents_dir)
    async with client:
        listed = await agents.list_all()
        assert [(a.id, a.role, a.name, a.harness) for a in listed] == [
            (w1, "worker", "Worker", "codex"),
            (c1, "coordinator", "Main", "claude-native"),
        ]
        assert all(a.model is None and a.status == "idle" for a in listed)
        assert [a.id for a in await agents.list_all("worker")] == [w1]
        assert await agents.list_all("research") == []
        with pytest.raises(NoAgentError):
            await agents.get(odd)


async def test_create_many(omnigent: OmnigentEmulator, agents_dir: Path) -> None:
    agents, client = connect(omnigent, agents_dir)
    async with client:
        first = await agents.create(
            "coordinator", "claude-native", "claude-haiku-5-5", "One"
        )
        second = await agents.create("worker", "claude-sdk", None, "Two", "high")
        listed = await agents.list_all()
    names = [files["config.yaml"].split("\n")[1] for files in omnigent.installed]
    assert names == ["name: coordinator-claude-native", "name: worker-claude-sdk"]
    # Every role gets the workspace rules at the end of its prompt.
    prompts = [files["AGENTS.md"] for files in omnigent.installed]
    assert prompts == [
        "You are the coordinator.\n\n# The workspace\n\n# Operations\n",
        "You are the worker.\n\n# The workspace\n\n# Operations\n",
    ]
    assert omnigent.created[0]["host_id"] == "h1"
    assert omnigent.created[0]["title"] == "One"
    assert "reasoning_effort" not in omnigent.created[0]
    assert omnigent.created[1]["reasoning_effort"] == "high"
    assert omnigent.created[1]["labels"] == {
        "oca.role": "worker",
        "oca.harness": "claude-sdk",
        "oca.schedule": "on",
        "oca.schedule.every": "30",
    }
    assert omnigent.created[0]["labels"]["oca.schedule"] == "off"
    assert first.schedule == Schedule(enabled=False, every=30)
    assert second.schedule == Schedule(enabled=True, every=30)
    assert omnigent.patched == [
        (first.id, {"model_override": "claude-haiku-5-5", "silent": True})
    ]
    assert (first.name, first.model) == ("One", "claude-haiku-5-5")
    assert (second.role, second.harness, second.effort) == (
        "worker",
        "claude-sdk",
        "high",
    )
    # Newest first.
    assert [c.name for c in listed] == ["Two", "One"]


async def test_only_some_roles_get_the_mcp_server(
    omnigent: OmnigentEmulator, agents_dir: Path
) -> None:
    url = "http://127.0.0.1:8000/mcp/"
    agents, client = connect(omnigent, agents_dir, mcp_url=url)
    async with client:
        for role in ROLES:
            await agents.create(role, "claude-native", None, role)
    has_mcp = ["open_crypto_agent" in f["config.yaml"] for f in omnigent.installed]
    assert has_mcp == [True, True, False]


async def test_update_installed_installs_each_role_and_harness_once(
    omnigent: OmnigentEmulator, agents_dir: Path
) -> None:
    omnigent.add_session(COORDINATOR_LABELS)
    omnigent.add_session(COORDINATOR_LABELS)
    omnigent.add_session(WORKER_LABELS)
    omnigent.add_session({})
    omnigent.add_session({"oca.role": "research"}, archived=True)
    url = "http://127.0.0.1:8000/mcp/"
    agents, client = connect(omnigent, agents_dir, mcp_url=url)
    async with client:
        names = await agents.update_installed()
    assert names == ["coordinator-claude-native", "worker-codex"]
    configs = [files["config.yaml"] for files in omnigent.installed]
    assert [c.split("\n")[1] for c in configs] == [
        "name: coordinator-claude-native",
        "name: worker-codex",
    ]
    assert ["open_crypto_agent" in c for c in configs] == [True, False]
    assert omnigent.created == []


async def test_create_rejects_an_unknown_harness(
    omnigent: OmnigentEmulator, agents_dir: Path
) -> None:
    agents, client = connect(omnigent, agents_dir)
    async with client:
        with pytest.raises(AgentError, match="unknown harness"):
            await agents.create("coordinator", "codex", None, "X")
        with pytest.raises(AgentError, match="unknown role"):
            await agents.create("dashboard", "claude-native", None, "X")
    assert omnigent.installed == []


async def test_create_rejects_an_effort_the_harness_does_not_take(
    omnigent: OmnigentEmulator, agents_dir: Path
) -> None:
    agents, client = connect(omnigent, agents_dir)
    async with client:
        with pytest.raises(AgentError, match="does not take effort 'none'"):
            await agents.create("research", "claude-native", None, "X", "none")
    assert omnigent.created == []


async def test_create_needs_a_host(
    omnigent: OmnigentEmulator, agents_dir: Path
) -> None:
    omnigent.set_host_online(False)
    agents, client = connect(omnigent, agents_dir)
    async with client:
        with pytest.raises(AgentError, match="omnigent start"):
            await agents.create("coordinator", "claude-native", None, "X")


async def test_unknown_or_foreign_session_is_not_found(
    omnigent: OmnigentEmulator, agents_dir: Path
) -> None:
    other = omnigent.add_session({})
    agents, client = connect(omnigent, agents_dir)
    async with client:
        for agent_id in ["nope", other]:
            with pytest.raises(NoAgentError):
                await agents.get(agent_id)
            with pytest.raises(NoAgentError):
                await agents.send(agent_id, "hi")
            with pytest.raises(NoAgentError):
                await agents.delete(agent_id)
    assert omnigent.posted == []
    assert omnigent.deleted == []


async def test_chat_rename_and_delete(
    omnigent: OmnigentEmulator, agents_dir: Path
) -> None:
    c1 = omnigent.add_session(COORDINATOR_LABELS, title="Main")
    agents, client = connect(omnigent, agents_dir)
    async with client:
        assert await agents.messages(c1) == []
        item_id = await agents.send(c1, "hello")
        omnigent.reply(c1, "Hi there", tool=("Read", '{"path": "a"}', "body"))
        messages = await agents.messages(c1)
        await agents.interrupt(c1)
        assert (await agents.rename(c1, "Renamed")).name == "Renamed"
        assert (await agents.set_model(c1, "opus")).model == "opus"
        assert (await agents.set_effort(c1, "max")).effort == "max"
        assert (await agents.set_effort(c1, None)).effort is None
        with pytest.raises(AgentError, match="does not take effort"):
            await agents.set_effort(c1, "minimal")
        await agents.delete(c1)
        assert await agents.list_all() == []
    assert [(m.role, m.text) for m in messages] == [
        ("user", "hello"),
        ("tool", ""),
        ("assistant", "Hi there"),
    ]
    assert messages[0].id == item_id
    assert messages[1].tool == ToolCall(
        name="Read", input='{"path": "a"}', output="body"
    )
    assert omnigent.sent_texts(c1) == ["hello"]
    assert omnigent.posted[1][1]["type"] == "interrupt"
    assert omnigent.patched[0] == (c1, {"title": "Renamed"})
    # Not silent, so Omnigent passes the effort to the running harness.
    assert (c1, {"reasoning_effort": "max"}) in omnigent.patched
    assert (c1, {"reasoning_effort": "default"}) in omnigent.patched
    assert omnigent.deleted == [c1]


async def test_set_schedule(omnigent: OmnigentEmulator, agents_dir: Path) -> None:
    w1 = omnigent.add_session(WORKER_LABELS)
    agents, client = connect(omnigent, agents_dir)
    async with client:
        before = await agents.get(w1)
        on = await agents.set_schedule(w1, enabled=True)
        faster = await agents.set_schedule(w1, every=10)
        with pytest.raises(AgentError, match="1 to 1440"):
            await agents.set_schedule(w1, every=0)
        listed = await agents.list_all()
    # A session from before schedules has none.
    assert before.schedule == Schedule(enabled=False, every=30)
    assert on.schedule == Schedule(enabled=True, every=30)
    assert faster.schedule == Schedule(enabled=True, every=10)
    assert listed[0].schedule == faster.schedule
    assert omnigent.session(w1)["labels"]["oca.role"] == "worker"
    assert omnigent.patched[-1] == (
        w1,
        {"labels": {"oca.schedule": "on", "oca.schedule.every": "10"}},
    )


def test_schedule_from_bad_labels() -> None:
    labels = {"oca.schedule": "on", "oca.schedule.every": "soon"}
    assert schedule_from_labels(labels) == Schedule(enabled=True, every=30)
    assert schedule_from_labels({"oca.schedule.every": "99999"}) == Schedule()
