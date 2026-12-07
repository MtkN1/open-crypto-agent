"""A small ACP agent for tests. It sends back what it gets."""

import asyncio
from typing import Any, cast

from acp import PROTOCOL_VERSION, Agent, run_agent
from acp.schema import (
    AgentCapabilities,
    AgentMessageChunk,
    Implementation,
    InitializeResponse,
    NewSessionResponse,
    PermissionOption,
    PromptResponse,
    SessionCapabilities,
    SessionSystemPromptCapabilities,
    TextContentBlock,
    ToolCallUpdate,
)


class EchoAgent:
    def __init__(self) -> None:
        self.system_prompt = ""
        self.mcp_env = ""

    def on_connect(self, conn: Any) -> None:
        self.conn = conn

    async def initialize(self, protocol_version: int, **kwargs: Any) -> InitializeResponse:
        return InitializeResponse(
            protocol_version=PROTOCOL_VERSION,
            agent_info=Implementation(name="echo", title="Echo", version="0"),
            agent_capabilities=AgentCapabilities(
                session_capabilities=SessionCapabilities(
                    system_prompt=SessionSystemPromptCapabilities()
                )
            ),
        )

    async def new_session(
        self, cwd: str, mcp_servers: Any = None, system_prompt: Any = None, **kwargs: Any
    ):
        if mcp_servers:
            self.mcp_env = " ".join(f"{e.name}={e.value}" for e in mcp_servers[0].env)
        if system_prompt:
            self.system_prompt = system_prompt.content[0].text
        return NewSessionResponse(session_id="s1")

    async def prompt(self, session_id: str, prompt: list[Any], **kwargs: Any) -> PromptResponse:
        text = " ".join(block.text for block in prompt)
        if text == "ask":
            response = await self.conn.request_permission(
                session_id=session_id,
                tool_call=ToolCallUpdate(tool_call_id="t1", title="Run a command"),
                options=[
                    PermissionOption(option_id="yes", name="Allow", kind="allow_once"),
                    PermissionOption(option_id="no", name="Reject", kind="reject_once"),
                ],
            )
            outcome = response.outcome
            reply = f"you chose {getattr(outcome, 'option_id', outcome.outcome)}"
        elif text == "auth":
            await self.conn.auth_status_update(state="unauthenticated")
            reply = "sent"
        elif text == "mcp":
            reply = self.mcp_env
        elif text == "role":
            reply = self.system_prompt
        else:
            reply = f"echo: {text}"
        await self.conn.session_update(
            session_id=session_id,
            update=AgentMessageChunk(content=TextContentBlock(text=reply)),
        )
        return PromptResponse(stop_reason="end_turn")


if __name__ == "__main__":
    asyncio.run(run_agent(cast(Agent, EchoAgent()), use_unstable_protocol=True))
