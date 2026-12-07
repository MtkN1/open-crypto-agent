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
    SessionConfigOptionSelect,
    SessionConfigSelectOption,
    SessionSystemPromptCapabilities,
    SetSessionConfigOptionResponse,
    TextContentBlock,
    ToolCallUpdate,
)


class EchoAgent:
    def __init__(self) -> None:
        self.model = "small"
        self.system_prompt = ""
        self.mcp_url = ""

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
            self.mcp_url = mcp_servers[0].url
        if system_prompt:
            self.system_prompt = system_prompt.content[0].text
        return NewSessionResponse(session_id="s1", config_options=self.config_options())

    def config_options(self) -> list[Any]:
        choices = [SessionConfigSelectOption(value=v, name=v.title()) for v in ("small", "big")]
        model = SessionConfigOptionSelect(
            id="model", name="Model", category="model", current_value=self.model, options=choices
        )
        return [model]

    async def set_config_option(
        self, config_id: str, session_id: str, value: Any, **kwargs: Any
    ) -> SetSessionConfigOptionResponse:
        self.model = value
        return SetSessionConfigOptionResponse(config_options=self.config_options())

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
            reply = self.mcp_url
        elif text == "model":
            reply = self.model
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
