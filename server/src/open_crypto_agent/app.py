"""The FastAPI app."""

import os
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from ag_ui.core import RunAgentInput  # noqa: TC002 - FastAPI reads it at runtime.
from ag_ui.encoder import EventEncoder
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse
from omnigent_client import OmnigentClient

from open_crypto_agent.agui import ChatAgent, run_events
from open_crypto_agent.omnigent_agent import OmnigentChatAgent

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator

DEFAULT_OMNIGENT_URL = "http://127.0.0.1:6767"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Connect to Omnigent, unless a test already set an agent."""
    if getattr(app.state, "agent", None) is not None:
        yield
        return
    url = os.environ.get("OCA_OMNIGENT_URL", DEFAULT_OMNIGENT_URL)
    agent_name = os.environ["OCA_AGENT"]
    async with OmnigentClient(base_url=url) as client:
        app.state.agent = OmnigentChatAgent(client, agent_name)
        yield


app = FastAPI(title="Open Crypto Agent", lifespan=lifespan)


@app.post("/agent")
async def run_agent(run_input: RunAgentInput, request: Request) -> StreamingResponse:
    """Run the agent and stream AG-UI events as server-sent events."""
    agent: ChatAgent = request.app.state.agent
    encoder = EventEncoder(accept=request.headers.get("accept", ""))

    async def body() -> AsyncIterator[str]:
        async for event in run_events(run_input, agent):
            yield encoder.encode(event)

    return StreamingResponse(body(), media_type=encoder.get_content_type())
