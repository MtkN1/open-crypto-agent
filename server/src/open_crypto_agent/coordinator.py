"""The coordinator: one Omnigent agent and one long chat session with it."""

import io
import tarfile
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

import httpx2

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path

    from omnigent_client import OmnigentClient

AGENT_NAME = "coordinator"
LABEL_KEY = "oca.role"
LABEL_VALUE = "coordinator"

type Role = Literal["user", "assistant", "error"]


@dataclass(frozen=True)
class Harness:
    """A harness you can run the coordinator on.

    ``status`` is ``ready``, ``needs-auth``, ``binary-missing``, or
    ``unavailable``, as the Omnigent host reports it. ``label`` is the
    name Omnigent gives the harness, if it gives one.
    """

    id: str
    status: str
    label: str | None = None


@dataclass(frozen=True)
class Model:
    """A model a harness can use."""

    id: str
    name: str
    default: bool = False


@dataclass(frozen=True)
class CoordinatorInfo:
    """The coordinator session."""

    session_id: str
    harness: str | None
    model: str | None
    status: str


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


@dataclass(frozen=True)
class KeepAlive:
    """Nothing happened, but the stream is still alive."""


type ChatEvent = TextDelta | MessageDone | StatusChanged | KeepAlive


class CoordinatorError(Exception):
    """Something the web client should show to the person."""


class NoCoordinatorError(CoordinatorError):
    """The coordinator does not exist yet."""

    def __init__(self) -> None:
        super().__init__("the coordinator does not exist yet")


class CoordinatorExistsError(CoordinatorError):
    """The coordinator already exists."""

    def __init__(self) -> None:
        super().__init__("the coordinator already exists")


def bundle_agent(path: Path, harness: str) -> bytes:
    """Pack an agent directory into a gzipped tarball, with ``harness`` set.

    ``config.yaml`` must not have an ``executor`` block. This adds one.
    """
    config_path = path / "config.yaml"
    if not config_path.is_file():
        msg = f"{path} has no config.yaml"
        raise CoordinatorError(msg)
    config = config_path.read_text()
    if any(line.startswith("executor:") for line in config.splitlines()):
        msg = f"{config_path} must not set executor; the app sets the harness"
        raise CoordinatorError(msg)
    config = (
        config.rstrip("\n")
        + f"\n\nexecutor:\n  type: omnigent\n  config:\n    harness: {harness}\n"
    )
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        _add_bytes(tar, "config.yaml", config.encode())
        for file in sorted(p for p in path.rglob("*") if p.is_file()):
            if file != config_path:
                tar.add(file, arcname=file.relative_to(path).as_posix())
    return buffer.getvalue()


def _add_bytes(tar: tarfile.TarFile, name: str, data: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    tar.addfile(info, io.BytesIO(data))


def harness_status(value: object) -> str:
    """Turn a host's harness readiness value into a status word."""
    if value is True:
        return "ready"
    if isinstance(value, str) and value:
        return value
    return "unavailable"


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
        # Omnigent also stores notes it writes itself as user messages, such
        # as "[System: model changed to ...]". Only show what the person wrote.
        shown = role == "assistant" or (
            role == "user" and data.get("user_authored") is True
        )
        text = _content_text(data.get("content"))
        if not shown or not text:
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
    if kind in {"session.heartbeat", "heartbeat"}:
        return KeepAlive()
    return None


class Coordinator:
    """The coordinator agent and its one long session, on an Omnigent server."""

    def __init__(
        self,
        client: OmnigentClient,
        *,
        base_url: str,
        agent_dir: Path,
        workspace: str,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = client
        self._agent_dir = agent_dir
        self._workspace = workspace
        # omnigent-client has no calls for agents, hosts, and model options,
        # so this client calls those Omnigent routes directly.
        self._http = httpx2.AsyncClient(
            base_url=base_url.rstrip("/"), transport=transport
        )
        self._session_id: str | None = None

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _get_json(self, path: str) -> Any:  # noqa: ANN401 - JSON.
        response = await self._http.get(path)
        if response.status_code >= httpx2.codes.BAD_REQUEST:
            msg = f"Omnigent {path} failed: {response.status_code} {response.text}"
            raise CoordinatorError(msg)
        return response.json()

    async def _host(self) -> dict[str, Any]:
        hosts = (await self._get_json("/v1/hosts")).get("hosts") or []
        online = [
            h
            for h in hosts
            if h.get("status") == "online" and not h.get("sandbox_provider")
        ]
        if not online:
            msg = "no Omnigent host is online. Run `omnigent start` first."
            raise CoordinatorError(msg)
        return online[0]

    async def harnesses(self) -> list[Harness]:
        """List the harnesses the Omnigent web UI offers, with host status.

        The list is the harnesses of the server's built-in agents, which
        is what the web UI shows when you start a new session.
        """
        agents = (await self._get_json("/v1/agents")).get("data") or []
        names = sorted(
            {a["harness"] for a in agents if a.get("builtin") and a.get("harness")}
        )
        readiness = (await self._host()).get("configured_harnesses") or {}
        labels = await self._harness_labels()
        return [
            Harness(
                id=name,
                status=harness_status(readiness.get(name)),
                label=labels.get(name),
            )
            for name in names
        ]

    async def _harness_labels(self) -> dict[str, str]:
        """Return the display names Omnigent has for some harnesses."""
        response = await self._http.get("/v1/harnesses")
        if response.status_code >= httpx2.codes.BAD_REQUEST:
            # Names are nice to have. The list works without them.
            return {}
        return {
            str(row["id"]): str(row["label"])
            for row in response.json().get("data") or []
            if isinstance(row, dict) and row.get("id") and row.get("label")
        }

    async def models(self, harness: str) -> list[Model]:
        """List the models the host offers for ``harness``."""
        host_id = (await self._host())["host_id"]
        path = f"/v1/hosts/{host_id}/harnesses/{harness}/model-options"
        response = await self._http.get(path)
        if response.status_code >= httpx2.codes.BAD_REQUEST:
            # Some harnesses cannot list models. The client then lets the
            # person keep the harness default.
            return []
        return [
            Model(
                id=str(row.get("model") or row["id"]),
                name=str(row.get("displayName") or row["id"]),
                default=bool(row.get("isDefault")),
            )
            for row in response.json().get("models") or []
            if isinstance(row, dict) and row.get("id")
        ]

    async def _find_session_id(self) -> str | None:
        if self._session_id is not None:
            return self._session_id
        sessions = await self._client.sessions.list(agent_name=AGENT_NAME, limit=100)
        for item in sessions:
            if item.labels.get(LABEL_KEY) == LABEL_VALUE and not item.archived:
                self._session_id = item.id
                return item.id
        return None

    async def _require_session_id(self) -> str:
        session_id = await self._find_session_id()
        if session_id is None:
            raise NoCoordinatorError
        return session_id

    async def info(self) -> CoordinatorInfo | None:
        """Return the coordinator, or ``None`` if it does not exist yet."""
        session_id = await self._find_session_id()
        if session_id is None:
            return None
        session = await self._client.sessions.get(session_id, include_items=False)
        return CoordinatorInfo(
            session_id=session.id,
            harness=session.harness,
            model=session.model_override or session.llm_model,
            status=session.status,
        )

    async def create(self, harness: str, model: str | None) -> CoordinatorInfo:
        """Install the coordinator agent with ``harness`` and create its session."""
        if await self._find_session_id() is not None:
            raise CoordinatorExistsError
        known = {h.id for h in await self.harnesses()}
        if harness not in known:
            msg = f"unknown harness {harness!r}"
            raise CoordinatorError(msg)
        agent_id = await self._install_agent(harness)
        host_id = (await self._host())["host_id"]
        session = await self._client.sessions.create_from_agent_id(
            agent_id,
            title="Coordinator",
            labels={LABEL_KEY: LABEL_VALUE},
            workspace=self._workspace,
            host_id=host_id,
        )
        self._session_id = session.id
        if model:
            await self.set_model(model)
        info = await self.info()
        if info is None:  # pragma: no cover - the session was just created.
            raise NoCoordinatorError
        return info

    async def _install_agent(self, harness: str) -> str:
        bundle = bundle_agent(self._agent_dir, harness)
        response = await self._http.post(
            "/v1/agents",
            files={"bundle": ("bundle.tar.gz", bundle, "application/gzip")},
        )
        if response.status_code >= httpx2.codes.BAD_REQUEST:
            status = response.status_code
            msg = f"could not install the coordinator agent: {status} {response.text}"
            raise CoordinatorError(msg)
        agent = response.json()
        if agent.get("name") != AGENT_NAME:
            msg = f"the agent in {self._agent_dir} must be named {AGENT_NAME!r}"
            raise CoordinatorError(msg)
        return str(agent["id"])

    async def set_model(self, model: str | None) -> CoordinatorInfo:
        """Change the model. ``None`` goes back to the harness default."""
        session_id = await self._require_session_id()
        # silent: do not add a "[System: model changed]" message to the chat,
        # which would also start a new turn.
        await self._client.sessions.set_model_override(
            session_id, model_override=model, silent=True
        )
        info = await self.info()
        if info is None:  # pragma: no cover - the session exists.
            raise NoCoordinatorError
        return info

    async def messages(self) -> list[ChatMessage]:
        """Return the chat history, oldest first."""
        session = await self._client.sessions.get(await self._require_session_id())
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
        result = await self._client.sessions.post_event(
            await self._require_session_id(), event
        )
        return str(result.get("item_id", ""))

    async def events(self) -> AsyncIterator[ChatEvent]:
        """Follow the session live. It does not replay old events."""
        async for event in self._client.sessions.stream(
            await self._require_session_id()
        ):
            chat_event = stream_event_to_chat_event(event)
            if chat_event is not None:
                yield chat_event
