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

from open_crypto_agent.agents import (
    AgentError,
    AgentInfo,
    Agents,
    ChatEvent,
    ChatMessage,
    Harness,
    KeepAlive,
    MessageDone,
    Model,
    NoAgentError,
    StatusChanged,
    TextDelta,
    check_role,
)
from open_crypto_agent.mcp_tools import DEFAULT_MAX_WORKERS, Limits, build_mcp, mcp_url

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator

    from starlette.types import Receive, Scope, Send

DEFAULT_OMNIGENT_URL = "http://127.0.0.1:6767"
DEFAULT_PORT = 8000
REPO_ROOT = Path(__file__).resolve().parents[3]
AGENTS_DIR = REPO_ROOT / "agents"
CLIENT_DIST = REPO_ROOT / "client" / "dist"


class AgentService(Protocol):
    """What the routes need from the agents."""

    async def harnesses(self) -> list[Harness]: ...
    async def models(self, harness: str) -> list[Model]: ...
    async def list_all(self, role: str | None = None) -> list[AgentInfo]: ...
    async def get(self, agent_id: str) -> AgentInfo: ...
    async def create(
        self,
        role: str,
        harness: str,
        model: str | None,
        name: str,
        effort: str | None = None,
    ) -> AgentInfo: ...
    async def rename(self, agent_id: str, name: str) -> AgentInfo: ...
    async def set_model(self, agent_id: str, model: str | None) -> AgentInfo: ...
    async def set_effort(self, agent_id: str, effort: str | None) -> AgentInfo: ...
    async def delete(self, agent_id: str) -> None: ...
    async def messages(self, agent_id: str) -> list[ChatMessage]: ...
    async def send(self, agent_id: str, text: str) -> str: ...
    def events(self, agent_id: str) -> AsyncIterator[ChatEvent]: ...


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Start the MCP tools, and connect to Omnigent.

    A test can set ``app.state.agents`` first; then the app does not
    connect to Omnigent. The workspace comes from ``app.state.workspace``,
    and the port and the worker limit from ``app.state.port`` and
    ``app.state.max_workers``. ``python -m open_crypto_agent --workspace
    <folder>`` sets them before the app starts.
    """
    max_workers = getattr(app.state, "max_workers", DEFAULT_MAX_WORKERS)
    # A new MCP server each time the app starts: its session manager runs
    # only once.
    mcp = build_mcp(lambda: app.state.agents, Limits(max_workers=max_workers))
    app.state.mcp_app = mcp.streamable_http_app()
    async with mcp.session_manager.run(), _agents(app):
        yield


@asynccontextmanager
async def _agents(app: FastAPI) -> AsyncGenerator[None]:
    if getattr(app.state, "agents", None) is not None:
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
    port = getattr(app.state, "port", DEFAULT_PORT)
    async with OmnigentClient(base_url=url) as client:
        agents = Agents(
            client,
            base_url=url,
            agents_dir=AGENTS_DIR,
            workspace=str(workspace),
            mcp_url=mcp_url(port),
        )
        app.state.agents = agents
        try:
            yield
        finally:
            await agents.aclose()


app = FastAPI(title="Open Crypto Agent", lifespan=lifespan)


async def _mcp(scope: Scope, receive: Receive, send: Send) -> None:
    """Pass ``/mcp/`` to the MCP server the app started."""
    await scope["app"].state.mcp_app(scope, receive, send)


# The MCP tools for agents. See mcp_tools.py.
app.mount("/mcp", _mcp)


@app.exception_handler(AgentError)
async def agent_error(_request: Request, error: AgentError) -> JSONResponse:
    """Turn agent errors into HTTP errors with a readable message."""
    status = 404 if isinstance(error, NoAgentError) else 400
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


class AgentOut(BaseModel):
    id: str
    role: str
    name: str
    harness: str | None
    model: str | None
    effort: str | None
    status: str
    created_at: int


class CreateIn(BaseModel):
    role: str = Field(min_length=1)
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


def _service(request: Request) -> AgentService:
    return request.app.state.agents


@app.get("/api/harnesses")
async def list_harnesses(request: Request) -> list[HarnessOut]:
    """List the harnesses you can create an agent with."""
    return [HarnessOut(**asdict(h)) for h in await _service(request).harnesses()]


@app.get("/api/harnesses/{harness}/models")
async def list_models(harness: str, request: Request) -> list[ModelOut]:
    """List the models for a harness. Empty if the harness cannot list them."""
    return [ModelOut(**asdict(m)) for m in await _service(request).models(harness)]


@app.get("/api/agents")
async def list_agents(request: Request, role: str | None = None) -> list[AgentOut]:
    """List the agents, newest first. ``?role=`` keeps one role.

    ``model`` is always ``null`` here.
    """
    if role is not None:
        check_role(role)
    agents = await _service(request).list_all(role)
    return [AgentOut(**asdict(a)) for a in agents]


@app.post("/api/agents", status_code=201)
async def create_agent(body: CreateIn, request: Request) -> AgentOut:
    """Create an agent with a role, a harness, a name, and maybe a model and effort."""
    info = await _service(request).create(
        body.role, body.harness, body.model, body.name, body.effort
    )
    return AgentOut(**asdict(info))


@app.get("/api/agents/{agent_id}")
async def get_agent(agent_id: str, request: Request) -> AgentOut:
    """Return one agent."""
    return AgentOut(**asdict(await _service(request).get(agent_id)))


@app.patch("/api/agents/{agent_id}")
async def update_agent(agent_id: str, body: UpdateIn, request: Request) -> AgentOut:
    """Rename an agent, or change its model or reasoning effort."""
    service = _service(request)
    info = await service.get(agent_id)
    if body.name is not None:
        info = await service.rename(agent_id, body.name)
    if "model" in body.model_fields_set:
        info = await service.set_model(agent_id, body.model)
    if "effort" in body.model_fields_set:
        info = await service.set_effort(agent_id, body.effort)
    return AgentOut(**asdict(info))


@app.delete("/api/agents/{agent_id}", status_code=204)
async def delete_agent(agent_id: str, request: Request) -> None:
    """Delete an agent and its chat for good."""
    await _service(request).delete(agent_id)


@app.get("/api/agents/{agent_id}/messages")
async def list_messages(agent_id: str, request: Request) -> list[MessageOut]:
    """Return the chat history, oldest first."""
    messages = await _service(request).messages(agent_id)
    return [MessageOut(**asdict(m)) for m in messages]


@app.post("/api/agents/{agent_id}/messages", status_code=202)
async def send_message(agent_id: str, body: SendIn, request: Request) -> SendOut:
    """Send a message. The answer comes on the stream."""
    return SendOut(id=await _service(request).send(agent_id, body.text))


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


@app.get("/api/agents/{agent_id}/stream")
async def stream(agent_id: str, request: Request) -> StreamingResponse:
    """Stream live chat events as server-sent events.

    Events: ``text_delta`` (a piece of the answer), ``message`` (a saved
    message), and ``status`` (the session status). Lines that start with
    ``:`` are comments that keep the stream alive.
    """
    service = _service(request)
    await service.get(agent_id)

    async def body() -> AsyncIterator[str]:
        # Send something at once, so proxies (like the Vite dev server) pass
        # the response headers on and the browser sees the stream open.
        yield ": connected\n\n"
        async for event in service.events(agent_id):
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
