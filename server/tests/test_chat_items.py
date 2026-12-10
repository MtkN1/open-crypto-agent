"""Turning Omnigent items and stream events into chat messages and events."""

from types import SimpleNamespace

from open_crypto_agent.agents import (
    ChatMessage,
    KeepAlive,
    MessageDone,
    ReasoningDelta,
    StatusChanged,
    TextDelta,
    ToolCall,
    ToolOutput,
    Usage,
    UsageChanged,
    item_to_message,
    items_to_messages,
    stream_event_to_chat_event,
)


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
