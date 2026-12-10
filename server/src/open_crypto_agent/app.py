"""The FastAPI app."""

import asyncio
import ipaddress
import json
import logging
import time
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import httpx2
from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from omnigent_client import OmnigentClient, OmnigentError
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
    ReasoningDelta,
    Schedule,
    StatusChanged,
    TextDelta,
    ToolOutput,
    Transports,
    UsageChanged,
    check_role,
    default_schedule,
)
from open_crypto_agent.backup import BackupError, BackupResult, backup, ensure_repo
from open_crypto_agent.bots import BotError, BotInfo, Bots, NoBotError
from open_crypto_agent.environment import find_tools, git_remote
from open_crypto_agent.mcp_tools import (
    DEFAULT_MAX_WORKERS,
    Limits,
    build_mcp,
    mcp_url,
    tools_version,
)
from open_crypto_agent.onboarding import (
    DEFAULT_LANGUAGE,
    GUIDE_FILE,
    clean_language,
    language_from_header,
    needs_onboarding,
    onboarding_message,
)
from open_crypto_agent.scheduler import Scheduler
from open_crypto_agent.secrets_store import (
    KINDS,
    NoSecretError,
    SecretError,
    SecretStore,
)
from open_crypto_agent.settings import config_dir

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator, Callable

    from starlette.types import ASGIApp, Receive, Scope, Send

DEFAULT_OMNIGENT_URL = "http://127.0.0.1:6767"
DEFAULT_PORT = 8000
REPO_ROOT = Path(__file__).resolve().parents[3]
AGENTS_DIR = REPO_ROOT / "agents"
CLIENT_DIST = REPO_ROOT / "client" / "dist"
BACKUP_INTERVAL = 30 * 60
"""Seconds between two backups of the workspace."""

log = logging.getLogger(__name__)


class AgentService(Protocol):
    """What the routes need from the agents."""

    async def harnesses(self) -> list[Harness]: ...
    async def models(self, harness: str) -> list[Model]: ...
    async def list_all(self, role: str | None = None) -> list[AgentInfo]: ...
    async def get(self, agent_id: str) -> AgentInfo: ...
    async def create(  # noqa: PLR0913 - optional choices.
        self,
        role: str,
        harness: str,
        model: str | None,
        name: str,
        effort: str | None = None,
        *,
        schedule: Schedule | None = None,
    ) -> AgentInfo: ...
    async def rename(self, agent_id: str, name: str) -> AgentInfo: ...
    async def set_model(self, agent_id: str, model: str | None) -> AgentInfo: ...
    async def set_effort(self, agent_id: str, effort: str | None) -> AgentInfo: ...
    async def set_schedule(
        self, agent_id: str, *, enabled: bool | None = None, every: int | None = None
    ) -> AgentInfo: ...
    async def delete(self, agent_id: str) -> None: ...
    async def messages(self, agent_id: str) -> list[ChatMessage]: ...
    async def send(self, agent_id: str, text: str) -> str: ...
    async def interrupt(self, agent_id: str) -> None: ...
    def events(self, agent_id: str) -> AsyncIterator[ChatEvent]: ...


@dataclass(frozen=True)
class AppConfig:
    """What the app needs to start.

    ``config_dir`` is the folder for the secrets and the bots. ``None``
    means :func:`~open_crypto_agent.settings.config_dir`. ``client_dist`` is
    the built web client; ``None`` serves only the API. ``omnigent`` lets
    tests send the Omnigent requests somewhere else, and ``clock`` lets them
    move the time of the scheduled runs.
    """

    workspace: Path
    port: int = DEFAULT_PORT
    max_workers: int = DEFAULT_MAX_WORKERS
    omnigent_url: str = DEFAULT_OMNIGENT_URL
    agents_dir: Path = AGENTS_DIR
    config_dir: Path | None = None
    client_dist: Path | None = None
    omnigent: Transports | None = None
    clock: Callable[[], float] = time.time


@dataclass
class Services:
    """What the app made when it started. The routes use these."""

    config: AppConfig
    agents: Agents
    secrets: SecretStore
    bots: Bots
    scheduler: Scheduler
    mcp_app: ASGIApp
    last_backup: BackupResult | None = field(default=None)


def services(request: Request) -> Services:
    return request.app.state.services


def create_app(config: AppConfig) -> FastAPI:
    """Make the app. It starts its parts when it starts (see :func:`lifespan`)."""
    app = FastAPI(title="Open Crypto Agent", lifespan=lifespan)
    app.state.config = config
    # The MCP tools for agents. See mcp_tools.py.
    app.mount("/mcp", _mcp)
    app.exception_handler(AgentError)(agent_error)
    app.exception_handler(SecretError)(secret_error)
    app.exception_handler(BotError)(bot_error)
    app.exception_handler(BackupError)(backup_error)
    app.include_router(router)
    if config.client_dist is not None:
        serve_client(app, config.client_dist)
    return app


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Start the parts of the app, and stop them when the app stops.

    This opens the secrets and the bots, makes the workspace a Git
    repository, connects to Omnigent, and starts the MCP tools. In the
    background, it backs up the workspace every :data:`BACKUP_INTERVAL`
    seconds, wakes agents on their schedule (see ``scheduler.py``), and
    installs the agents again once, so the agents that already run get the
    new tools and prompts of this version of the app (see
    :meth:`Agents.update_installed`).
    """
    config: AppConfig = app.state.config
    folder = config.config_dir or config_dir()
    secrets = SecretStore(folder / "secrets.json")
    bots = Bots(config.workspace, folder / "bots")
    try:
        if ensure_repo(config.workspace):
            log.info("made the workspace a Git repository: %s", config.workspace)
    except BackupError as error:
        log.warning("the workspace is not a Git repository: %s", error)
    # A new MCP server each time the app starts: its session manager runs
    # only once.
    mcp = build_mcp(
        lambda: app.state.services.agents, Limits(max_workers=config.max_workers)
    )
    transports = config.omnigent or Transports()
    async with OmnigentClient(
        base_url=config.omnigent_url, transport=transports.client
    ) as client:
        agents = Agents(
            client,
            base_url=config.omnigent_url,
            agents_dir=config.agents_dir,
            workspace=str(config.workspace),
            mcp_url=mcp_url(config.port),
            mcp_version=await tools_version(mcp),
            transport=transports.direct,
        )
        state = Services(
            config=config,
            agents=agents,
            secrets=secrets,
            bots=bots,
            scheduler=Scheduler(
                lambda: agents, clock=config.clock, agents_dir=config.agents_dir
            ),
            mcp_app=mcp.streamable_http_app(),
        )
        app.state.services = state
        tasks = [
            asyncio.create_task(_back_up_often(state)),
            asyncio.create_task(state.scheduler.run()),
            asyncio.create_task(_update_installed(agents)),
        ]
        try:
            async with mcp.session_manager.run():
                yield
        finally:
            for task in tasks:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
            await agents.aclose()


async def _update_installed(agents: Agents) -> None:
    try:
        names = await agents.update_installed()
    except (AgentError, OmnigentError, httpx2.HTTPError) as error:
        log.warning("could not install the agents again: %s", error)
        return
    if names:
        log.info("installed the agents again: %s", ", ".join(names))


async def _back_up_often(state: Services) -> None:
    while True:
        await asyncio.sleep(BACKUP_INTERVAL)
        try:
            result = await asyncio.to_thread(
                backup, state.config.workspace, state.secrets.hidden_values()
            )
        except BackupError as error:
            log.warning("backup failed: %s", error)
            continue
        state.last_backup = result
        log.info("backup: %s", result.message)


async def _mcp(scope: Scope, receive: Receive, send: Send) -> None:
    """Pass ``/mcp/`` to the MCP server the app started."""
    await scope["app"].state.services.mcp_app(scope, receive, send)


async def agent_error(_request: Request, error: AgentError) -> JSONResponse:
    """Turn agent errors into HTTP errors with a readable message."""
    status = 404 if isinstance(error, NoAgentError) else 400
    return JSONResponse(status_code=status, content={"detail": str(error)})


async def secret_error(_request: Request, error: SecretError) -> JSONResponse:
    status = 404 if isinstance(error, NoSecretError) else 400
    return JSONResponse(status_code=status, content={"detail": str(error)})


async def bot_error(_request: Request, error: BotError) -> JSONResponse:
    status = 404 if isinstance(error, NoBotError) else 400
    return JSONResponse(status_code=status, content={"detail": str(error)})


async def backup_error(_request: Request, error: BackupError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(error)})


router = APIRouter()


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


class ScheduleOut(BaseModel):
    enabled: bool
    every_minutes: int


class ScheduleIn(BaseModel):
    """Send only what changes."""

    enabled: bool | None = None
    every_minutes: int | None = Field(default=None, ge=1, le=24 * 60)


class UsageOut(BaseModel):
    context_tokens: int | None = None
    context_window: int | None = None
    cost_usd: float | None = None


class AgentOut(BaseModel):
    id: str
    role: str
    name: str
    harness: str | None
    model: str | None
    effort: str | None
    status: str
    created_at: int
    schedule: ScheduleOut
    usage: UsageOut | None = None
    """Only for one agent, not in the list."""


def _agent_out(info: AgentInfo) -> AgentOut:
    data = asdict(info)
    data["schedule"] = ScheduleOut(
        enabled=info.schedule.enabled, every_minutes=info.schedule.every
    )
    return AgentOut(**data)


class CreateIn(BaseModel):
    role: str = Field(min_length=1)
    harness: str = Field(min_length=1)
    model: str | None = None
    effort: str | None = None
    name: str = Field(min_length=1, max_length=100)
    schedule: ScheduleIn | None = None
    """Leave it out for the default of the role."""
    language: str | None = Field(default=None, max_length=35)
    """The person's language, like ``ja`` or ``en-US`` (``navigator.language``).

    Used only for onboarding. Leave it out to use the ``Accept-Language``
    header.
    """


class UpdateIn(BaseModel):
    """Send only what changes.

    ``"model": null`` and ``"effort": null`` mean the harness default.
    """

    name: str | None = Field(default=None, min_length=1, max_length=100)
    model: str | None = None
    effort: str | None = None
    schedule: ScheduleIn | None = None


class ToolCallOut(BaseModel):
    name: str
    input: str
    output: str | None = None


class MessageOut(BaseModel):
    id: str
    role: str
    """``user``, ``assistant``, ``error``, ``reasoning``, or ``tool``."""
    text: str
    created_at: int | None = None
    tool: ToolCallOut | None = None


class SendIn(BaseModel):
    text: str = Field(min_length=1)


class SendOut(BaseModel):
    id: str


def _service(request: Request) -> AgentService:
    return services(request).agents


@router.get("/api/harnesses")
async def list_harnesses(request: Request) -> list[HarnessOut]:
    """List the harnesses you can create an agent with."""
    return [HarnessOut(**asdict(h)) for h in await _service(request).harnesses()]


@router.get("/api/harnesses/{harness}/models")
async def list_models(harness: str, request: Request) -> list[ModelOut]:
    """List the models for a harness. Empty if the harness cannot list them."""
    return [ModelOut(**asdict(m)) for m in await _service(request).models(harness)]


@router.get("/api/agents")
async def list_agents(request: Request, role: str | None = None) -> list[AgentOut]:
    """List the agents, newest first. ``?role=`` keeps one role.

    ``model`` is always ``null`` here.
    """
    if role is not None:
        check_role(role)
    agents = await _service(request).list_all(role)
    return [_agent_out(a) for a in agents]


@router.post("/api/agents", status_code=201)
async def create_agent(body: CreateIn, request: Request) -> AgentOut:
    """Create an agent with a role, a harness, a name, and maybe a model and effort.

    A coordinator created before the workspace has a policy starts the
    onboarding chat on its own (see ``onboarding.py``).
    """
    schedule = None
    if body.schedule is not None:
        default = default_schedule(body.role)
        schedule = Schedule(
            enabled=default.enabled
            if body.schedule.enabled is None
            else body.schedule.enabled,
            every=body.schedule.every_minutes or default.every,
        )
    service = _service(request)
    info = await service.create(
        body.role, body.harness, body.model, body.name, body.effort, schedule=schedule
    )
    config = services(request).config
    if info.role == "coordinator" and needs_onboarding(config.workspace):
        language = (
            clean_language(body.language)
            or language_from_header(request.headers.get("accept-language"))
            or DEFAULT_LANGUAGE
        )
        guide = (config.agents_dir / "coordinator" / GUIDE_FILE).read_text()
        await service.send(info.id, onboarding_message(language, guide))
        # Show the agent as busy right away, so the chat waits for its answer.
        info = await service.get(info.id)
    return _agent_out(info)


@router.get("/api/agents/{agent_id}")
async def get_agent(agent_id: str, request: Request) -> AgentOut:
    """Return one agent."""
    return _agent_out(await _service(request).get(agent_id))


@router.patch("/api/agents/{agent_id}")
async def update_agent(agent_id: str, body: UpdateIn, request: Request) -> AgentOut:
    """Rename an agent, or change its model, reasoning effort, or schedule."""
    service = _service(request)
    info = await service.get(agent_id)
    if body.name is not None:
        info = await service.rename(agent_id, body.name)
    if "model" in body.model_fields_set:
        info = await service.set_model(agent_id, body.model)
    if "effort" in body.model_fields_set:
        info = await service.set_effort(agent_id, body.effort)
    if body.schedule is not None:
        info = await service.set_schedule(
            agent_id,
            enabled=body.schedule.enabled,
            every=body.schedule.every_minutes,
        )
    return _agent_out(info)


@router.delete("/api/agents/{agent_id}", status_code=204)
async def delete_agent(agent_id: str, request: Request) -> None:
    """Delete an agent and its chat for good."""
    await _service(request).delete(agent_id)


@router.get("/api/agents/{agent_id}/messages")
async def list_messages(agent_id: str, request: Request) -> list[MessageOut]:
    """Return the chat history, oldest first."""
    messages = await _service(request).messages(agent_id)
    return [MessageOut(**asdict(m)) for m in messages]


@router.post("/api/agents/{agent_id}/messages", status_code=202)
async def send_message(agent_id: str, body: SendIn, request: Request) -> SendOut:
    """Send a message. The answer comes on the stream."""
    return SendOut(id=await _service(request).send(agent_id, body.text))


@router.post("/api/agents/{agent_id}/interrupt", status_code=204)
async def interrupt(agent_id: str, request: Request) -> None:
    """Stop the turn that is going on. The status goes back to ``idle``."""
    await _service(request).interrupt(agent_id)


def _sse(event: ChatEvent) -> str:
    match event:
        case KeepAlive():
            # An SSE comment. Clients ignore it, but it keeps proxies from
            # closing an idle stream.
            return ": keepalive\n\n"
        case TextDelta():
            name, data = "text_delta", {"delta": event.delta}
        case ReasoningDelta():
            name, data = "reasoning_delta", {"delta": event.delta}
        case MessageDone():
            name, data = "message", asdict(event.message)
        case ToolOutput():
            name, data = "tool_output", asdict(event)
        case UsageChanged():
            name, data = "usage", asdict(event.usage)
        case StatusChanged():
            name, data = "status", {"status": event.status, "error": event.error}
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/api/agents/{agent_id}/stream")
async def stream(agent_id: str, request: Request) -> StreamingResponse:
    """Stream live chat events as server-sent events.

    Events: ``text_delta`` (a piece of the answer), ``reasoning_delta`` (a
    piece of the agent's thinking), ``message`` (a saved message, thought,
    or tool call), ``tool_output`` (a tool call ended), ``usage`` (context
    and cost), and ``status`` (the session status). Lines that start with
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


def _require_local(request: Request) -> None:
    """Allow only calls from this machine.

    Agents and bots run on this machine. Other machines (when the app
    listens on ``0.0.0.0``) cannot read secret values or start commands.
    """
    host = request.client.host if request.client else ""
    try:
        local = ipaddress.ip_address(host).is_loopback
    except ValueError:
        local = host == "localhost"
    if not local:
        raise HTTPException(status_code=403, detail="only allowed from this machine")


class SecretOut(BaseModel):
    name: str
    kind: str
    venue: str
    note: str
    fields: list[str]
    updated_at: int


class SecretIn(BaseModel):
    kind: str = Field(min_length=1)
    venue: str = Field(default="", max_length=100)
    note: str = Field(default="", max_length=500)
    values: dict[str, str]


class SecretValuesOut(BaseModel):
    name: str
    kind: str
    venue: str
    values: dict[str, str]


class KindFieldOut(BaseModel):
    name: str
    required: bool
    secret: bool


class KindOut(BaseModel):
    id: str
    label: str
    fields: list[KindFieldOut]


def _secrets(request: Request) -> SecretStore:
    return services(request).secrets


@router.get("/api/secret-kinds")
def list_secret_kinds() -> list[KindOut]:
    """List the kinds of secrets and their fields."""
    return [
        KindOut(
            id=k.id,
            label=k.label,
            fields=[KindFieldOut(**asdict(f)) for f in k.fields],
        )
        for k in KINDS.values()
    ]


@router.get("/api/secrets")
def list_secrets(request: Request) -> list[SecretOut]:
    """List the saved secrets, without their values."""
    return [SecretOut(**asdict(s)) for s in _secrets(request).all()]


@router.put("/api/secrets/{name}")
def save_secret(name: str, body: SecretIn, request: Request) -> SecretOut:
    """Save a secret, or replace it. The values are never sent back here."""
    info = _secrets(request).set(
        name, body.kind, body.values, venue=body.venue, note=body.note
    )
    return SecretOut(**asdict(info))


@router.delete("/api/secrets/{name}", status_code=204)
def delete_secret(name: str, request: Request) -> None:
    """Delete a secret for good."""
    _secrets(request).delete(name)


@router.get("/api/secrets/{name}/values")
def read_secret(name: str, request: Request) -> SecretValuesOut:
    """Return a secret with its values. Only from this machine.

    Agents and bots call this. The web client never does.
    """
    _require_local(request)
    return SecretValuesOut(**asdict(_secrets(request).get(name)))


class ToolOut(BaseModel):
    name: str
    purpose: str
    path: str | None


class BackupOut(BaseModel):
    committed: bool
    pushed: bool
    message: str


class EnvironmentOut(BaseModel):
    workspace: str
    tools: list[ToolOut]
    git_remote: str | None
    last_backup: BackupOut | None


def _backup_out(result: BackupResult | None) -> BackupOut | None:
    return None if result is None else BackupOut(**asdict(result))


@router.get("/api/environment")
def environment(request: Request) -> EnvironmentOut:
    """Return what this machine has: tools, the Git remote, the last backup."""
    state = services(request)
    workspace = state.config.workspace
    return EnvironmentOut(
        workspace=str(workspace),
        tools=[ToolOut(**asdict(t)) for t in find_tools()],
        git_remote=git_remote(workspace),
        last_backup=_backup_out(state.last_backup),
    )


@router.post("/api/backup")
def back_up_now(request: Request) -> BackupOut:
    """Commit and push the workspace now."""
    state = services(request)
    result = backup(state.config.workspace, state.secrets.hidden_values())
    state.last_backup = result
    return BackupOut(**asdict(result))


class BotOut(BaseModel):
    name: str
    folder: str
    command: list[str]
    status: str


class BotIn(BaseModel):
    folder: str = Field(min_length=1)
    command: list[str] = Field(min_length=1)


def _bots(request: Request) -> Bots:
    return services(request).bots


def _bot_out(info: BotInfo) -> BotOut:
    return BotOut(**asdict(info))


@router.get("/api/bots")
def list_bots(request: Request) -> list[BotOut]:
    """List the bots and their status."""
    return [_bot_out(b) for b in _bots(request).all()]


@router.put("/api/bots/{name}")
def start_bot(name: str, body: BotIn, request: Request) -> BotOut:
    """Start a bot, or restart it. Only from this machine."""
    _require_local(request)
    return _bot_out(_bots(request).start(name, body.folder, body.command))


@router.post("/api/bots/{name}/start")
def restart_bot(name: str, request: Request) -> BotOut:
    """Start a bot again with its saved folder and command.

    This works from other machines too, because it runs only a command
    that an agent on this machine saved before.
    """
    return _bot_out(_bots(request).restart(name))


@router.post("/api/bots/{name}/stop")
def stop_bot(name: str, request: Request) -> BotOut:
    """Stop a bot."""
    return _bot_out(_bots(request).stop(name))


@router.delete("/api/bots/{name}", status_code=204)
def delete_bot(name: str, request: Request) -> None:
    """Stop a bot and remove it from the list."""
    _bots(request).delete(name)


@router.get("/api/bots/{name}/logs")
def bot_logs(name: str, request: Request, lines: int = 200) -> list[str]:
    """Return the last lines of a bot log. Secret values are hidden."""
    return _bots(request).logs(name, max(1, min(lines, 5000)))


@router.api_route(
    "/api/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    include_in_schema=False,
)
async def unknown_api(path: str) -> None:
    """Answer ``404`` for an unknown API route, whatever the method.

    Without this, ``serve_client`` makes a ``PUT`` or ``POST`` to an unknown
    route answer ``405 Method Not Allowed``, which hides the real problem:
    most often an app that still runs old code. Keep this after all API
    routes.
    """
    msg = f"no API route /api/{path}. If you just updated the app, restart it"
    raise HTTPException(status_code=404, detail=msg)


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
