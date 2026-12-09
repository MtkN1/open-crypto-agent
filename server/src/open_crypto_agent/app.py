"""The FastAPI app."""

import json
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from omnigent_client import OmnigentClient
from pydantic import BaseModel, Field

from open_crypto_agent.coordinator import (
    ChatEvent,
    ChatMessage,
    CoordinatorError,
    CoordinatorInfo,
    Coordinators,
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
CLIENT_DIST = REPO_ROOT / "client" / "dist"


class CoordinatorService(Protocol):
    """What the routes need from the coordinators."""

    async def harnesses(self) -> list[Harness]: ...
    async def models(self, harness: str) -> list[Model]: ...
    async def list_all(self) -> list[CoordinatorInfo]: ...
    async def get(self, coordinator_id: str) -> CoordinatorInfo: ...
    async def create(
        self, harness: str, model: str | None, name: str, effort: str | None = None
    ) -> CoordinatorInfo: ...
    async def rename(self, coordinator_id: str, name: str) -> CoordinatorInfo: ...
    async def set_model(
        self, coordinator_id: str, model: str | None
    ) -> CoordinatorInfo: ...
    async def set_effort(
        self, coordinator_id: str, effort: str | None
    ) -> CoordinatorInfo: ...
    async def delete(self, coordinator_id: str) -> None: ...
    async def messages(self, coordinator_id: str) -> list[ChatMessage]: ...
    async def send(self, coordinator_id: str, text: str) -> str: ...
    def events(self, coordinator_id: str) -> AsyncIterator[ChatEvent]: ...


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Connect to Omnigent, unless a test already set the coordinators.

    The workspace comes from ``app.state.workspace``. ``python -m
    open_crypto_agent --workspace <folder>`` sets it before the app starts.
    """
    if getattr(app.state, "coordinators", None) is not None:
        yield
        return
    workspace = getattr(app.state, "workspace", None)
    if workspace is None:
        msg = (
            "no workspace. Start the app with "
            "`python -m open_crypto_agent --workspace <folder>`"
        )
        raise RuntimeError(msg)
    url = DEFAULT_OMNIGENT_URL
    agent_dir = DEFAULT_AGENT_DIR
    async with OmnigentClient(base_url=url) as client:
        coordinators = Coordinators(
            client, base_url=url, agent_dir=agent_dir, workspace=str(workspace)
        )
        app.state.coordinators = coordinators
        try:
            yield
        finally:
            await coordinators.aclose()


app = FastAPI(title="Open Crypto Agent", lifespan=lifespan)


@app.exception_handler(CoordinatorError)
async def coordinator_error(_request: Request, error: CoordinatorError) -> JSONResponse:
    """Turn coordinator errors into HTTP errors with a readable message."""
    status = 404 if isinstance(error, NoCoordinatorError) else 400
    return JSONResponse(status_code=status, content={"detail": str(error)})


class HarnessOut(BaseModel):
    id: str
    status: str
    label: str | None = None
    efforts: list[str]


class ModelOut(BaseModel):
    id: str
    name: str
    default: bool
    efforts: list[str]


class CoordinatorOut(BaseModel):
    id: str
    name: str
    harness: str | None
    model: str | None
    effort: str | None
    status: str
    created_at: int


class CreateIn(BaseModel):
    harness: str = Field(min_length=1)
    model: str | None = None
    effort: str | None = None
    name: str = Field(min_length=1, max_length=100)


class UpdateIn(BaseModel):
    """Send only what changes.

    ``"model": null`` and ``"effort": null`` mean the harness default.
    """

    name: str | None = Field(default=None, min_length=1, max_length=100)
    model: str | None = None
    effort: str | None = None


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
    return request.app.state.coordinators


@app.get("/api/harnesses")
async def list_harnesses(request: Request) -> list[HarnessOut]:
    """List the harnesses you can create the coordinator with."""
    return [HarnessOut(**asdict(h)) for h in await _service(request).harnesses()]


@app.get("/api/harnesses/{harness}/models")
async def list_models(harness: str, request: Request) -> list[ModelOut]:
    """List the models for a harness. Empty if the harness cannot list them."""
    return [ModelOut(**asdict(m)) for m in await _service(request).models(harness)]


@app.get("/api/coordinators")
async def list_coordinators(request: Request) -> list[CoordinatorOut]:
    """List the coordinators, newest first. ``model`` is always ``null`` here."""
    return [CoordinatorOut(**asdict(c)) for c in await _service(request).list_all()]


@app.post("/api/coordinators", status_code=201)
async def create_coordinator(body: CreateIn, request: Request) -> CoordinatorOut:
    """Create a coordinator with a harness, a name, and maybe a model and effort."""
    info = await _service(request).create(
        body.harness, body.model, body.name, body.effort
    )
    return CoordinatorOut(**asdict(info))


@app.get("/api/coordinators/{coordinator_id}")
async def get_coordinator(coordinator_id: str, request: Request) -> CoordinatorOut:
    """Return one coordinator."""
    return CoordinatorOut(**asdict(await _service(request).get(coordinator_id)))


@app.patch("/api/coordinators/{coordinator_id}")
async def update_coordinator(
    coordinator_id: str, body: UpdateIn, request: Request
) -> CoordinatorOut:
    """Rename a coordinator, or change its model or reasoning effort."""
    service = _service(request)
    info = await service.get(coordinator_id)
    if body.name is not None:
        info = await service.rename(coordinator_id, body.name)
    if "model" in body.model_fields_set:
        info = await service.set_model(coordinator_id, body.model)
    if "effort" in body.model_fields_set:
        info = await service.set_effort(coordinator_id, body.effort)
    return CoordinatorOut(**asdict(info))


@app.delete("/api/coordinators/{coordinator_id}", status_code=204)
async def delete_coordinator(coordinator_id: str, request: Request) -> None:
    """Delete a coordinator and its chat for good."""
    await _service(request).delete(coordinator_id)


@app.get("/api/coordinators/{coordinator_id}/messages")
async def list_messages(coordinator_id: str, request: Request) -> list[MessageOut]:
    """Return the chat history, oldest first."""
    messages = await _service(request).messages(coordinator_id)
    return [MessageOut(**asdict(m)) for m in messages]


@app.post("/api/coordinators/{coordinator_id}/messages", status_code=202)
async def send_message(coordinator_id: str, body: SendIn, request: Request) -> SendOut:
    """Send a message. The answer comes on the stream."""
    return SendOut(id=await _service(request).send(coordinator_id, body.text))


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


@app.get("/api/coordinators/{coordinator_id}/stream")
async def stream(coordinator_id: str, request: Request) -> StreamingResponse:
    """Stream live chat events as server-sent events.

    Events: ``text_delta`` (a piece of the answer), ``message`` (a saved
    message), and ``status`` (the session status). Lines that start with
    ``:`` are comments that keep the stream alive.
    """
    service = _service(request)
    await service.get(coordinator_id)

    async def body() -> AsyncIterator[str]:
        # Send something at once, so proxies (like the Vite dev server) pass
        # the response headers on and the browser sees the stream open.
        yield ": connected\n\n"
        async for event in service.events(coordinator_id):
            yield _sse(event)

    return StreamingResponse(body(), media_type="text/event-stream")


def serve_client(app: FastAPI, dist: Path) -> None:
    """Serve the built web client in ``dist`` (from ``pnpm build``).

    Add this after all API routes. A path that is a file in ``dist`` gets that
    file. Any other path outside ``/api`` gets ``index.html``, so the client
    can handle routes like ``/c/<id>``.
    """
    root = dist.resolve()
    index = root / "index.html"

    @app.get("/{path:path}", include_in_schema=False)
    async def client(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404)
        file = (root / path).resolve()
        if path and file.is_file() and file.is_relative_to(root):
            return FileResponse(file)
        return FileResponse(index)
