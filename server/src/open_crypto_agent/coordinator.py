"""Coordinators: Omnigent chat sessions with the coordinator agent.

You can have many. Each one runs on one harness and is one long chat.
"""

import io
import re
import tarfile
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

import httpx2
from omnigent.util.reasoning_effort import EFFORT_ORDER, efforts_for_harness
from omnigent_client import OmnigentError

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path

    from omnigent_client import OmnigentClient

AGENT_NAME = "coordinator"
LABEL_KEY = "oca.role"
LABEL_VALUE = "coordinator"
HARNESS_LABEL_KEY = "oca.harness"

type Role = Literal["user", "assistant", "error"]


@dataclass(frozen=True)
class Harness:
    """A harness you can run the coordinator on.

    ``status`` is ``ready``, ``needs-auth``, ``binary-missing``, or
    ``unavailable``, as the Omnigent host reports it. ``label`` is the
    name Omnigent gives the harness, if it gives one. ``efforts`` are the
    reasoning efforts the harness takes, weakest first. Empty if it takes none.
    """

    id: str
    status: str
    label: str | None = None
    efforts: tuple[str, ...] = ()


@dataclass(frozen=True)
class Model:
    """A model a harness can use.

    ``efforts`` are the reasoning efforts this model takes, weakest first.
    """

    id: str
    name: str
    default: bool = False
    efforts: tuple[str, ...] = ()


@dataclass(frozen=True)
class CoordinatorInfo:
    """One coordinator.

    ``model`` and ``effort`` are ``None`` for the harness default.
    """

    id: str
    name: str
    harness: str | None
    model: str | None
    status: str
    created_at: int
    effort: str | None = None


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
    """There is no coordinator with this id."""

    def __init__(self, coordinator_id: str) -> None:
        super().__init__(f"no coordinator with id {coordinator_id!r}")


def agent_name(harness: str) -> str:
    """Return the Omnigent agent name for the coordinator on ``harness``.

    Omnigent keeps one harness per agent, and a session follows the latest
    version of its agent. So each harness needs its own agent. Otherwise,
    installing the agent for a new harness would move old sessions to it.
    """
    return f"{AGENT_NAME}-{harness}"


def bundle_agent(path: Path, harness: str) -> bytes:
    """Pack an agent directory into a gzipped tarball for ``harness``.

    ``config.yaml`` must be named ``coordinator`` and must not have an
    ``executor`` block. This renames the agent with :func:`agent_name` and
    adds an ``executor`` block with the harness.
    """
    config_path = path / "config.yaml"
    if not config_path.is_file():
        msg = f"{path} has no config.yaml"
        raise CoordinatorError(msg)
    config = config_path.read_text()
    if any(line.startswith("executor:") for line in config.splitlines()):
        msg = f"{config_path} must not set executor; the app sets the harness"
        raise CoordinatorError(msg)
    lines = config.splitlines()
    if f"name: {AGENT_NAME}" not in lines:
        msg = f"{config_path} must have `name: {AGENT_NAME}`"
        raise CoordinatorError(msg)
    config = "\n".join(
        f"name: {agent_name(harness)}" if line == f"name: {AGENT_NAME}" else line
        for line in lines
    )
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


def harness_efforts(harness: str) -> tuple[str, ...]:
    """Return the reasoning efforts ``harness`` takes, weakest first.

    This is the list Omnigent itself checks against. A harness Omnigent does
    not know gets an empty list, so the app does not offer a choice for it.
    """
    known = efforts_for_harness(harness) or frozenset()
    return tuple(effort for effort in EFFORT_ORDER if effort in known)


def model_efforts(row: dict[str, Any], harness: str) -> tuple[str, ...]:
    """Return the reasoning efforts of one ``model-options`` row.

    Some harnesses (like ``codex-native``) list the efforts of each model.
    The others do not, so the model takes all the efforts of its harness.
    """
    listed = [
        option.get("reasoningEffort")
        for option in row.get("supportedReasoningEfforts") or []
        if isinstance(option, dict)
    ]
    found = tuple(e for e in dict.fromkeys(listed) if isinstance(e, str) and e)
    return found or harness_efforts(harness)


def _check_effort(harness: str, effort: str | None) -> None:
    if effort is None:
        return
    efforts = harness_efforts(harness)
    if effort not in efforts:
        allowed = ", ".join(efforts) or "none"
        msg = f"{harness} does not take effort {effort!r} (it takes: {allowed})"
        raise CoordinatorError(msg)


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
    if data.get("user_authored") is True:
        return True
    if data.get("is_meta") is True:
        return False
    return _NOTE.match(text.strip()) is None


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
        text = _content_text(data.get("content"))
        shown = role == "assistant" or (role == "user" and _is_person_text(data, text))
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


class Coordinators:
    """The coordinators of this app, on an Omnigent server."""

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
        # omnigent-client has no calls for agents, hosts, model options, and
        # session titles, so this client calls those Omnigent routes directly.
        self._http = httpx2.AsyncClient(
            base_url=base_url.rstrip("/"), transport=transport
        )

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
                efforts=harness_efforts(name),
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
                efforts=model_efforts(row, harness),
            )
            for row in response.json().get("models") or []
            if isinstance(row, dict) and row.get("id")
        ]

    async def list_all(self) -> list[CoordinatorInfo]:
        """Return all coordinators, newest first.

        The list does not know the model. :meth:`get` returns it.
        """
        sessions = await self._client.sessions.list(limit=1000)
        return [
            CoordinatorInfo(
                id=item.id,
                name=item.title or "Coordinator",
                harness=item.labels.get(HARNESS_LABEL_KEY),
                model=None,
                status=item.status,
                created_at=item.created_at,
                effort=item.reasoning_effort,
            )
            for item in sessions
            if item.labels.get(LABEL_KEY) == LABEL_VALUE and not item.archived
        ]

    async def get(self, coordinator_id: str) -> CoordinatorInfo:
        """Return one coordinator, with its model."""
        try:
            session = await self._client.sessions.get(
                coordinator_id, include_items=False
            )
        except OmnigentError as error:
            if error.status_code == httpx2.codes.NOT_FOUND:
                raise NoCoordinatorError(coordinator_id) from error
            raise
        if session.labels.get(LABEL_KEY) != LABEL_VALUE:
            # Another Omnigent session, not one of ours.
            raise NoCoordinatorError(coordinator_id)
        return CoordinatorInfo(
            id=session.id,
            name=session.title or "Coordinator",
            harness=session.harness,
            model=session.model_override or session.llm_model,
            status=session.status,
            created_at=session.created_at,
            effort=session.reasoning_effort,
        )

    async def create(
        self,
        harness: str,
        model: str | None,
        name: str,
        effort: str | None = None,
    ) -> CoordinatorInfo:
        """Create a coordinator on ``harness``, named ``name``.

        ``model`` and ``effort`` are ``None`` for the harness default.
        """
        known = {h.id for h in await self.harnesses()}
        if harness not in known:
            msg = f"unknown harness {harness!r}"
            raise CoordinatorError(msg)
        _check_effort(harness, effort)
        agent_id = await self._install_agent(harness)
        host_id = (await self._host())["host_id"]
        session = await self._client.sessions.create_from_agent_id(
            agent_id,
            title=name,
            labels={LABEL_KEY: LABEL_VALUE, HARNESS_LABEL_KEY: harness},
            workspace=self._workspace,
            host_id=host_id,
            # Set before the harness starts, so a native terminal like
            # claude-native starts with `--effort <effort>`.
            reasoning_effort=effort,
        )
        if model:
            return await self.set_model(session.id, model)
        return await self.get(session.id)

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
        return str(response.json()["id"])

    async def rename(self, coordinator_id: str, name: str) -> CoordinatorInfo:
        """Rename a coordinator."""
        await self.get(coordinator_id)
        response = await self._http.patch(
            f"/v1/sessions/{coordinator_id}", json={"title": name}
        )
        if response.status_code >= httpx2.codes.BAD_REQUEST:
            status = response.status_code
            msg = f"could not rename the coordinator: {status} {response.text}"
            raise CoordinatorError(msg)
        return await self.get(coordinator_id)

    async def set_model(
        self, coordinator_id: str, model: str | None
    ) -> CoordinatorInfo:
        """Change the model. ``None`` goes back to the harness default."""
        await self.get(coordinator_id)
        # silent: do not add a "[System: model changed]" message to the chat,
        # which would also start a new turn.
        await self._client.sessions.set_model_override(
            coordinator_id, model_override=model, silent=True
        )
        return await self.get(coordinator_id)

    async def set_effort(
        self, coordinator_id: str, effort: str | None
    ) -> CoordinatorInfo:
        """Change the reasoning effort. ``None`` goes back to the default.

        Not silent: Omnigent passes the change to a running harness. For
        claude-native it types ``/effort <effort>`` in the terminal. Unlike a
        model change, this adds no message to the chat.
        """
        info = await self.get(coordinator_id)
        if info.harness is not None:
            _check_effort(info.harness, effort)
        await self._client.sessions.set_reasoning_effort(
            coordinator_id, reasoning_effort=effort
        )
        return await self.get(coordinator_id)

    async def delete(self, coordinator_id: str) -> None:
        """Delete a coordinator and its chat for good."""
        await self.get(coordinator_id)
        await self._client.sessions.delete(coordinator_id)

    async def messages(self, coordinator_id: str) -> list[ChatMessage]:
        """Return the chat history, oldest first."""
        await self.get(coordinator_id)
        session = await self._client.sessions.get(coordinator_id)
        found = (
            item_to_message(item) for item in session.items if isinstance(item, dict)
        )
        return [message for message in found if message is not None]

    async def send(self, coordinator_id: str, text: str) -> str:
        """Send a user message. Returns the new item id."""
        await self.get(coordinator_id)
        event = {
            "type": "message",
            "data": {"role": "user", "content": [{"type": "input_text", "text": text}]},
        }
        result = await self._client.sessions.post_event(coordinator_id, event)
        return str(result.get("item_id", ""))

    async def events(self, coordinator_id: str) -> AsyncIterator[ChatEvent]:
        """Follow a coordinator live. It does not replay old events.

        Call :meth:`get` first to check that the coordinator exists.
        """
        async for event in self._client.sessions.stream(coordinator_id):
            chat_event = stream_event_to_chat_event(event)
            if chat_event is not None:
                yield chat_event
