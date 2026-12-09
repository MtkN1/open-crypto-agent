"""The FastAPI app."""

import json
import os
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from omnigent_client import OmnigentClient
from pydantic import BaseModel, Field

from open_crypto_agent.coordinator import (
    ChatEvent,
    ChatMessage,
    Coordinator,
    CoordinatorError,
    CoordinatorExistsError,
    CoordinatorInfo,
    Harness,
    KeepAlive,
    MessageDone,
    Model,
    NoCoordinatorError,
    StatusChanged,
    TextDelta,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator

DEFAULT_OMNIGENT_URL = "http://127.0.0.1:6767"
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_AGENT_DIR = REPO_ROOT / "agents" / "coordinator"


class CoordinatorService(Protocol):
    """What the routes need from the coordinator."""

    async def harnesses(self) -> list[Harness]: ...
    async def models(self, harness: str) -> list[Model]: ...
    async def info(self) -> CoordinatorInfo | None: ...
    async def create(self, harness: str, model: str | None) -> CoordinatorInfo: ...
    async def set_model(self, model: str | None) -> CoordinatorInfo: ...
    async def messages(self) -> list[ChatMessage]: ...
    async def send(self, text: str) -> str: ...
    def events(self) -> AsyncIterator[ChatEvent]: ...


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Connect to Omnigent, unless a test already set a coordinator."""
    if getattr(app.state, "coordinator", None) is not None:
        yield
        return
    url = os.environ.get("OCA_OMNIGENT_URL", DEFAULT_OMNIGENT_URL)
    agent_dir = Path(
        os.environ.get("OCA_COORDINATOR_AGENT_DIR", str(DEFAULT_AGENT_DIR))
    )
    workspace = os.environ.get("OCA_WORKSPACE", str(REPO_ROOT))
    async with OmnigentClient(base_url=url) as client:
        coordinator = Coordinator(
            client, base_url=url, agent_dir=agent_dir, workspace=workspace
        )
        app.state.coordinator = coordinator
        try:
            yield
        finally:
            await coordinator.aclose()


app = FastAPI(title="Open Crypto Agent", lifespan=lifespan)


@app.exception_handler(CoordinatorError)
async def coordinator_error(_request: Request, error: CoordinatorError) -> JSONResponse:
    """Turn coordinator errors into HTTP errors with a readable message."""
    if isinstance(error, NoCoordinatorError):
        status = 404
    elif isinstance(error, CoordinatorExistsError):
        status = 409
    else:
        status = 400
    return JSONResponse(status_code=status, content={"detail": str(error)})


class HarnessOut(BaseModel):
    id: str
    status: str
    label: str | None = None


class ModelOut(BaseModel):
    id: str
    name: str
    default: bool


class CoordinatorOut(BaseModel):
    session_id: str
    harness: str | None
    model: str | None
    status: str


class CreateIn(BaseModel):
    harness: str = Field(min_length=1)
    model: str | None = None


class UpdateIn(BaseModel):
    model: str | None


class MessageOut(BaseModel):
    id: str
    role: str
    text: str
    created_at: int | None = None


class SendIn(BaseModel):
    text: str = Field(min_length=1)


class SendOut(BaseModel):
    id: str


def _service(request: Request) -> CoordinatorService:
    return request.app.state.coordinator


@app.get("/api/harnesses")
async def list_harnesses(request: Request) -> list[HarnessOut]:
    """List the harnesses you can create the coordinator with."""
    return [HarnessOut(**asdict(h)) for h in await _service(request).harnesses()]


@app.get("/api/harnesses/{harness}/models")
async def list_models(harness: str, request: Request) -> list[ModelOut]:
    """List the models for a harness. Empty if the harness cannot list them."""
    return [ModelOut(**asdict(m)) for m in await _service(request).models(harness)]


@app.get("/api/coordinator")
async def get_coordinator(request: Request) -> CoordinatorOut:
    """Return the coordinator. 404 means it does not exist yet."""
    info = await _service(request).info()
    if info is None:
        raise NoCoordinatorError
    return CoordinatorOut(**asdict(info))


@app.post("/api/coordinator", status_code=201)
async def create_coordinator(body: CreateIn, request: Request) -> CoordinatorOut:
    """Create the coordinator with a harness and, if given, a model."""
    info = await _service(request).create(body.harness, body.model)
    return CoordinatorOut(**asdict(info))


@app.patch("/api/coordinator")
async def update_coordinator(body: UpdateIn, request: Request) -> CoordinatorOut:
    """Change the model. ``null`` goes back to the harness default."""
    return CoordinatorOut(**asdict(await _service(request).set_model(body.model)))


@app.get("/api/coordinator/messages")
async def list_messages(request: Request) -> list[MessageOut]:
    """Return the chat history, oldest first."""
    return [MessageOut(**asdict(m)) for m in await _service(request).messages()]


@app.post("/api/coordinator/messages", status_code=202)
async def send_message(body: SendIn, request: Request) -> SendOut:
    """Send a message to the coordinator. The answer comes on the stream."""
    return SendOut(id=await _service(request).send(body.text))


def _sse(event: ChatEvent) -> str:
    match event:
        case KeepAlive():
            # An SSE comment. Clients ignore it, but it keeps proxies from
            # closing an idle stream.
            return ": keepalive\n\n"
        case TextDelta():
            name, data = "text_delta", {"delta": event.delta}
        case MessageDone():
            name, data = "message", asdict(event.message)
        case StatusChanged():
            name, data = "status", {"status": event.status, "error": event.error}
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.get("/api/coordinator/stream")
async def stream(request: Request) -> StreamingResponse:
    """Stream live chat events as server-sent events.

    Events: ``text_delta`` (a piece of the answer), ``message`` (a saved
    message), and ``status`` (the session status). Lines that start with
    ``:`` are comments that keep the stream alive.
    """
    service = _service(request)
    if await service.info() is None:
        raise NoCoordinatorError

    async def body() -> AsyncIterator[str]:
        # Send something at once, so proxies (like the Vite dev server) pass
        # the response headers on and the browser sees the stream open.
        yield ": connected\n\n"
        async for event in service.events():
            yield _sse(event)

    return StreamingResponse(body(), media_type="text/event-stream")
