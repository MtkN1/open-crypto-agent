"""The FastAPI app."""

import json
import os
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse
from omnigent_client import OmnigentClient
from pydantic import BaseModel, Field

from open_crypto_agent.main_chat import (
    ChatEvent,
    ChatMessage,
    MainChat,
    MessageDone,
    StatusChanged,
    TextDelta,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator

DEFAULT_OMNIGENT_URL = "http://127.0.0.1:6767"
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_AGENT_DIR = REPO_ROOT / "agents" / "main"


class Chat(Protocol):
    """What the routes need from the main chat."""

    async def messages(self) -> list[ChatMessage]: ...
    async def send(self, text: str) -> str: ...
    def events(self) -> AsyncIterator[ChatEvent]: ...


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Set up the main agent and its session, unless a test set a chat."""
    if getattr(app.state, "chat", None) is not None:
        yield
        return
    url = os.environ.get("OCA_OMNIGENT_URL", DEFAULT_OMNIGENT_URL)
    agent_dir = Path(os.environ.get("OCA_MAIN_AGENT_DIR", str(DEFAULT_AGENT_DIR)))
    workspace = os.environ.get("OCA_WORKSPACE", str(REPO_ROOT))
    async with OmnigentClient(base_url=url) as client:
        chat = MainChat(client, base_url=url, agent_dir=agent_dir, workspace=workspace)
        await chat.ensure()
        app.state.chat = chat
        yield


app = FastAPI(title="Open Crypto Agent", lifespan=lifespan)


class MessageOut(BaseModel):
    id: str
    role: str
    text: str
    created_at: int | None = None


class SendIn(BaseModel):
    text: str = Field(min_length=1)


class SendOut(BaseModel):
    id: str


def _chat(request: Request) -> Chat:
    return request.app.state.chat


@app.get("/api/main/messages")
async def list_messages(request: Request) -> list[MessageOut]:
    """Return the main chat history, oldest first."""
    return [MessageOut(**asdict(m)) for m in await _chat(request).messages()]


@app.post("/api/main/messages", status_code=202)
async def send_message(body: SendIn, request: Request) -> SendOut:
    """Send a message to the main agent. The answer comes on the stream."""
    return SendOut(id=await _chat(request).send(body.text))


def _sse(event: ChatEvent) -> str:
    match event:
        case TextDelta():
            name, data = "text_delta", {"delta": event.delta}
        case MessageDone():
            name, data = "message", asdict(event.message)
        case StatusChanged():
            name, data = "status", {"status": event.status, "error": event.error}
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.get("/api/main/stream")
async def stream(request: Request) -> StreamingResponse:
    """Stream live chat events as server-sent events.

    Events: ``text_delta`` (a piece of the answer), ``message`` (a saved
    message), and ``status`` (the session status).
    """
    chat = _chat(request)

    async def body() -> AsyncIterator[str]:
        async for event in chat.events():
            yield _sse(event)

    return StreamingResponse(body(), media_type="text/event-stream")
