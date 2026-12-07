"""The coordinator: the agent the user talks to. It can run other agents."""

import asyncio
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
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
        self._runs: dict[str, Event] = {}
        self._run_tasks: dict[str, asyncio.Task[None]] = {}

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
                for task in [*self._tasks, *self._run_tasks.values()]:
                    task.cancel()

    # Listeners

    def subscribe(self) -> asyncio.Queue[Event]:
        queue: asyncio.Queue[Event] = asyncio.Queue()
        if self._config:
            queue.put_nowait(self._config)
        for run in self._runs.values():
            queue.put_nowait({"type": "run", "run": run})
        for event in self._history:
            queue.put_nowait(event)
        self._listeners.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[Event]) -> None:
        self._listeners.discard(queue)

    def _send(self, event: Event) -> None:
        if event["type"] == "config":
            self._config = event
        elif event["type"] == "run":
            pass  # The runs are kept in self._runs.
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
        run = await self.start_run(name, task)
        await self._run_tasks[run["id"]]
        return self._runs[run["id"]]["answer"]

    # Runs: one agent doing one task. The page shows them in the agents view.

    def runs(self) -> list[Event]:
        return list(self._runs.values())

    async def start_run(self, name: str, task: str) -> Event:
        """Start the agent in the background and return the run. It ends by itself."""
        run: Event = {
            "id": uuid.uuid4().hex,
            "name": name,
            "task": task,
            "status": "running",
            "answer": "",
            "steps": [],
            "started": datetime.now(UTC).isoformat(),
            "ended": None,
        }
        self._runs[run["id"]] = run
        self._send_run(run)
        job = asyncio.create_task(self._run(run))
        self._run_tasks[run["id"]] = job
        job.add_done_callback(lambda _: self._run_tasks.pop(run["id"], None))
        return run

    def _send_run(self, run: Event) -> None:
        self._send({"type": "run", "run": dict(run)})

    def _end_run(self, run: Event, status: str, answer: str) -> None:
        run.update(status=status, answer=answer, ended=datetime.now(UTC).isoformat())
        self._send_run(run)

    async def _run(self, run: Event) -> None:
        name = run["name"]
        definition = load_agents(self.cwd).get(name)
        if definition is None:
            self._end_run(
                run, "failed", f'There is no agent "{name}". Make app/agents/{name}.md first.'
            )
            return
        command = self.runtimes.get(definition.runtime)
        if command is None:
            known = ", ".join(sorted(self.runtimes))
            answer = f'Unknown agent "{definition.runtime}" in {name}.md. Use one of: {known}.'
            self._end_run(run, "failed", answer)
            return

        answer: list[str] = []
        steps: dict[str, Event] = {}

        def on_event(event: Event) -> None:
            # We keep the answer and the tool calls in the run.
            match event["type"]:
                case "text":
                    answer.append(event["text"])
                case "tool":
                    step = steps.setdefault(event["id"], {"title": "Tool", "status": "pending"})
                    step["title"] = event["title"] or step["title"]
                    step["status"] = event["status"] or step["status"]
                    run["steps"] = list(steps.values())
                    self._send_run(run)

        async def ask(title: str, options: list[PermissionOption]) -> str | None:
            return await self.ask_permission(f"{name}: {title}", options)

        agent = AcpAgent(command, self.cwd, definition.prompt, [], on_event, ask)
        try:
            async with agent.run():
                if definition.model:
                    await agent.set_model(definition.model)
                stop_reason = await agent.prompt(run["task"])
        except Exception as error:
            self._end_run(run, "failed", f"The agent {name} failed: {error}")
            return
        text = "".join(answer).strip()
        if stop_reason != "end_turn":
            text += f"\n\n(The agent stopped: {stop_reason})"
        self._end_run(run, "done", text)
