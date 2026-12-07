"""The web app: a chat page and a WebSocket to the coordinator."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from importlib.resources import files
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

from oca_server.coordinator import Coordinator


def create_app(agent_command: list[str], cwd: Path) -> FastAPI:
    coordinator = Coordinator(agent_command, cwd)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        async with coordinator.run():
            yield

    app = FastAPI(title="Open Crypto Agent", lifespan=lifespan)

    @app.get("/", response_class=HTMLResponse)
    async def index() -> str:
        return files("oca_server").joinpath("chat.html").read_text()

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
                    case "cancel":
                        await coordinator.cancel()
        except WebSocketDisconnect:
            pass
        finally:
            sender.cancel()
            coordinator.unsubscribe(events)

    return app
