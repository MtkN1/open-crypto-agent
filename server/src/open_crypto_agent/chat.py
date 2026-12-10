"""The chat: Omnigent session items and stream events, in a shape for the web client.

:func:`items_to_messages` turns a saved session into chat messages, and
:func:`stream_event_to_chat_event` turns each live stream event into a chat
event. Notes that Omnigent or the app write as user messages are hidden.
"""

import json
import re
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Literal

from omnigent.server.schemas import (
    HeartbeatEvent,
    OutputItemDoneEvent,
    OutputTextDeltaEvent,
    ReasoningSummaryTextDeltaEvent,
    ReasoningTextDeltaEvent,
    ServerStreamEvent,
    SessionHeartbeatEvent,
    SessionStatusEvent,
    SessionUsageEvent,
)

from open_crypto_agent.onboarding import ONBOARDING_PREFIX
from open_crypto_agent.schedules import SCHEDULED_PREFIX

if TYPE_CHECKING:
    from collections.abc import Sequence

type Speaker = Literal["user", "assistant", "error", "tool", "reasoning"]


@dataclass(frozen=True)
class Usage:
    """How much of the context window the agent uses, and what it cost."""

    context_tokens: int | None = None
    context_window: int | None = None
    cost_usd: float | None = None


@dataclass(frozen=True)
class ToolCall:
    """One tool call of the agent.

    ``input`` is the arguments as the harness sent them (usually JSON).
    ``output`` is ``None`` until the tool is done.
    """

    name: str
    input: str
    output: str | None = None


@dataclass(frozen=True)
class ChatMessage:
    """One item in the chat, in a shape that is easy for the web client.

    ``role`` is ``user``, ``assistant``, or ``error`` for messages,
    ``reasoning`` for the agent's thinking (in ``text``), and ``tool`` for
    a tool call (in ``tool``). The id of a tool call is its call id, so its
    output can find it.
    """

    id: str
    role: Speaker
    text: str
    created_at: int | None = None
    tool: ToolCall | None = None


@dataclass(frozen=True)
class TextDelta:
    """A new piece of the assistant's answer while it is being written."""

    delta: str


@dataclass(frozen=True)
class ReasoningDelta:
    """A new piece of the agent's thinking while it is being written."""

    delta: str


@dataclass(frozen=True)
class ToolOutput:
    """A tool call ended. ``call_id`` is the id of its ``tool`` message."""

    call_id: str
    output: str


@dataclass(frozen=True)
class UsageChanged:
    """The agent used more of its context window."""

    usage: Usage


@dataclass(frozen=True)
class MessageDone:
    """A full message was saved in the session."""

    message: ChatMessage


@dataclass(frozen=True)
class StatusChanged:
    """The session status changed, for example to ``running`` or ``idle``."""

    status: str
    error: str | None = None


@dataclass(frozen=True)
class KeepAlive:
    """Nothing happened, but the stream is still alive."""


type ChatEvent = (
    TextDelta
    | ReasoningDelta
    | MessageDone
    | ToolOutput
    | UsageChanged
    | StatusChanged
    | KeepAlive
)


def _content_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    texts = [
        part["text"]
        for part in content
        if isinstance(part, dict) and isinstance(part.get("text"), str)
    ]
    return "".join(texts)


# Notes Omnigent writes into the chat as user messages, such as
# "[System: model changed to ...]" or "[Request interrupted by user]".
_NOTE = re.compile(r"^\[(System: .+|Request interrupted by user[^\]]*)\]$", re.DOTALL)


def _is_person_text(data: dict[str, Any], text: str) -> bool:
    """Tell a message the person wrote from a note Omnigent wrote.

    Messages sent through the API have ``user_authored``. Harnesses that
    run a native terminal, like ``claude-native``, copy the person's
    message from the terminal without that flag, so the rest is decided
    the way the Omnigent web UI does it: hide ``is_meta`` context and
    Omnigent's own notes, and show everything else.
    """
    if text.startswith(ONBOARDING_PREFIX):
        # The app's first message to a new coordinator. See onboarding.py.
        return False
    if data.get("user_authored") is True:
        return True
    if data.get("is_meta") is True:
        return False
    return _NOTE.match(text.strip()) is None


def _arguments_text(arguments: object) -> str:
    if isinstance(arguments, str):
        return arguments
    return json.dumps(arguments, ensure_ascii=False)


def _output_text(output: object) -> str:
    if isinstance(output, str):
        return output
    if isinstance(output, list):
        # Content blocks, like [{"type": "text", "text": "..."}].
        text = _content_text(output)
        if text:
            return text
    return json.dumps(output, ensure_ascii=False)


def _reasoning_text(data: dict[str, Any]) -> str:
    text = _content_text(data.get("content"))
    return text or _content_text(data.get("summary"))


def _item_data(item: dict[str, Any]) -> dict[str, Any] | None:
    """Return the fields of an item.

    Saved session items keep them in ``data``. Items on the live stream
    have them at the top level.
    """
    data = item.get("data")
    if isinstance(data, dict):
        return data
    if "type" in item:
        return item
    return None


def _message(
    item_id: str, data: dict[str, Any], created: int | None
) -> ChatMessage | None:
    role = data.get("role")
    text = _content_text(data.get("content"))
    shown = role == "assistant" or (role == "user" and _is_person_text(data, text))
    if not shown or not text:
        return None
    if role == "user" and text.startswith(SCHEDULED_PREFIX):
        # The steps after the first paragraph are for the agent. They are
        # long and the same each time, so the chat leaves them out.
        text = text.split("\n\n", 1)[0]
    return ChatMessage(id=item_id, role=role, text=text, created_at=created)


def _error(item_id: str, data: dict[str, Any], created: int | None) -> ChatMessage:
    text = str(data.get("message") or data.get("code") or "Unknown error")
    return ChatMessage(id=item_id, role="error", text=text, created_at=created)


def _tool_call(
    _id: str, data: dict[str, Any], created: int | None
) -> ChatMessage | None:
    # The id is the call id, so the output can find the call.
    call_id = data.get("call_id")
    name = data.get("name")
    if not isinstance(call_id, str) or not isinstance(name, str):
        return None
    tool = ToolCall(name=name, input=_arguments_text(data.get("arguments", "")))
    return ChatMessage(id=call_id, role="tool", text="", created_at=created, tool=tool)


def _reasoning(
    item_id: str, data: dict[str, Any], created: int | None
) -> ChatMessage | None:
    text = _reasoning_text(data)
    if not text:
        return None
    return ChatMessage(id=item_id, role="reasoning", text=text, created_at=created)


_ITEM_TYPES = {
    "message": _message,
    "error": _error,
    "function_call": _tool_call,
    "reasoning": _reasoning,
}


def item_to_message(item: dict[str, Any]) -> ChatMessage | None:
    """Turn one Omnigent session item into a chat message.

    Returns ``None`` for items the chat does not show. A tool call comes
    without its output: see :func:`tool_output` and :func:`items_to_messages`.
    """
    convert = _ITEM_TYPES.get(str(item.get("type")))
    data = _item_data(item)
    if convert is None or data is None:
        return None
    created_at = item.get("created_at")
    created = created_at if isinstance(created_at, int) else None
    return convert(str(item.get("id", "")), data, created)


def tool_output(item: dict[str, Any]) -> ToolOutput | None:
    """Return the output in a ``function_call_output`` item, or ``None``."""
    if item.get("type") != "function_call_output":
        return None
    data = _item_data(item)
    call_id = data.get("call_id") if data else None
    if data is None or not isinstance(call_id, str):
        return None
    return ToolOutput(call_id=call_id, output=_output_text(data.get("output", "")))


def items_to_messages(items: Sequence[object]) -> list[ChatMessage]:
    """Turn saved session items into chat messages, oldest first.

    Each tool output goes into its tool call.
    """
    messages: list[ChatMessage] = []
    calls: dict[str, int] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        output = tool_output(item)
        if output is not None:
            index = calls.get(output.call_id)
            if index is not None:
                message = messages[index]
                if message.tool is not None:
                    tool = replace(message.tool, output=output.output)
                    messages[index] = replace(message, tool=tool)
            continue
        message = item_to_message(item)
        if message is None:
            continue
        if message.role == "tool":
            if message.id in calls:
                # The same call again, for example with a new status.
                messages[calls[message.id]] = message
                continue
            calls[message.id] = len(messages)
        messages.append(message)
    return messages


def stream_event_to_chat_event(event: ServerStreamEvent) -> ChatEvent | None:  # noqa: PLR0911 - one branch per event.
    """Turn one Omnigent session stream event into a chat event, or ``None``."""
    match event:
        case OutputTextDeltaEvent():
            return TextDelta(delta=event.delta)
        case ReasoningTextDeltaEvent() | ReasoningSummaryTextDeltaEvent():
            return ReasoningDelta(delta=event.delta)
        case OutputItemDoneEvent():
            output = tool_output(event.item)
            if output is not None:
                return output
            message = item_to_message(event.item)
            return MessageDone(message=message) if message is not None else None
        case SessionUsageEvent():
            return UsageChanged(
                usage=Usage(
                    context_tokens=event.context_tokens,
                    context_window=event.context_window,
                    cost_usd=None if event.cost_hidden else event.total_cost_usd,
                )
            )
        case SessionStatusEvent():
            error = event.error
            text = (error.message or error.code) if error is not None else None
            return StatusChanged(status=event.status, error=text)
        case SessionHeartbeatEvent() | HeartbeatEvent():
            return KeepAlive()
    return None
