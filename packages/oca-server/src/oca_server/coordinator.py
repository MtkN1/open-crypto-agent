"""The coordinator: the agent the user talks to. It can run other agents."""

import asyncio
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from importlib.resources import files
from pathlib import Path

from acp.schema import HttpMcpServer, PermissionOption
from oca_core.agents import load_agents

from oca_server.acp_agent import AcpAgent, Event

ROLE = files("oca_server").joinpath("coordinator.md").read_text()


class Coordinator:
    """Runs the coordinator agent and sends its events to listeners (the web pages).

    The coordinator can also run the agents in app/agents/ of the repository,
    with the run_agent tool. Each run starts a new ACP agent.
    """

    def __init__(
        self,
        command: list[str],
        cwd: Path,
        runtimes: dict[str, list[str]],
        mcp_url: str | None = None,
    ) -> None:
        self.cwd = cwd.resolve()
        self.runtimes = runtimes
        mcp_servers = (
            [HttpMcpServer(name="open-crypto-agent", url=mcp_url, headers=[])] if mcp_url else []
        )
        self._agent = AcpAgent(
            command,
            self.cwd,
            ROLE,
            mcp_servers,
            self._send,
            self.ask_permission,
        )
        self._listeners: set[asyncio.Queue[Event]] = set()
        # All events so far. A new listener gets them first, so a reloaded page shows the chat.
        self._history: list[Event] = []
        # The latest settings of the coordinator (model and so on). Not kept in the history.
        self._config: Event | None = None
        self._permissions: dict[str, asyncio.Future[str | None]] = {}
        self._turn = asyncio.Lock()
        self._tasks: set[asyncio.Task[None]] = set()
        self._running = False

    @property
    def agent_name(self) -> str:
        return self._agent.name

    @asynccontextmanager
    async def run(self) -> AsyncGenerator[None]:
        """Start the coordinator agent. Stop it at the end."""
        async with self._agent.run():
            self._running = True
            try:
                yield
            finally:
                self._running = False
                for task in self._tasks:
                    task.cancel()

    # Listeners

    def subscribe(self) -> asyncio.Queue[Event]:
        queue: asyncio.Queue[Event] = asyncio.Queue()
        if self._config:
            queue.put_nowait(self._config)
        for event in self._history:
            queue.put_nowait(event)
        self._listeners.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[Event]) -> None:
        self._listeners.discard(queue)

    def _send(self, event: Event) -> None:
        if event["type"] == "config":
            self._config = event
        else:
            self._history.append(event)
        for queue in self._listeners:
            queue.put_nowait(event)

    # Actions from the user

    def start_prompt(self, text: str) -> None:
        """Send a message to the coordinator. The answer comes as events."""
        task = asyncio.create_task(self._prompt(text))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _prompt(self, text: str) -> None:
        if not self._running:
            self._send({"type": "error", "message": "The agent is not running."})
            return
        if self._turn.locked():
            self._send({"type": "error", "message": "The agent is still working. Please wait."})
            return
        async with self._turn:
            self._send({"type": "user", "text": text})
            try:
                stop_reason = await self._agent.prompt(text)
            except Exception as error:
                self._send({"type": "error", "message": str(error)})
                self._send({"type": "done", "stopReason": "error"})
                return
            self._send({"type": "done", "stopReason": stop_reason})

    def answer_permission(self, request_id: str, option_id: str | None) -> None:
        """Answer a permission request. None means the request is cancelled."""
        future = self._permissions.pop(request_id, None)
        if future and not future.done():
            future.set_result(option_id)
            self._send({"type": "permission_closed", "id": request_id, "optionId": option_id})

    async def set_config(self, config_id: str, value: str | bool) -> None:
        """Change a setting of the coordinator, for example the model."""
        try:
            await self._agent.set_config(config_id, value)
        except Exception as error:
            self._send({"type": "error", "message": f"Could not change the setting: {error}"})

    async def cancel(self) -> None:
        """Stop the current turn."""
        for request_id in list(self._permissions):
            self.answer_permission(request_id, None)
        await self._agent.cancel()

    async def ask_permission(self, title: str, options: list[PermissionOption]) -> str | None:
        """Show a permission request on the web pages and wait for the answer."""
        if not self._listeners:
            # Nobody can answer, so we say no.
            return None
        request_id = uuid.uuid4().hex
        future: asyncio.Future[str | None] = asyncio.get_running_loop().create_future()
        self._permissions[request_id] = future
        self._send(
            {
                "type": "permission",
                "id": request_id,
                "title": title,
                "options": [
                    {"id": option.option_id, "name": option.name, "kind": option.kind}
                    for option in options
                ],
            }
        )
        return await future

    # Tools for the coordinator (see oca_mcp.server.AgentRunner)

    def list_agents(self) -> list[dict[str, str]]:
        return [
            {"name": agent.name, "agent": agent.runtime, "model": agent.model or "default"}
            for agent in load_agents(self.cwd).values()
        ]

    async def run_agent(self, name: str, task: str) -> str:
        """Start the agent, give it the task, and return its answer."""
        definition = load_agents(self.cwd).get(name)
        if definition is None:
            return f'There is no agent "{name}". Make app/agents/{name}.md first.'
        command = self.runtimes.get(definition.runtime)
        if command is None:
            known = ", ".join(sorted(self.runtimes))
            return f'Unknown agent "{definition.runtime}" in {name}.md. Use one of: {known}.'

        run_id = uuid.uuid4().hex
        answer: list[str] = []

        def on_event(event: Event) -> None:
            # We keep the answer, and show the tool calls on the page with the agent's name.
            match event["type"]:
                case "text":
                    answer.append(event["text"])
                case "tool":
                    title = event["title"] and f"{name}: {event['title']}"
                    self._send({**event, "id": f"{run_id}-{event['id']}", "title": title})

        async def ask(title: str, options: list[PermissionOption]) -> str | None:
            return await self.ask_permission(f"{name}: {title}", options)

        agent = AcpAgent(command, self.cwd, definition.prompt, [], on_event, ask)
        self._send(
            {"type": "tool", "id": run_id, "title": f"Agent {name}", "status": "in_progress"}
        )
        try:
            async with agent.run():
                if definition.model:
                    await agent.set_model(definition.model)
                stop_reason = await agent.prompt(task)
        except Exception as error:
            self._send({"type": "tool", "id": run_id, "title": None, "status": "failed"})
            return f"The agent {name} failed: {error}"
        self._send({"type": "tool", "id": run_id, "title": None, "status": "completed"})
        text = "".join(answer).strip()
        if stop_reason != "end_turn":
            text += f"\n\n(The agent stopped: {stop_reason})"
        return text
