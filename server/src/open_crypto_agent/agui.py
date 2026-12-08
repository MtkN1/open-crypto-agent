"""Turn an agent's text stream into AG-UI events."""

from typing import TYPE_CHECKING, Protocol
from uuid import uuid4

from ag_ui.core import (
    BaseEvent,
    RunAgentInput,
    RunErrorEvent,
    RunFinishedEvent,
    RunStartedEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
    UserMessage,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


class ChatAgent(Protocol):
    """An agent that answers one user message with a stream of text."""

    def reply(self, thread_id: str, text: str) -> AsyncIterator[str]:
        """Stream the answer to ``text`` in the conversation ``thread_id``."""
        ...


def last_user_text(run_input: RunAgentInput) -> str:
    """Return the text of the newest user message, or an empty string."""
    for message in reversed(run_input.messages):
        if isinstance(message, UserMessage):
            if isinstance(message.content, str):
                return message.content
            return "".join(getattr(part, "text", "") for part in message.content)
    return ""


async def run_events(
    run_input: RunAgentInput, agent: ChatAgent
) -> AsyncIterator[BaseEvent]:
    """Run ``agent`` on the newest user message and yield AG-UI events.

    The run always ends with RUN_FINISHED or RUN_ERROR.
    """
    thread_id = run_input.thread_id
    run_id = run_input.run_id
    yield RunStartedEvent(thread_id=thread_id, run_id=run_id)

    text = last_user_text(run_input)
    if not text:
        yield RunErrorEvent(message="No user message to answer.")
        return

    message_id = str(uuid4())
    started = False
    try:
        async for chunk in agent.reply(thread_id, text):
            if not chunk:
                continue
            if not started:
                yield TextMessageStartEvent(message_id=message_id, role="assistant")
                started = True
            yield TextMessageContentEvent(message_id=message_id, delta=chunk)
    except Exception as error:  # noqa: BLE001 - every failure must end the run.
        yield RunErrorEvent(message=str(error) or type(error).__name__)
        return

    if started:
        yield TextMessageEndEvent(message_id=message_id)
    yield RunFinishedEvent(thread_id=thread_id, run_id=run_id)
