"""The web app: a chat page and a WebSocket to the coordinator."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from importlib.resources import files
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from oca_mcp.server import create_server

from oca_server.acp_agent import RUNTIMES
from oca_server.coordinator import Coordinator

# The web page (apps/web) is built into this folder by "pnpm build".
WEB_DIR = Path(str(files("oca_server").joinpath("web")))

NO_WEB_PAGE = """<!doctype html>
<title>Open Crypto Agent</title>
<p>Open Crypto Agent is running, but the web page is not built yet.
Run <code>pnpm install</code> and <code>pnpm build</code>, then reload this page.</p>
"""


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
