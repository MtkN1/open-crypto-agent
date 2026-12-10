"""Agents: Omnigent chat sessions, each with one role.

A role is one agent definition in the repository, in ``agents/<role>/``.
The built-in roles are the coordinator, the research agent, and the worker.
You can have many agents of each role. Each one runs on one harness and is
one long chat.
"""

import io
import json
import re
import tarfile
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Literal

import httpx  # omnigent-client uses it, so it is always there.
import httpx2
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
from omnigent.util.reasoning_effort import EFFORT_ORDER, efforts_for_harness
from omnigent_client import OmnigentError

# The session rows that SessionsNamespace returns. omnigent-client does not
# export them by name. The version is pinned, and test_omnigent_contract.py
# fails if they change.
from omnigent_client._sessions import Session, SessionListItem

from open_crypto_agent.onboarding import ONBOARDING_PREFIX

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator, Sequence
    from pathlib import Path

    from omnigent_client import OmnigentClient

ROLES = ("coordinator", "research", "worker")
"""The built-in roles. Each one has a folder ``agents/<role>/``."""

ROLE_LABEL_KEY = "oca.role"
HARNESS_LABEL_KEY = "oca.harness"
SCHEDULE_LABEL_KEY = "oca.schedule"
"""``on`` or ``off``: whether the app wakes the agent on a schedule."""
EVERY_LABEL_KEY = "oca.schedule.every"
"""Minutes between two scheduled runs, like ``30``."""

DEFAULT_EVERY = 30
"""Minutes between two scheduled runs, when nobody picks a number."""
MIN_EVERY = 1
MAX_EVERY = 24 * 60

SCHEDULED_ROLES = ("research", "worker")
"""The roles whose new agents have the schedule on by default.

The coordinator talks with the person, so its schedule starts off.
"""

WORKSPACE_FILE = "WORKSPACE.md"
"""The workspace rules in ``agents/``. The app adds them to every role's prompt."""

OPERATIONS_FILE = "OPERATIONS.md"
"""The rules for secrets, bots, deploys, and backups in ``agents/``.

The app adds them to every role's prompt, after the workspace rules.
"""

NO_SANDBOX = """
os_env:
  type: caller_process
  sandbox:
    type: none
"""
"""Run agents without the Omnigent sandbox.

Agents have the same rights as the person who runs the app. They need this
to use tools like ``aws``, ``gcloud``, and ``gh`` with the person's login,
which live in the home folder that the sandbox hides.
"""

PROMPT_FILE = "AGENTS.md"

SCHEDULED_FILE = "SCHEDULED.md"
"""The steps of a scheduled run, in a role's folder, like ``agents/worker/``.

The scheduler adds them to each scheduled run message, not to the prompt,
so they do not count against the prompt size limit.
"""

SCHEDULED_PREFIX = "[Scheduled run]"
"""How a scheduled run message starts. The chat shows only its first part."""

MCP_ROLES = ("coordinator", "research")
"""The roles that get the app's MCP tools (see ``mcp_tools.py``).

Workers do not create agents, so they do not get them.
"""

MCP_SERVER_KEY = "open_crypto_agent"
"""The name of the app's MCP server in an agent's ``config.yaml``."""

type Speaker = Literal["user", "assistant", "error", "tool", "reasoning"]


@dataclass(frozen=True)
class Harness:
    """A harness you can run an agent on.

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
class Schedule:
    """When the app wakes an agent on its own.

    When ``enabled``, the app sends the agent a message every ``every``
    minutes, unless the agent is still busy. The app keeps the schedule in
    the agent's Omnigent session labels, so it stays when the app restarts.
    """

    enabled: bool = False
    every: int = DEFAULT_EVERY


def check_every(every: int) -> None:
    """Raise :class:`AgentError` if ``every`` minutes is out of range."""
    if not MIN_EVERY <= every <= MAX_EVERY:
        msg = f"every must be {MIN_EVERY} to {MAX_EVERY} minutes, not {every}"
        raise AgentError(msg)


def default_schedule(role: str) -> Schedule:
    """Return the schedule a new agent of ``role`` gets."""
    return Schedule(enabled=role in SCHEDULED_ROLES)


def schedule_from_labels(labels: dict[str, str]) -> Schedule:
    """Read a schedule from session labels. No labels means off."""
    try:
        every = int(labels.get(EVERY_LABEL_KEY, DEFAULT_EVERY))
    except ValueError:
        every = DEFAULT_EVERY
    if not MIN_EVERY <= every <= MAX_EVERY:
        every = DEFAULT_EVERY
    return Schedule(enabled=labels.get(SCHEDULE_LABEL_KEY) == "on", every=every)


def schedule_labels(schedule: Schedule) -> dict[str, str]:
    """Return the session labels for ``schedule``."""
    return {
        SCHEDULE_LABEL_KEY: "on" if schedule.enabled else "off",
        EVERY_LABEL_KEY: str(schedule.every),
    }


@dataclass(frozen=True)
class AgentInfo:
    """One agent: an Omnigent session with a role.

    ``model`` and ``effort`` are ``None`` for the harness default.
    """

    id: str
    role: str
    name: str
    harness: str | None
    model: str | None
    status: str
    created_at: int
    effort: str | None = None
    schedule: Schedule = Schedule()
    usage: Usage | None = None
    """``None`` in the list. :meth:`Agents.get` fills it in."""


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


@dataclass(frozen=True)
class Transports:
    """Where the Omnigent requests go. ``None`` is the network.

    ``client`` is for ``OmnigentClient`` (``httpx``), ``direct`` for the
    routes the app calls itself (``httpx2``). Tests use these to talk to an
    emulator instead of a real server.
    """

    client: httpx.AsyncBaseTransport | None = None
    direct: httpx2.AsyncBaseTransport | None = None


class AgentError(Exception):
    """Something the web client should show to the person."""


class OmnigentUnavailableError(AgentError):
    """Omnigent did not answer, or failed on its side.

    The API answers ``502`` for this, not ``400``: the person did nothing
    wrong, but Omnigent may not be running.
    """

    def __init__(self, what: str, reason: str) -> None:
        super().__init__(
            f"Omnigent did not answer when the app tried to {what}: {reason}. "
            "Check that it runs (pitchfork logs omnigent)."
        )


def _omnigent_error(
    what: str, status: int | None, text: str, agent_id: str | None
) -> AgentError:
    """Return the error for an Omnigent answer with ``status``."""
    if status is None or status >= httpx2.codes.INTERNAL_SERVER_ERROR:
        return OmnigentUnavailableError(what, text)
    if status == httpx2.codes.NOT_FOUND and agent_id is not None:
        return NoAgentError(agent_id)
    return AgentError(f"could not {what}: {text}")


class NoAgentError(AgentError):
    """There is no agent with this id."""

    def __init__(self, agent_id: str) -> None:
        super().__init__(f"no agent with id {agent_id!r}")


def agent_name(role: str, harness: str) -> str:
    """Return the Omnigent agent name for ``role`` on ``harness``.

    Omnigent keeps one harness per agent, and a session follows the latest
    version of its agent. So each role needs its own agent on each harness.
    Otherwise, installing the agent for a new harness would move old
    sessions to it.
    """
    return f"{role}-{harness}"


def bundle_agent(  # noqa: PLR0913 - keyword-only settings.
    path: Path,
    role: str,
    harness: str,
    *,
    rules: Sequence[Path] = (),
    mcp_url: str | None = None,
    mcp_version: str | None = None,
) -> bytes:
    """Pack the agent directory of ``role`` into a gzipped tarball.

    ``config.yaml`` must be named ``role`` and must not have an
    ``executor`` block. This renames the agent with :func:`agent_name` and
    adds an ``executor`` block with the harness, and an ``os_env`` block
    that turns off the sandbox (see :data:`NO_SANDBOX`).

    The text of each file in ``rules`` that exists goes at the end of
    ``AGENTS.md``, in order, so every role follows the same rules (the
    workspace rules, then the operations rules).

    If ``mcp_url`` is set, this adds the app's MCP server at that URL to
    ``config.yaml``. Then ``config.yaml`` must not have a ``tools`` block.
    ``mcp_version`` (see :func:`~open_crypto_agent.mcp_tools.tools_version`)
    goes in the URL as ``?v=<version>``. When the app's tools change, the
    URL changes too, so Omnigent asks the server for its tools again and
    gives the new tools to running sessions. With the same URL, Omnigent
    keeps the tools it found before.
    """
    config_path = path / "config.yaml"
    if not config_path.is_file():
        msg = f"{path} has no config.yaml"
        raise AgentError(msg)
    config = config_path.read_text()
    _check_config(config_path, config, mcp_url=mcp_url)
    lines = config.splitlines()
    if f"name: {role}" not in lines:
        msg = f"{config_path} must have `name: {role}`"
        raise AgentError(msg)
    config = "\n".join(
        f"name: {agent_name(role, harness)}" if line == f"name: {role}" else line
        for line in lines
    )
    config = (
        config.rstrip("\n")
        + f"\n\nexecutor:\n  type: omnigent\n  config:\n    harness: {harness}\n"
        + NO_SANDBOX
    )
    if mcp_url:
        url = f"{mcp_url}?v={mcp_version}" if mcp_version else mcp_url
        config += f"\ntools:\n  {MCP_SERVER_KEY}:\n    type: mcp\n    url: {url}\n"
    prompt_path = path / PROMPT_FILE
    prompt = prompt_path.read_text() if prompt_path.is_file() else ""
    for rule in rules:
        if rule.is_file():
            prompt = prompt.rstrip("\n") + "\n\n" + rule.read_text()
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        _add_bytes(tar, "config.yaml", config.encode())
        if prompt:
            _add_bytes(tar, PROMPT_FILE, prompt.encode())
        for file in sorted(p for p in path.rglob("*") if p.is_file()):
            if file not in {config_path, prompt_path}:
                tar.add(file, arcname=file.relative_to(path).as_posix())
    return buffer.getvalue()


def _check_config(config_path: Path, config: str, *, mcp_url: str | None) -> None:
    """Raise ``AgentError`` if ``config.yaml`` sets what the app sets."""
    keys = {line.partition(":")[0] for line in config.splitlines()}
    for key in ("executor", "os_env"):
        if key in keys:
            msg = f"{config_path} must not set {key}; the app sets it"
            raise AgentError(msg)
    if mcp_url and "tools" in keys:
        msg = f"{config_path} must not set tools; the app adds its MCP server"
        raise AgentError(msg)


def _add_bytes(tar: tarfile.TarFile, name: str, data: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    tar.addfile(info, io.BytesIO(data))


def check_role(role: str) -> None:
    """Raise :class:`AgentError` if ``role`` is not a built-in role."""
    if role not in ROLES:
        allowed = ", ".join(ROLES)
        msg = f"unknown role {role!r} (roles: {allowed})"
        raise AgentError(msg)


def default_name(role: str) -> str:
    """Return the name of an agent of ``role`` that has no title."""
    names = {"coordinator": "Coordinator", "research": "Research agent"}
    return names.get(role, role.capitalize())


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
        raise AgentError(msg)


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


PAGE_SIZE = 1000
"""Sessions per page when the app lists them. Omnigent takes at most 1000."""


def _agent_info(session: Session | SessionListItem) -> AgentInfo:
    """Return the agent of one of our sessions.

    Only one ``Session`` has the model and the usage. The list does not.
    """
    role = session.labels[ROLE_LABEL_KEY]
    if isinstance(session, Session):
        harness = session.labels.get(HARNESS_LABEL_KEY) or session.harness
        model = session.model_override or session.llm_model
        usage = Usage(
            context_tokens=session.last_total_tokens,
            context_window=session.context_window,
            cost_usd=session.total_cost_usd,
        )
    else:
        harness, model, usage = session.labels.get(HARNESS_LABEL_KEY), None, None
    return AgentInfo(
        id=session.id,
        role=role,
        name=session.title or default_name(role),
        harness=harness,
        model=model,
        status=session.status,
        created_at=session.created_at,
        effort=session.reasoning_effort,
        schedule=schedule_from_labels(session.labels),
        usage=usage,
    )


class Agents:
    """The agents of this app, on an Omnigent server.

    ``agents_dir`` is the ``agents/`` folder: one folder per role, and the
    shared ``WORKSPACE.md``. ``mcp_url`` is where the coordinator and
    research agents reach the app's MCP tools. ``None`` leaves them out.
    ``mcp_version`` is the version of those tools (see :func:`bundle_agent`).
    """

    def __init__(  # noqa: PLR0913 - keyword-only settings.
        self,
        client: OmnigentClient,
        *,
        base_url: str,
        agents_dir: Path,
        workspace: str,
        mcp_url: str | None = None,
        mcp_version: str | None = None,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = client
        self._agents_dir = agents_dir
        self._mcp_url = mcp_url
        self._mcp_version = mcp_version
        self._workspace = workspace
        # omnigent-client has no calls for agents, hosts, model options, and
        # session titles, so this client calls those Omnigent routes directly.
        self._http = httpx2.AsyncClient(
            base_url=base_url.rstrip("/"), transport=transport
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    @asynccontextmanager
    async def _calling(
        self, what: str, agent_id: str | None = None
    ) -> AsyncGenerator[None]:
        """Turn every Omnigent failure in the block into an :class:`AgentError`.

        ``what`` says what the app tried, like ``rename the agent``. A
        connection error, a timeout, or a ``5xx`` answer is an
        :class:`OmnigentUnavailableError`. A ``404`` for ``agent_id`` is a
        :class:`NoAgentError`. Any other ``4xx`` keeps Omnigent's message.
        """
        try:
            yield
        except OmnigentError as error:
            raise _omnigent_error(
                what, error.status_code, str(error), agent_id
            ) from error
        except (httpx.TransportError, httpx2.TransportError) as error:
            raise OmnigentUnavailableError(
                what, str(error) or type(error).__name__
            ) from error

    def _check(
        self, response: httpx2.Response, what: str, agent_id: str | None = None
    ) -> None:
        """Raise like :meth:`_calling` if ``response`` is an error."""
        if response.status_code >= httpx2.codes.BAD_REQUEST:
            text = f"{response.status_code} {response.text}"
            raise _omnigent_error(what, response.status_code, text, agent_id)

    async def _get_json(self, path: str, what: str) -> Any:  # noqa: ANN401 - JSON.
        async with self._calling(what):
            response = await self._http.get(path)
        self._check(response, what)
        return response.json()

    async def _host(self) -> dict[str, Any]:
        hosts = (await self._get_json("/v1/hosts", "list the hosts")).get("hosts") or []
        online = [
            h
            for h in hosts
            if h.get("status") == "online" and not h.get("sandbox_provider")
        ]
        if not online:
            msg = "no Omnigent host is online. Run `omnigent start` first."
            raise AgentError(msg)
        return online[0]

    async def harnesses(self) -> list[Harness]:
        """List the harnesses the Omnigent web UI offers, with host status.

        The list is the harnesses of the server's built-in agents, which
        is what the web UI shows when you start a new session.
        """
        return await self._harnesses(await self._host())

    async def _harnesses(self, host: dict[str, Any]) -> list[Harness]:
        catalog = await self._get_json("/v1/agents", "list the harnesses")
        agents = catalog.get("data") or []
        names = sorted(
            {a["harness"] for a in agents if a.get("builtin") and a.get("harness")}
        )
        readiness = host.get("configured_harnesses") or {}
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
        async with self._calling("list the harness names"):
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
        async with self._calling("list the models"):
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

    async def list_all(self, role: str | None = None) -> list[AgentInfo]:
        """Return all agents, or the agents of one role, newest first.

        The list does not know the model. :meth:`get` returns it.
        """
        sessions: list[SessionListItem] = []
        after = None
        while True:
            # Omnigent lists every session on this machine, also the ones
            # made in its own web UI, so there may be more than one page.
            async with self._calling("list the agents"):
                page = await self._client.sessions.list(limit=PAGE_SIZE, after=after)
            sessions += page
            if len(page) < PAGE_SIZE:
                break
            after = page[-1].id
        return [
            _agent_info(item)
            for item in sessions
            if item.labels.get(ROLE_LABEL_KEY) in ROLES
            and (role is None or item.labels[ROLE_LABEL_KEY] == role)
            and not item.archived
        ]

    async def _owned(self, agent_id: str, *, items: bool = False) -> Session:
        """Return the session of one of our agents, maybe with its items."""
        async with self._calling("read the agent", agent_id):
            session = await self._client.sessions.get(agent_id, include_items=items)
        if session.labels.get(ROLE_LABEL_KEY) not in ROLES:
            # Another Omnigent session, not one of ours.
            raise NoAgentError(agent_id)
        return session

    async def get(self, agent_id: str) -> AgentInfo:
        """Return one agent, with its model."""
        return _agent_info(await self._owned(agent_id))

    async def create(  # noqa: PLR0913 - optional choices.
        self,
        role: str,
        harness: str,
        model: str | None,
        name: str,
        effort: str | None = None,
        *,
        schedule: Schedule | None = None,
    ) -> AgentInfo:
        """Create an agent of ``role`` on ``harness``, named ``name``.

        ``model`` and ``effort`` are ``None`` for the harness default.
        ``schedule`` is ``None`` for the default of the role
        (see :func:`default_schedule`).
        """
        check_role(role)
        schedule = schedule or default_schedule(role)
        check_every(schedule.every)
        host = await self._host()
        known = {h.id for h in await self._harnesses(host)}
        if harness not in known:
            msg = f"unknown harness {harness!r}"
            raise AgentError(msg)
        _check_effort(harness, effort)
        omnigent_agent_id = await self.install(role, harness)
        async with self._calling("create the agent"):
            session = await self._client.sessions.create_from_agent_id(
                omnigent_agent_id,
                title=name,
                labels={
                    ROLE_LABEL_KEY: role,
                    HARNESS_LABEL_KEY: harness,
                    **schedule_labels(schedule),
                },
                workspace=self._workspace,
                host_id=host["host_id"],
                # Set before the harness starts, so a native terminal like
                # claude-native starts with `--effort <effort>`.
                reasoning_effort=effort,
            )
        if model:
            session = await self._set_model(session.id, model)
        return _agent_info(session)

    async def install(self, role: str, harness: str) -> str:
        """Install the Omnigent agent for ``role`` on ``harness``. Return its id.

        Installing the same files again returns the same id and changes
        nothing.
        """
        bundle = bundle_agent(
            self._agents_dir / role,
            role,
            harness,
            rules=[
                self._agents_dir / WORKSPACE_FILE,
                self._agents_dir / OPERATIONS_FILE,
            ],
            mcp_url=self._mcp_url if role in MCP_ROLES else None,
            mcp_version=self._mcp_version,
        )
        what = f"install the {role} agent"
        async with self._calling(what):
            response = await self._http.post(
                "/v1/agents",
                files={"bundle": ("bundle.tar.gz", bundle, "application/gzip")},
            )
        self._check(response, what)
        return str(response.json()["id"])

    async def update_installed(self) -> list[str]:
        """Install again the Omnigent agents that the agents of this app use.

        The app installs an Omnigent agent only when it creates an agent.
        So after an update of this app (new MCP tools, a new ``AGENTS.md``),
        the old agents would keep the old version. Omnigent gives the new
        version to each session that uses the agent: new tools on its next
        turn, and a new prompt the next time its harness starts.

        Installing the same files again changes nothing. Returns the names
        of the Omnigent agents, like ``coordinator-claude-native``.
        """
        pairs = sorted(
            {
                (agent.role, agent.harness)
                for agent in await self.list_all()
                if agent.harness is not None
            }
        )
        for role, harness in pairs:
            await self.install(role, harness)
        return [agent_name(role, harness) for role, harness in pairs]

    async def rename(self, agent_id: str, name: str) -> AgentInfo:
        """Rename an agent."""
        await self._owned(agent_id)
        what = "rename the agent"
        async with self._calling(what, agent_id):
            response = await self._http.patch(
                f"/v1/sessions/{agent_id}", json={"title": name}
            )
        self._check(response, what, agent_id)
        # Omnigent answers with the changed session.
        return _agent_info(Session.from_dict(response.json()))

    async def set_model(self, agent_id: str, model: str | None) -> AgentInfo:
        """Change the model. ``None`` goes back to the harness default."""
        await self._owned(agent_id)
        return _agent_info(await self._set_model(agent_id, model))

    async def _set_model(self, agent_id: str, model: str | None) -> Session:
        async with self._calling("change the model", agent_id):
            # silent: do not add a "[System: model changed]" message to the
            # chat, which would also start a new turn.
            return await self._client.sessions.set_model_override(
                agent_id, model_override=model, silent=True
            )

    async def set_effort(self, agent_id: str, effort: str | None) -> AgentInfo:
        """Change the reasoning effort. ``None`` goes back to the default.

        Not silent: Omnigent passes the change to a running harness. For
        claude-native it types ``/effort <effort>`` in the terminal. Unlike a
        model change, this adds no message to the chat.
        """
        info = await self.get(agent_id)
        if info.harness is not None:
            _check_effort(info.harness, effort)
        async with self._calling("change the effort", agent_id):
            session = await self._client.sessions.set_reasoning_effort(
                agent_id, reasoning_effort=effort
            )
        return _agent_info(session)

    async def set_schedule(
        self, agent_id: str, *, enabled: bool | None = None, every: int | None = None
    ) -> AgentInfo:
        """Turn the schedule on or off, or change its minutes.

        ``None`` keeps what the agent has now.
        """
        info = await self.get(agent_id)
        schedule = Schedule(
            enabled=info.schedule.enabled if enabled is None else enabled,
            every=info.schedule.every if every is None else every,
        )
        check_every(schedule.every)
        async with self._calling("change the schedule", agent_id):
            session = await self._client.sessions.set_labels(
                agent_id, schedule_labels(schedule)
            )
        return _agent_info(session)

    async def delete(self, agent_id: str) -> None:
        """Delete an agent and its chat for good."""
        await self._owned(agent_id)
        async with self._calling("delete the agent", agent_id):
            await self._client.sessions.delete(agent_id)

    async def messages(self, agent_id: str) -> list[ChatMessage]:
        """Return the chat history, oldest first."""
        session = await self._owned(agent_id, items=True)
        return items_to_messages(session.items)

    async def send(self, agent_id: str, text: str) -> str:
        """Send a user message. Returns the new item id."""
        await self._owned(agent_id)
        event = {
            "type": "message",
            "data": {"role": "user", "content": [{"type": "input_text", "text": text}]},
        }
        async with self._calling("send the message", agent_id):
            result = await self._client.sessions.post_event(agent_id, event)
        return str(result.get("item_id", ""))

    async def interrupt(self, agent_id: str) -> None:
        """Stop the turn that is going on, if there is one."""
        await self._owned(agent_id)
        async with self._calling("stop the agent", agent_id):
            await self._client.sessions.interrupt(agent_id)

    async def events(self, agent_id: str) -> AsyncIterator[ChatEvent]:
        """Follow an agent live. It does not replay old events.

        Call :meth:`get` first to check that the agent exists. If Omnigent
        stops answering, this raises an :class:`AgentError`.
        """
        async with self._calling("follow the agent", agent_id):
            async for event in self._client.sessions.stream(agent_id):
                chat_event = stream_event_to_chat_event(event)
                if chat_event is not None:
                    yield chat_event
