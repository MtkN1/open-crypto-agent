"""One ACP agent that runs as a child process, with one session."""

import os
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from importlib.metadata import version
from pathlib import Path
from typing import Any, cast

from acp import PROTOCOL_VERSION, Client, RequestPermissionResponse, spawn_agent_process
from acp.client.connection import ClientSideConnection
from acp.schema import (
    AgentMessageChunk,
    AgentThoughtChunk,
    AllowedOutcome,
    ClientCapabilities,
    ConfigOptionUpdate,
    DeniedOutcome,
    HttpMcpServer,
    Implementation,
    PermissionOption,
    SystemPrompt,
    TextContentBlock,
    ToolCallProgress,
    ToolCallStart,
    ToolCallUpdate,
)

type Event = dict[str, Any]
# Show a permission request to a person and wait. The answer is an option id, or None.
type AskPermission = Callable[[str, list[PermissionOption]], Awaitable[str | None]]

# ACP agents that we know, by the name used in --agent and in agent files.
RUNTIMES = {
    "claude": ["npx", "-y", "@agentclientprotocol/claude-agent-acp"],
    "codex": ["npx", "-y", "@agentclientprotocol/codex-acp"],
}

# Messages from the agent can be large, so we allow up to 50 MB per line.
STDIO_LIMIT = 50 * 1024 * 1024


class AcpAgent:
    """Open Crypto Agent is the ACP client here. The agent can be any ACP agent,
    for example Claude Agent or Codex.
    """

    def __init__(
        self,
        command: list[str],
        cwd: Path,
        role: str,
        mcp_servers: list[HttpMcpServer],
        on_event: Callable[[Event], None],
        ask_permission: AskPermission,
    ) -> None:
        self.command = command
        self.cwd = cwd
        self.role = role
        self.mcp_servers = mcp_servers
        self.on_event = on_event
        self.ask_permission = ask_permission
        self.name = ""
        self._conn: ClientSideConnection | None = None
        self._session_id = ""
        self._role_in_first_prompt = False
        # The session's settings, like the model. See _send_config().
        self.config_options: list[Event] = []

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
            init = await conn.initialize(
                protocol_version=PROTOCOL_VERSION,
                client_capabilities=ClientCapabilities(),
                client_info=Implementation(name="open-crypto-agent", version=version("oca-server")),
            )
            if init.agent_info:
                self.name = init.agent_info.title or init.agent_info.name
            agent_caps = init.agent_capabilities
            session_caps = agent_caps.session_capabilities if agent_caps else None
            can_take_role = bool(session_caps and session_caps.system_prompt is not None)
            session = await conn.new_session(
                cwd=str(self.cwd),
                mcp_servers=list(self.mcp_servers),
                system_prompt=(
                    SystemPrompt(mode="append", content=[TextContentBlock(text=self.role)])
                    if can_take_role
                    else None
                ),
            )
            self._session_id = session.session_id
            self._set_config_options(session.config_options)
            # If the agent cannot take a system prompt, we send the role with the first message.
            self._role_in_first_prompt = not can_take_role
            self._conn = conn
            try:
                yield
            finally:
                self._conn = None

    async def prompt(self, text: str) -> str:
        """Send a message and wait until the agent ends its turn. Return the stop reason."""
        if self._conn is None:
            raise RuntimeError("The agent is not running.")
        blocks: list[Any] = [TextContentBlock(text=text)]
        if self._role_in_first_prompt:
            blocks.insert(0, TextContentBlock(text=self.role))
            self._role_in_first_prompt = False
        result = await self._conn.prompt(session_id=self._session_id, prompt=blocks)
        return result.stop_reason

    async def set_config(self, config_id: str, value: str | bool) -> None:
        """Change a setting of the session, for example the model."""
        if self._conn is None:
            raise RuntimeError("The agent is not running.")
        response = await self._conn.set_config_option(
            config_id=config_id, session_id=self._session_id, value=value
        )
        self._set_config_options(response.config_options)

    async def set_model(self, model: str) -> None:
        """Choose the model by its value or its name. Raise ValueError if there is no such model."""
        option = next((o for o in self.config_options if o["category"] == "model"), None)
        if option is None:
            raise ValueError("This agent cannot choose a model.")
        for choice in option["options"]:
            if model in (choice["value"], choice["name"]):
                await self.set_config(option["id"], choice["value"])
                return
        known = ", ".join(choice["value"] for choice in option["options"])
        raise ValueError(f'There is no model "{model}". Use one of: {known}.')

    def _set_config_options(self, options: Any) -> None:
        self.config_options = [_config_option(option) for option in options or []]
        self.on_event({"type": "config", "options": self.config_options})

    async def cancel(self) -> None:
        if self._conn is not None:
            await self._conn.cancel(session_id=self._session_id)

    # ACP client methods that the agent calls

    async def session_update(self, session_id: str, update: Any, **kwargs: Any) -> None:
        match update:
            case AgentMessageChunk(content=TextContentBlock(text=text)):
                self.on_event({"type": "text", "text": text})
            case AgentThoughtChunk(content=TextContentBlock(text=text)):
                self.on_event({"type": "thought", "text": text})
            case ToolCallStart() | ToolCallProgress():
                self.on_event(
                    {
                        "type": "tool",
                        "id": update.tool_call_id,
                        "title": update.title,
                        "status": update.status,
                    }
                )
            case ConfigOptionUpdate(config_options=options):
                self._set_config_options(options)
            case _:
                pass

    async def auth_status_update(self, state: str, **kwargs: Any) -> None:
        self.on_event({"type": "auth", "state": state})

    async def request_permission(
        self,
        session_id: str,
        tool_call: ToolCallUpdate,
        options: list[PermissionOption],
        **kwargs: Any,
    ) -> RequestPermissionResponse:
        title = tool_call.title or "The agent asks for permission."
        option_id = await self.ask_permission(title, options)
        if option_id is None:
            return RequestPermissionResponse(outcome=DeniedOutcome())
        return RequestPermissionResponse(outcome=AllowedOutcome(option_id=option_id))


def _config_option(option: Any) -> Event:
    """Make a setting simple for the web page. Groups of choices become one list."""
    option = getattr(option, "root", option)
    choices = []
    for item in getattr(option, "options", None) or []:
        for choice in getattr(item, "options", None) or [item]:
            choices.append({"value": choice.value, "name": choice.name})
    return {
        "id": option.id,
        "name": option.name,
        "category": option.category,
        "type": option.type,
        "value": option.current_value,
        "options": choices,
    }
