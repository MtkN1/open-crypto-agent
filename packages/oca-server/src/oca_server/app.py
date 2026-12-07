"""The web app: a chat page and a WebSocket to the coordinator."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from importlib.resources import files
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from oca_core.agents import AgentDefinition, delete_agent, load_agents, save_agent
from oca_mcp.server import create_server
from pydantic import BaseModel

from oca_server.acp_agent import RUNTIMES
from oca_server.coordinator import Coordinator

# The web page (apps/web) is built into this folder by "pnpm build".
WEB_DIR = Path(str(files("oca_server").joinpath("web")))

NO_WEB_PAGE = """<!doctype html>
<title>Open Crypto Agent</title>
<p>Open Crypto Agent is running, but the web page is not built yet.
Run <code>pnpm install</code> and <code>pnpm build</code>, then reload this page.</p>
"""


class AgentBody(BaseModel):
    agent: str
    model: str | None = None
    prompt: str


class RunBody(BaseModel):
    task: str


def create_app(
    agent_command: list[str],
    cwd: Path,
    runtimes: dict[str, list[str]] | None = None,
    mcp_url: str | None = None,
) -> FastAPI:
    """Make the app. mcp_url is where the agents find the /mcp tools of this server."""
    coordinator = Coordinator(agent_command, cwd, runtimes or RUNTIMES, mcp_url)
    # The tools for the coordinator, served at /mcp/ with streamable HTTP.
    mcp_app = create_server(coordinator.cwd, coordinator).http_app(path="/")

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        async with mcp_app.lifespan(mcp_app), coordinator.run():
            yield

    app = FastAPI(title="Open Crypto Agent", lifespan=lifespan)
    app.state.coordinator = coordinator
    app.mount("/mcp", mcp_app)

    # The agents in app/agents/ of the repository. The page uses these to show and edit them.

    @app.get("/api/agents")
    async def get_agents() -> dict[str, object]:
        agents = [
            {"name": a.name, "agent": a.runtime, "model": a.model, "prompt": a.prompt}
            for a in load_agents(coordinator.cwd).values()
        ]
        return {"agents": agents, "runtimes": sorted(coordinator.runtimes)}

    @app.put("/api/agents/{name}")
    async def put_agent(name: str, body: AgentBody) -> dict[str, str]:
        definition = AgentDefinition(
            name=name, runtime=body.agent, prompt=body.prompt, model=body.model or None
        )
        try:
            save_agent(coordinator.cwd, definition)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        return {"name": name}

    @app.delete("/api/agents/{name}")
    async def remove_agent(name: str) -> dict[str, str]:
        if not delete_agent(coordinator.cwd, name):
            raise HTTPException(404, f'There is no agent "{name}".')
        return {"name": name}

    @app.post("/api/agents/{name}/runs")
    async def run_agent(name: str, body: RunBody) -> dict[str, object]:
        if name not in load_agents(coordinator.cwd):
            raise HTTPException(404, f'There is no agent "{name}".')
        return await coordinator.start_run(name, body.task)

    @app.websocket("/ws")
    async def chat(websocket: WebSocket) -> None:
        await websocket.accept()
        await websocket.send_json({"type": "ready", "agent": coordinator.agent_name})
        events = coordinator.subscribe()

        async def send_events() -> None:
            while True:
                await websocket.send_json(await events.get())

        sender = asyncio.create_task(send_events())
        try:
            while True:
                message = await websocket.receive_json()
                match message.get("type"):
                    case "prompt":
                        coordinator.start_prompt(str(message["text"]))
                    case "permission":
                        coordinator.answer_permission(str(message["id"]), message.get("optionId"))
                    case "config":
                        await coordinator.set_config(str(message["id"]), message["value"])
                    case "cancel":
                        await coordinator.cancel()
        except WebSocketDisconnect:
            pass
        finally:
            sender.cancel()
            coordinator.unsubscribe(events)

    if (WEB_DIR / "index.html").is_file():
        app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    else:

        @app.get("/", response_class=HTMLResponse)
        async def index() -> str:
            return NO_WEB_PAGE

    return app
