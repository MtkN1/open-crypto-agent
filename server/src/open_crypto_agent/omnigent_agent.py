"""A chat agent that runs on an Omnigent server."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from omnigent_client import OmnigentClient, Session


class OmnigentChatAgent:
    """Send each message to an Omnigent agent and stream back the text.

    It keeps one Omnigent session for each AG-UI thread, in memory, so the
    agent remembers earlier turns until the app restarts.
    """

    def __init__(self, client: OmnigentClient, agent_name: str) -> None:
        self._client = client
        self._agent_name = agent_name
        self._sessions: dict[str, Session] = {}

    async def reply(self, thread_id: str, text: str) -> AsyncIterator[str]:
        session = self._sessions.get(thread_id)
        if session is None:
            session = self._client.session(model=self._agent_name)
            self._sessions[thread_id] = session
        stream = await session.query(text, stream=True)
        async for chunk in stream:
            yield chunk
