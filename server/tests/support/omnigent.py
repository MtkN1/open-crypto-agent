"""An Omnigent server in memory, for tests.

:class:`OmnigentEmulator` answers the HTTP routes the app calls, the way a
real Omnigent 0.24.0 server does. The shapes come from a real server
(checked on 2026-12-10, without a host): ids, ``version: 1`` when the same
bundle is installed again, the labels Omnigent adds to a new session, label
merges, the ``"default"`` value that clears a field, the ``user_authored``
flag on a sent message, and the ``runner_failed_to_start`` error and the
``failed`` status when no runner can start. ``test_omnigent_contract.py``
runs the same tests on this emulator and on a real server, so the two stay
the same.

A real server needs a host for model options, harness status, and answers.
Those shapes were copied from a real host before.

Tests tell the emulator what happens next: :meth:`reply` makes an agent
answer, :meth:`fail_runner` makes its runner fail, :meth:`set_host_online`,
:meth:`go_down`, and :meth:`fail_next` make Omnigent fail.

One difference: a real server sends only the events that happen while a
stream is open. The emulator keeps the events until a stream reads them,
so a test can make an agent answer first and read the stream after. A
stream ends after a ``session.status`` of ``idle`` or ``failed``, or when
nothing happens for :attr:`stream_timeout` seconds.
"""

import asyncio
import hashlib
import io
import itertools
import json
import tarfile
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs

import httpx
import httpx2
from omnigent.spec import parse
from omnigent_client import OmnigentClient
from open_crypto_agent.agents import Agents, Transports

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

HOST_ID = "h1"
RUNNER_FAILED = (
    "The runner for this session is not available — it may have failed to "
    "start. See the host logs."
)
OMNIGENT_LABELS = {"omnigent.client_surface": "cli", "omnigent.ui": "terminal"}
"""Labels a real server adds to each new session."""

MODEL_OPTIONS = {
    "claude-native": [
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
    ],
}
"""``model-options`` rows of a host, by harness. Other harnesses answer 404."""


def read_bundle(bundle: bytes) -> dict[str, str]:
    """Return the files in an agent bundle, by name."""
    with tarfile.open(fileobj=io.BytesIO(bundle), mode="r:gz") as tar:
        files = {}
        for member in tar.getmembers():
            extracted = tar.extractfile(member)
            assert extracted is not None
            files[member.name] = extracted.read().decode()
        return files


def _bundle_from(body: bytes) -> bytes:
    """Return the one file in a multipart body."""
    start = body.index(b"\r\n\r\n") + 4
    end = body.rindex(b"\r\n--")
    return body[start:end]


def _error(status: int, code: str, message: str) -> tuple[int, Any]:
    return status, {"error": {"code": code, "message": message}}


def _not_found() -> tuple[int, Any]:
    return _error(404, "not_found", "Not found.")


@dataclass
class _Session:
    row: dict[str, Any]
    has_runner: bool
    items: list[dict[str, Any]] = field(default_factory=list)
    pending: list[dict[str, Any]] = field(default_factory=list)


class OmnigentEmulator:
    """An Omnigent server in memory. See the module docstring."""

    def __init__(self) -> None:
        self.host_online = True
        self.builtin_harnesses = ["claude-native", "claude-sdk", "codex-native"]
        self.readiness: dict[str, object] = {
            "claude-native": True,
            "claude-sdk": "needs-auth",
        }
        """``configured_harnesses`` of the host: ``True`` or a status word."""
        self.stream_timeout = 5.0
        self.installed: list[dict[str, str]] = []
        """The files of each bundle installed, in order."""
        self.created: list[dict[str, Any]] = []
        self.patched: list[tuple[str, dict[str, Any]]] = []
        self.posted: list[tuple[str, dict[str, Any]]] = []
        self.deleted: list[str] = []
        self.calls: list[tuple[str, str]] = []
        """Each request as ``(method, path)``."""
        self._agents: dict[str, dict[str, Any]] = {}
        self._sessions: dict[str, _Session] = {}
        self._clock = itertools.count(1_796_000_000)
        self._down = False
        self._fail_next: int | None = None
        self._fail_method: tuple[str, str, int] | None = None

    # -- What tests set up and check --------------------------------------

    def transports(self) -> Transports:
        """Return transports that send all of the app's Omnigent requests here."""
        return Transports(
            client=self.client_transport(), direct=self.direct_transport()
        )

    def client_transport(self) -> httpx.MockTransport:
        """Return a transport for ``OmnigentClient`` that sends requests here."""
        return httpx.MockTransport(self._handle)

    def direct_transport(self) -> httpx2.MockTransport:
        """Return a transport for the app's own Omnigent calls."""
        return httpx2.MockTransport(self._handle2)

    def set_host_online(self, online: bool) -> None:  # noqa: FBT001
        self.host_online = online

    def go_down(self) -> None:
        """Refuse every connection, like a server that is not running."""
        self._down = True

    def come_back(self) -> None:
        self._down = False

    def fail_next(self, status: int = 500) -> None:
        """Answer the next request with ``status``."""
        self._fail_next = status

    def fail_next_on(self, method: str, path_end: str = "", status: int = 500) -> None:
        """Answer the next ``method`` request to a path ending in ``path_end``."""
        self._fail_method = (method, path_end, status)

    def add_session(
        self,
        labels: dict[str, str],
        *,
        title: str | None = None,
        harness: str = "claude-native",
        archived: bool = False,
        has_runner: bool = True,
    ) -> str:
        """Add a session as if someone created it before. Return its id."""
        session = self._new_session(
            {"agent_id": "ag_old", "title": title, "labels": labels},
            harness=harness,
            has_runner=has_runner,
        )
        session.row["archived"] = archived
        return session.row["id"]

    def session(self, session_id: str) -> dict[str, Any]:
        """Return the row of a session."""
        return self._sessions[session_id].row

    def items(self, session_id: str) -> list[dict[str, Any]]:
        return self._sessions[session_id].items

    def sent_texts(self, session_id: str) -> list[str]:
        """Return the text of each message sent to a session."""
        return [
            part["text"]
            for sid, event in self.posted
            if sid == session_id and event.get("type") == "message"
            for part in event["data"]["content"]
        ]

    def reply(
        self,
        session_id: str,
        text: str,
        *,
        reasoning: str | None = None,
        tool: tuple[str, str, str] | None = None,
    ) -> None:
        """Make the agent answer ``text``, the way a real harness does.

        ``reasoning`` comes first, then ``tool`` as ``(name, arguments,
        output)``, then the answer in two pieces, the usage, and ``idle``.
        """
        session = self._sessions[session_id]
        if reasoning:
            self._emit(session, "response.reasoning_text.delta", delta=reasoning)
            content = [{"type": "reasoning_text", "text": reasoning}]
            self._add_item(session, "reasoning", {"content": content})
        if tool:
            name, arguments, output = tool
            call_id = f"toolu_{uuid.uuid4().hex[:8]}"
            call = {"name": name, "arguments": arguments, "call_id": call_id}
            self._add_item(session, "function_call", call)
            result = {"call_id": call_id, "output": output}
            self._add_item(session, "function_call_output", result)
        half = len(text) // 2
        for piece in (text[:half], text[half:]):
            if piece:
                self._emit(session, "response.output_text.delta", delta=piece)
        content = [{"type": "output_text", "text": text}]
        self._add_item(session, "message", {"role": "assistant", "content": content})
        session.row |= {
            "last_total_tokens": 1200,
            "context_window": 200_000,
            "total_cost_usd": 0.25,
        }
        self._emit(
            session,
            "session.usage",
            conversation_id=session_id,
            context_tokens=1200,
            context_window=200_000,
            total_cost_usd=0.25,
        )
        self._set_status(session, "idle")

    def fail_runner(self, session_id: str) -> None:
        """Fail the turn, like a real server whose runner cannot start."""
        session = self._sessions[session_id]
        error = {"code": "runner_failed_to_start", "message": RUNNER_FAILED}
        self._emit(session, "response.error", source="execution", error=error)
        self._add_item(session, "error", {"source": "execution", **error}, stream=False)
        session.row["labels"]["omnigent.latest_activity_error"] = RUNNER_FAILED
        self._set_status(session, "failed", error=error)

    # -- Sessions ---------------------------------------------------------

    def _new_session(
        self, body: dict[str, Any], *, harness: str | None, has_runner: bool
    ) -> _Session:
        now = next(self._clock)
        session_id = uuid.uuid4().hex
        row = {
            "id": session_id,
            "agent_id": body["agent_id"],
            "status": "idle",
            "created_at": now,
            "updated_at": now,
            "title": body.get("title"),
            "labels": {**body.get("labels", {}), **OMNIGENT_LABELS},
            "harness": harness,
            "host_id": body.get("host_id"),
            "reasoning_effort": body.get("reasoning_effort"),
            "model_override": None,
            "llm_model": None,
            "archived": False,
        }
        session = _Session(row=row, has_runner=has_runner)
        self._sessions[session_id] = session
        return session

    def _emit(self, session: _Session, kind: str, **fields: object) -> None:
        session.pending.append({"type": kind, **fields})

    def _add_item(
        self,
        session: _Session,
        kind: str,
        data: dict[str, Any],
        *,
        stream: bool = True,
    ) -> dict[str, Any]:
        item = {
            "id": uuid.uuid4().hex,
            "type": kind,
            "status": "completed",
            "created_at": next(self._clock),
            "data": data,
        }
        session.items.append(item)
        if stream:
            # Items on the live stream have their fields at the top level.
            live = {"id": item["id"], "type": kind, **data}
            self._emit(session, "response.output_item.done", item=live)
        return item

    def _set_status(
        self, session: _Session, status: str, error: dict[str, str] | None = None
    ) -> None:
        session.row["status"] = status
        self._emit(
            session,
            "session.status",
            conversation_id=session.row["id"],
            status=status,
            error=error,
        )

    def _list_sessions(self, query: dict[str, str]) -> tuple[int, Any]:
        rows = sorted(
            (s.row for s in self._sessions.values()),
            key=lambda r: r["created_at"],
            reverse=query.get("order", "desc") == "desc",
        )
        if query.get("include_archived") != "true":
            rows = [r for r in rows if not r["archived"]]
        if after := query.get("after"):
            ids = [r["id"] for r in rows]
            rows = rows[ids.index(after) + 1 :] if after in ids else []
        limit = int(query.get("limit", "20"))
        page = rows[:limit]
        return 200, {
            "object": "list",
            "data": [self._list_row(r) for r in page],
            "first_id": page[0]["id"] if page else None,
            "last_id": page[-1]["id"] if page else None,
            "has_more": len(rows) > limit,
        }

    @staticmethod
    def _list_row(row: dict[str, Any]) -> dict[str, Any]:
        # The list has no harness or model. Only one session has them.
        hidden = {"harness", "model_override", "llm_model"}
        return {k: v for k, v in row.items() if k not in hidden}

    def _create_session(self, body: dict[str, Any]) -> tuple[int, Any]:
        agent = next(
            (a for a in self._agents.values() if a["id"] == body.get("agent_id")),
            None,
        )
        if agent is None:
            return _not_found()
        host_id = body.get("host_id")
        if host_id is not None and (host_id != HOST_ID or not self.host_online):
            return _error(400, "invalid_input", f"host {host_id} is not online")
        self.created.append(body)
        session = self._new_session(
            body, harness=agent["harness"], has_runner=host_id is not None
        )
        return 200, session.row | {"items": []}

    def _session_route(  # noqa: PLR0911 - one branch per route.
        self, method: str, rest: list[str], query: dict[str, str], content: bytes
    ) -> tuple[int, Any]:
        session = self._sessions.get(rest[0])
        if session is None:
            return _not_found()
        session_id = rest[0]
        if rest[1:] == ["events"] and method == "POST":
            return self._post_event(session, json.loads(content))
        if rest[1:]:
            return _not_found()
        if method == "PATCH":
            return self._patch(session, json.loads(content))
        if method == "DELETE":
            self.deleted.append(session_id)
            del self._sessions[session_id]
            return 200, {"id": session_id, "deleted": True}
        if query.get("include_items") == "false":
            return 200, session.row
        return 200, session.row | {"items": session.items}

    def _patch(self, session: _Session, body: dict[str, Any]) -> tuple[int, Any]:
        self.patched.append((session.row["id"], body))
        changes = {k: v for k, v in body.items() if k != "silent"}
        if "labels" in changes:
            # Omnigent merges labels.
            changes["labels"] = session.row["labels"] | changes["labels"]
        # Omnigent clears a field when it gets "default".
        session.row |= {k: None if v == "default" else v for k, v in changes.items()}
        session.row["updated_at"] = next(self._clock)
        return 200, session.row

    def _post_event(self, session: _Session, event: dict[str, Any]) -> tuple[int, Any]:
        session_id = session.row["id"]
        self.posted.append((session_id, event))
        if event.get("type") == "interrupt":
            if session.row["status"] == "running":
                self._set_status(session, "idle")
            return 200, {"queued": True}
        data = {
            **event["data"],
            "model": None,
            "user_authored": True,
            "stream_message_id": None,
        }
        item = self._add_item(session, "message", data, stream=False)
        if session.has_runner and self.host_online:
            self._set_status(session, "running")
        else:
            self.fail_runner(session_id)
        return 200, {"queued": True, "item_id": item["id"]}

    async def _stream(self, session: _Session) -> AsyncIterator[bytes]:
        waited = 0.0
        while waited < self.stream_timeout:
            if not session.pending:
                # Poll, so a test in another thread or event loop can add
                # events.
                await asyncio.sleep(0.01)
                waited += 0.01
                continue
            waited = 0.0
            event = session.pending.pop(0)
            line = f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"
            yield line.encode()
            if event["type"] == "session.status" and event["status"] in {
                "idle",
                "failed",
            }:
                break
        yield b"event: done\ndata: [DONE]\n\n"

    # -- Agents, hosts, harnesses -----------------------------------------

    def _install(self, content: bytes) -> tuple[int, Any]:
        bundle = _bundle_from(content)
        name: str | None = None
        try:
            files = read_bundle(bundle)
            with tempfile.TemporaryDirectory() as folder:
                for name, text in files.items():
                    path = Path(folder) / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(text)
                spec = parse(Path(folder))
                name = spec.name
                if not name:
                    msg = "the agent has no name"
                    raise ValueError(msg)  # noqa: TRY301
        except Exception as error:  # noqa: BLE001 - Omnigent answers 400 to any bad bundle.
            return _error(400, "invalid_input", f"invalid agent bundle: {error}")
        self.installed.append(files)
        digest = hashlib.sha256(bundle).hexdigest()
        harness = spec.executor.config.get("harness") if spec.executor else None
        agent: dict[str, Any] = self._agents.get(name) or {
            "id": hashlib.sha256(name.encode()).hexdigest()[:32],
            "version": 1,
            "digest": digest,
        }
        if agent["digest"] != digest:
            agent = agent | {"version": agent["version"] + 1, "digest": digest}
        self._agents[name] = agent | {"name": name, "harness": harness}
        return 200, {
            "id": agent["id"],
            "object": "agent",
            "name": name,
            "version": agent["version"],
            "harness": harness,
            "builtin": False,
        }

    def _catalog(self) -> tuple[int, Any]:
        builtin = [
            {"id": f"builtin-{h}", "name": f"{h}-ui", "harness": h, "builtin": True}
            for h in self.builtin_harnesses
        ]
        mine = [
            {
                "id": a["id"],
                "name": a["name"],
                "harness": a["harness"],
                "builtin": False,
            }
            for a in self._agents.values()
        ]
        return 200, {"object": "list", "data": builtin + mine, "has_more": False}

    def _hosts(self) -> tuple[int, Any]:
        if not self.host_online:
            return 200, {"hosts": []}
        host = {
            "host_id": HOST_ID,
            "status": "online",
            "configured_harnesses": self.readiness,
        }
        return 200, {"hosts": [host]}

    def _model_options(self, host: str, harness: str) -> tuple[int, Any]:
        rows = MODEL_OPTIONS.get(harness)
        if rows is None or host != HOST_ID or not self.host_online:
            return _not_found()
        return 200, {"models": rows}

    # -- HTTP ------------------------------------------------------------

    def route(  # noqa: PLR0911 - one branch per route.
        self, method: str, path: str, query: dict[str, str], content: bytes
    ) -> tuple[int, Any]:
        """Answer one request with a status and a JSON body."""
        parts = path.strip("/").split("/")[1:]  # after v1
        match method, parts:
            case "GET", ["sessions"]:
                return self._list_sessions(query)
            case "POST", ["sessions"]:
                return self._create_session(json.loads(content))
            case _, ["sessions", *rest]:
                return self._session_route(method, rest, query, content)
            case "GET", ["agents"]:
                return self._catalog()
            case "POST", ["agents"]:
                return self._install(content)
            case "GET", ["harnesses"]:
                rows = [{"id": "claude-sdk", "label": "Claude SDK"}, {"id": "codex"}]
                return 200, {"data": rows, "setup_steps": {}}
            case "GET", ["hosts"]:
                return self._hosts()
            case "GET", ["hosts", host, "harnesses", harness, "model-options"]:
                return self._model_options(host, harness)
        return _not_found()

    def _answer(
        self, method: str, url: httpx.URL | httpx2.URL, content: bytes
    ) -> tuple[int, Any, AsyncIterator[bytes] | None]:
        self.calls.append((method, url.path))
        failure = {"error": {"code": "server_error", "message": "boom"}}
        if self._fail_next is not None:
            status, self._fail_next = self._fail_next, None
            return status, failure, None
        if (
            self._fail_method is not None
            and self._fail_method[0] == method
            and url.path.endswith(self._fail_method[1])
        ):
            status, self._fail_method = self._fail_method[2], None
            return status, failure, None
        query = {k: v[-1] for k, v in parse_qs(url.query.decode()).items()}
        parts = url.path.strip("/").split("/")
        if method == "GET" and parts[1:2] == ["sessions"] and parts[3:] == ["stream"]:
            session = self._sessions.get(parts[2])
            if session is None:
                return *_not_found(), None
            return 200, None, self._stream(session)
        return *self.route(method, url.path, query, content), None

    async def _handle(self, request: httpx.Request) -> httpx.Response:
        if self._down:
            msg = "All connection attempts failed"
            raise httpx.ConnectError(msg, request=request)
        status, body, stream = self._answer(
            request.method, request.url, await request.aread()
        )
        if stream is not None:
            headers = {"content-type": "text/event-stream"}
            return httpx.Response(status, headers=headers, content=stream)
        return httpx.Response(status, json=body)

    async def _handle2(self, request: httpx2.Request) -> httpx2.Response:
        if self._down:
            msg = "All connection attempts failed"
            raise httpx2.ConnectError(msg, request=request)
        status, body, _ = self._answer(
            request.method, request.url, await request.aread()
        )
        return httpx2.Response(status, json=body)


def wait_until(check: object, timeout: float = 5.0) -> None:
    """Wait until ``check()`` is true, for things that happen in the background."""
    assert callable(check)
    end = time.monotonic() + timeout
    while not check():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


BASE_URL = "http://omnigent.test"


def connect(
    emulator: OmnigentEmulator,
    agents_dir: Path,
    *,
    mcp_url: str | None = None,
    workspace: str = "/w",
) -> tuple[Agents, OmnigentClient]:
    """Return the app's ``Agents`` on ``emulator``, and its client.

    Use the client as an async context manager, and close the agents after.
    """
    client = OmnigentClient(base_url=BASE_URL, transport=emulator.client_transport())
    agents = Agents(
        client,
        base_url=BASE_URL,
        agents_dir=agents_dir,
        workspace=workspace,
        mcp_url=mcp_url,
        transport=emulator.direct_transport(),
    )
    return agents, client


def sse_events(text: str) -> list[tuple[str, Any]]:
    """Return the events of a server-sent event stream, without comments."""
    events = []
    for block in text.split("\n\n"):
        lines = [line for line in block.splitlines() if not line.startswith(":")]
        if not lines:
            continue
        name = lines[0].removeprefix("event: ")
        data = json.loads(lines[1].removeprefix("data: "))
        events.append((name, data))
    return events


class Clock:
    """A clock that tests move by hand."""

    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now

    def minutes(self, count: float) -> None:
        self.now += count * 60
