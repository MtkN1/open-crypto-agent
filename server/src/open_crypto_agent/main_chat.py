"""The main agent: one Omnigent agent and one long chat session with it."""

import io
import tarfile
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

import httpx

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path

    from omnigent_client import OmnigentClient

MAIN_AGENT_NAME = "main"
MAIN_LABEL_KEY = "oca.role"
MAIN_LABEL_VALUE = "main"

type Role = Literal["user", "assistant", "error"]


@dataclass(frozen=True)
class ChatMessage:
    """One message in the chat, in a shape that is easy for the web client."""

    id: str
    role: Role
    text: str
    created_at: int | None = None


@dataclass(frozen=True)
class TextDelta:
    """A new piece of the assistant's answer while it is being written."""

    delta: str


@dataclass(frozen=True)
class MessageDone:
    """A full message was saved in the session."""

    message: ChatMessage


@dataclass(frozen=True)
class StatusChanged:
    """The session status changed, for example to ``running`` or ``idle``."""

    status: str
    error: str | None = None


type ChatEvent = TextDelta | MessageDone | StatusChanged


class MainChatError(Exception):
    """The app cannot set up the main agent or its session."""


def bundle_agent_dir(path: Path) -> bytes:
    """Pack an agent directory (with ``config.yaml``) into a gzipped tarball."""
    if not (path / "config.yaml").is_file():
        msg = f"{path} has no config.yaml"
        raise MainChatError(msg)
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for file in sorted(p for p in path.rglob("*") if p.is_file()):
            tar.add(file, arcname=file.relative_to(path).as_posix())
    return buffer.getvalue()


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


def item_to_message(item: dict[str, Any]) -> ChatMessage | None:
    """Turn one Omnigent session item into a chat message.

    Returns ``None`` for items the chat does not show, such as tool calls.
    """
    item_id = str(item.get("id", ""))
    created_at = item.get("created_at")
    created = created_at if isinstance(created_at, int) else None
    data = item.get("data")
    if not isinstance(data, dict):
        return None
    if item.get("type") == "message":
        role = data.get("role")
        if role not in {"user", "assistant"}:
            return None
        text = _content_text(data.get("content"))
        if not text:
            return None
        return ChatMessage(id=item_id, role=role, text=text, created_at=created)
    if item.get("type") == "error":
        text = str(data.get("message") or data.get("code") or "Unknown error")
        return ChatMessage(id=item_id, role="error", text=text, created_at=created)
    return None


def _error_text(error: object) -> str | None:
    if error is None:
        return None
    if isinstance(error, dict):
        text = error.get("message") or error.get("code")
    else:
        text = getattr(error, "message", None) or getattr(error, "code", None)
    return str(text or error)


def stream_event_to_chat_event(event: Any) -> ChatEvent | None:  # noqa: ANN401 - Omnigent event union.
    """Turn one Omnigent session stream event into a chat event, or ``None``."""
    kind = getattr(event, "type", None)
    if kind == "response.output_text.delta":
        return TextDelta(delta=event.delta)
    if kind == "response.output_item.done":
        message = item_to_message(event.item)
        return MessageDone(message=message) if message is not None else None
    if kind == "session.status":
        return StatusChanged(status=event.status, error=_error_text(event.error))
    return None


class MainChat:
    """The main agent and its one long session, on an Omnigent server."""

    def __init__(
        self,
        client: OmnigentClient,
        *,
        base_url: str,
        agent_dir: Path,
        workspace: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = client
        self._base_url = base_url.rstrip("/")
        self._agent_dir = agent_dir
        self._workspace = workspace
        self._transport = transport
        self._session_id: str | None = None

    @property
    def session_id(self) -> str:
        if self._session_id is None:
            msg = "call ensure() first"
            raise MainChatError(msg)
        return self._session_id

    async def ensure(self) -> str:
        """Install the main agent and find or create the main session.

        The agent is installed from the repository on every start, so a
        change to its definition reaches the session on the next turn.
        Returns the session id.
        """
        agent_id = await self._install_agent()
        sessions = await self._client.sessions.list(agent_id=agent_id, limit=100)
        for item in sessions:
            if (
                item.labels.get(MAIN_LABEL_KEY) == MAIN_LABEL_VALUE
                and not item.archived
            ):
                self._session_id = item.id
                return item.id
        self._session_id = await self._create_session(agent_id)
        return self._session_id

    async def _install_agent(self) -> str:
        bundle = bundle_agent_dir(self._agent_dir)
        # omnigent-client has no call for this, so post the bundle the same
        # way `omnigent agent add` does.
        async with httpx.AsyncClient(
            base_url=self._base_url, transport=self._transport
        ) as http:
            response = await http.post(
                "/v1/agents",
                files={"bundle": ("bundle.tar.gz", bundle, "application/gzip")},
            )
        if response.status_code >= httpx.codes.BAD_REQUEST:
            status = response.status_code
            msg = f"could not install the main agent: {status} {response.text}"
            raise MainChatError(msg)
        agent = response.json()
        if agent.get("name") != MAIN_AGENT_NAME:
            msg = f"the agent in {self._agent_dir} must be named {MAIN_AGENT_NAME!r}"
            raise MainChatError(msg)
        return str(agent["id"])

    async def _create_session(self, agent_id: str) -> str:
        hosts = await self._client.sessions.list_launch_hosts()
        host = next((h for h in hosts if h.launchable), None)
        if host is None:
            msg = "no Omnigent host is online. Run `omnigent start` first."
            raise MainChatError(msg)
        session = await self._client.sessions.create_from_agent_id(
            agent_id,
            title="Main",
            labels={MAIN_LABEL_KEY: MAIN_LABEL_VALUE},
            workspace=self._workspace,
            host_id=host.host_id,
        )
        return session.id

    async def messages(self) -> list[ChatMessage]:
        """Return the chat history, oldest first."""
        session = await self._client.sessions.get(self.session_id)
        found = (
            item_to_message(item) for item in session.items if isinstance(item, dict)
        )
        return [message for message in found if message is not None]

    async def send(self, text: str) -> str:
        """Send a user message. Returns the new item id."""
        event = {
            "type": "message",
            "data": {"role": "user", "content": [{"type": "input_text", "text": text}]},
        }
        result = await self._client.sessions.post_event(self.session_id, event)
        return str(result.get("item_id", ""))

    async def events(self) -> AsyncIterator[ChatEvent]:
        """Follow the session live. It does not replay old events."""
        async for event in self._client.sessions.stream(self.session_id):
            chat_event = stream_event_to_chat_event(event)
            if chat_event is not None:
                yield chat_event
