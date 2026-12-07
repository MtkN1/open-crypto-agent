"""Start an ACP agent as a child process and talk to it as the coordinator."""

import asyncio
import os
import sys
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from importlib.metadata import version
from importlib.resources import files
from pathlib import Path
from typing import Any, cast

from acp import PROTOCOL_VERSION, Client, RequestPermissionResponse, spawn_agent_process
from acp.client.connection import ClientSideConnection
from acp.schema import (
    AgentMessageChunk,
    AgentThoughtChunk,
    AllowedOutcome,
    ClientCapabilities,
    DeniedOutcome,
    EnvVariable,
    Implementation,
    McpServerStdio,
    PermissionOption,
    SystemPrompt,
    TextContentBlock,
    ToolCallProgress,
    ToolCallStart,
    ToolCallUpdate,
)

type Event = dict[str, Any]

ROLE = files("oca_server").joinpath("coordinator.md").read_text()

# Messages from the agent can be large, so we allow up to 50 MB per line.
STDIO_LIMIT = 50 * 1024 * 1024


class Coordinator:
    """Runs one ACP agent with one session, and sends its events to listeners.

    Open Crypto Agent is the ACP client here. The agent can be any ACP agent,
    for example Claude Agent or Codex.
    """

    def __init__(self, command: list[str], cwd: Path) -> None:
        self.command = command
        self.cwd = cwd.resolve()
        self.agent_name = ""
        self._conn: ClientSideConnection | None = None
        self._session_id = ""
        self._role_in_first_prompt = False
        self._listeners: set[asyncio.Queue[Event]] = set()
        # All events so far. A new listener gets them first, so a reloaded page shows the chat.
        self._history: list[Event] = []
        self._permissions: dict[str, asyncio.Future[str | None]] = {}
        self._turn = asyncio.Lock()
        self._tasks: set[asyncio.Task[None]] = set()

    @asynccontextmanager
    async def run(self) -> AsyncGenerator[None]:
        """Start the agent and open a session. Stop the agent at the end."""
        async with spawn_agent_process(
            # We only answer the ACP client methods that we need.
            cast(Client, self),
            *self.command,
            # Give the agent the full environment so it can find its login and API keys.
            env=dict(os.environ),
            cwd=self.cwd,
            # Show the agent's logs in our console.
            transport_kwargs={"stderr": None, "limit": STDIO_LIMIT},
            # Claude Agent sends "auth/status_update", which is still unstable in ACP.
            use_unstable_protocol=True,
        ) as (conn, _process):
            self._conn = conn
            init = await conn.initialize(
                protocol_version=PROTOCOL_VERSION,
                client_capabilities=ClientCapabilities(),
                client_info=Implementation(name="open-crypto-agent", version=version("oca-server")),
            )
            if init.agent_info:
                self.agent_name = init.agent_info.title or init.agent_info.name
            agent_caps = init.agent_capabilities
            session_caps = agent_caps.session_capabilities if agent_caps else None
            can_take_role = bool(session_caps and session_caps.system_prompt is not None)
            session = await conn.new_session(
                cwd=str(self.cwd),
                mcp_servers=[
                    McpServerStdio(
                        name="open-crypto-agent",
                        command=sys.executable,
                        args=["-m", "oca_mcp"],
                        env=[EnvVariable(name="OCA_WORKSPACE", value=str(self.cwd))],
                    )
                ],
                system_prompt=(
                    SystemPrompt(mode="append", content=[TextContentBlock(text=ROLE)])
                    if can_take_role
                    else None
                ),
            )
            self._session_id = session.session_id
            # If the agent cannot take a system prompt, we send the role with the first message.
            self._role_in_first_prompt = not can_take_role
            try:
                yield
            finally:
                for task in self._tasks:
                    task.cancel()
                self._conn = None

    # Listeners

    def subscribe(self) -> asyncio.Queue[Event]:
        queue: asyncio.Queue[Event] = asyncio.Queue()
        for event in self._history:
            queue.put_nowait(event)
        self._listeners.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[Event]) -> None:
        self._listeners.discard(queue)

    def _send(self, event: Event) -> None:
        self._history.append(event)
        for queue in self._listeners:
            queue.put_nowait(event)

    # Actions from the user

    def start_prompt(self, text: str) -> None:
        """Send a message to the agent. The answer comes as events."""
        task = asyncio.create_task(self._prompt(text))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _prompt(self, text: str) -> None:
        if self._conn is None:
            self._send({"type": "error", "message": "The agent is not running."})
            return
        if self._turn.locked():
            self._send({"type": "error", "message": "The agent is still working. Please wait."})
            return
        async with self._turn:
            self._send({"type": "user", "text": text})
            blocks: list[Any] = [TextContentBlock(text=text)]
            if self._role_in_first_prompt:
                blocks.insert(0, TextContentBlock(text=ROLE))
                self._role_in_first_prompt = False
            try:
                result = await self._conn.prompt(session_id=self._session_id, prompt=blocks)
            except Exception as error:
                self._send({"type": "error", "message": str(error)})
                self._send({"type": "done", "stopReason": "error"})
                return
            self._send({"type": "done", "stopReason": result.stop_reason})

    def answer_permission(self, request_id: str, option_id: str | None) -> None:
        """Answer a permission request. None means the request is cancelled."""
        future = self._permissions.pop(request_id, None)
        if future and not future.done():
            future.set_result(option_id)
            self._send({"type": "permission_closed", "id": request_id, "optionId": option_id})

    async def cancel(self) -> None:
        """Stop the current turn."""
        for request_id in list(self._permissions):
            self.answer_permission(request_id, None)
        if self._conn is not None:
            await self._conn.cancel(session_id=self._session_id)

    # ACP client methods that the agent calls

    async def session_update(self, session_id: str, update: Any, **kwargs: Any) -> None:
        match update:
            case AgentMessageChunk(content=TextContentBlock(text=text)):
                self._send({"type": "text", "text": text})
            case AgentThoughtChunk(content=TextContentBlock(text=text)):
                self._send({"type": "thought", "text": text})
            case ToolCallStart() | ToolCallProgress():
                self._send(
                    {
                        "type": "tool",
                        "id": update.tool_call_id,
                        "title": update.title,
                        "status": update.status,
                    }
                )
            case _:
                pass

    async def auth_status_update(self, state: str, **kwargs: Any) -> None:
        self._send({"type": "auth", "state": state})

    async def request_permission(
        self,
        session_id: str,
        tool_call: ToolCallUpdate,
        options: list[PermissionOption],
        **kwargs: Any,
    ) -> RequestPermissionResponse:
        if not self._listeners:
            # Nobody can answer, so we say no.
            return RequestPermissionResponse(outcome=DeniedOutcome())
        request_id = uuid.uuid4().hex
        future: asyncio.Future[str | None] = asyncio.get_running_loop().create_future()
        self._permissions[request_id] = future
        self._send(
            {
                "type": "permission",
                "id": request_id,
                "title": tool_call.title or "The agent asks for permission.",
                "options": [
                    {"id": option.option_id, "name": option.name, "kind": option.kind}
                    for option in options
                ],
            }
        )
        option_id = await future
        if option_id is None:
            return RequestPermissionResponse(outcome=DeniedOutcome())
        return RequestPermissionResponse(outcome=AllowedOutcome(option_id=option_id))
