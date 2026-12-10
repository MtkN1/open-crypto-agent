"""The same tests on the Omnigent emulator and on a real Omnigent server.

When a test passes on the emulator but fails on the real server, the
emulator no longer answers like Omnigent, and the other tests that use it
may pass for the wrong reason.

The real server has no host, so these tests cover what works without one.
Sessions are created without a host, and their runner fails to start.
Harness status, model options, and creating an agent with ``Agents.create``
need a host, so only the emulator tests them (in ``test_agents.py``).
"""

import asyncio
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

import httpx
import pytest
from omnigent_client import OmnigentClient
from open_crypto_agent.agents import Agents
from open_crypto_agent.chat import StatusChanged
from open_crypto_agent.errors import AgentError, NoAgentError
from support.omnigent import RUNNER_FAILED, OmnigentEmulator, connect

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable, Iterator
    from contextlib import AbstractAsyncContextManager
    from pathlib import Path

type Connector = Callable[
    [], AbstractAsyncContextManager[tuple[Agents, OmnigentClient]]
]

pytestmark = pytest.mark.anyio

START_TIMEOUT = 30
WORKER = {"oca.role": "worker", "oca.harness": "claude-native"}


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="session")
def real_omnigent(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """Start a real Omnigent server once. Return its URL.

    It runs with its own home folder, so it never touches ``~/.omnigent``.
    """
    home = tmp_path_factory.mktemp("omnigent-home")
    port = _free_port()
    command = [
        sys.executable,
        "-P",
        "-m",
        "omnigent.cli",
        "server",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--database-uri",
        f"sqlite:///{home / 'chat.db'}",
        "--artifact-location",
        str(home / "artifacts"),
        "--no-open",
    ]
    log = (home / "server.log").open("w")
    process = subprocess.Popen(  # noqa: S603 - A fixed command.
        command,
        env=os.environ | {"HOME": str(home)},
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    url = f"http://127.0.0.1:{port}"
    end = time.monotonic() + START_TIMEOUT
    while True:
        try:
            if httpx.get(f"{url}/health").status_code == httpx.codes.OK:
                break
        except httpx.TransportError:
            pass
        if process.poll() is not None or time.monotonic() > end:
            process.kill()
            log.close()
            text = (home / "server.log").read_text()
            pytest.fail(f"the Omnigent server did not start:\n{text[-2000:]}")
        time.sleep(0.2)
    yield url
    process.send_signal(signal.SIGINT)
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
    log.close()


@pytest.fixture(
    params=["emulator", pytest.param("real", marks=pytest.mark.omnigent_server)]
)
def backend(request: pytest.FixtureRequest) -> str:
    return request.param


@pytest.fixture
def connector(
    backend: str, request: pytest.FixtureRequest, agents_dir: Path, tmp_path: Path
) -> object:
    """Return a function that opens ``Agents`` on the backend of the test."""

    @asynccontextmanager
    async def open_agents() -> AsyncGenerator[tuple[Agents, OmnigentClient]]:
        if backend == "emulator":
            agents, client = connect(
                OmnigentEmulator(), agents_dir, workspace=str(tmp_path)
            )
        else:
            url = request.getfixturevalue("real_omnigent")
            client = OmnigentClient(base_url=url)
            agents = Agents(
                client, base_url=url, agents_dir=agents_dir, workspace=str(tmp_path)
            )
        async with client:
            try:
                yield agents, client
            finally:
                await agents.aclose()

    return open_agents


async def new_session(
    agents: Agents,
    client: OmnigentClient,
    labels: dict[str, str],
    title: str = "W",
) -> str:
    """Create a session without a host, the way the app does with one."""
    agent_id = await agents.install("worker", "claude-native")
    session = await client.sessions.create_from_agent_id(
        agent_id, title=title, labels=labels, workspace=tempfile.gettempdir()
    )
    return session.id


async def wait_for_status(agents: Agents, agent_id: str, status: str) -> None:
    end = time.monotonic() + 15
    while (await agents.get(agent_id)).status != status:
        assert time.monotonic() < end, f"the agent never became {status}"
        await asyncio.sleep(0.1)


async def test_install_twice_gives_the_same_agent(connector: Connector) -> None:
    async with connector() as (agents, _client):
        first = await agents.install("worker", "claude-native")
        again = await agents.install("worker", "claude-native")
        other = await agents.install("research", "claude-native")
    assert first == again
    assert other != first


async def test_list_shows_only_our_sessions(connector: Connector) -> None:
    async with connector() as (agents, client):
        ours = await new_session(agents, client, WORKER | {"oca.schedule": "on"})
        foreign = await new_session(agents, client, {})
        listed = {a.id: a for a in await agents.list_all()}
    # The real server is shared by the tests, so it may list their agents too.
    assert foreign not in listed
    agent = listed[ours]
    assert agent.role == "worker"
    assert agent.harness == "claude-native"
    assert agent.schedule.enabled
    assert agent.status == "idle"


async def test_change_and_delete(connector: Connector) -> None:
    async with connector() as (agents, client):
        agent_id = await new_session(agents, client, WORKER)
        got = await agents.get(agent_id)
        assert (got.name, got.role, got.harness) == ("W", "worker", "claude-native")
        assert (await agents.rename(agent_id, "Renamed")).name == "Renamed"
        assert (await agents.set_model(agent_id, "claude-x")).model == "claude-x"
        assert (await agents.set_effort(agent_id, "high")).effort == "high"
        assert (await agents.set_effort(agent_id, None)).effort is None
        changed = await agents.set_schedule(agent_id, enabled=True, every=5)
        assert (changed.schedule.enabled, changed.schedule.every) == (True, 5)
        session = await client.sessions.get(agent_id, include_items=False)
        # Omnigent's own labels and the role stay.
        assert session.labels["oca.role"] == "worker"
        assert "omnigent.ui" in session.labels
        # The model change is silent: no note in the chat.
        assert await agents.messages(agent_id) == []
        await agents.delete(agent_id)
        with pytest.raises(NoAgentError):
            await agents.get(agent_id)


async def test_a_message_without_a_runner_fails(connector: Connector) -> None:
    async with connector() as (agents, client):
        agent_id = await new_session(agents, client, WORKER)
        item_id = await agents.send(agent_id, "hi")
        await wait_for_status(agents, agent_id, "failed")
        messages = await agents.messages(agent_id)
    assert [(m.role, m.text) for m in messages] == [
        ("user", "hi"),
        ("error", RUNNER_FAILED),
    ]
    assert messages[0].id == item_id


async def test_the_stream_says_the_turn_failed(connector: Connector) -> None:
    async with connector() as (agents, client):
        agent_id = await new_session(agents, client, WORKER)

        async def first_status() -> StatusChanged:
            async for event in agents.events(agent_id):
                if isinstance(event, StatusChanged):
                    return event
            pytest.fail("the stream ended without a status")

        task = asyncio.create_task(first_status())
        await asyncio.sleep(0.5)  # Let the stream open first.
        await agents.send(agent_id, "hi")
        status = await asyncio.wait_for(task, timeout=15)
    assert status == StatusChanged("failed", RUNNER_FAILED)


async def test_interrupt_and_unknown_ids(connector: Connector) -> None:
    async with connector() as (agents, client):
        agent_id = await new_session(agents, client, WORKER)
        await agents.interrupt(agent_id)
        assert (await agents.get(agent_id)).status == "idle"
        with pytest.raises(NoAgentError):
            await agents.get("0" * 32)
        with pytest.raises(NoAgentError):
            await agents.interrupt("0" * 32)


async def test_a_broken_bundle_is_refused(
    connector: Connector, agents_dir: Path
) -> None:
    (agents_dir / "worker" / "config.yaml").write_text(
        "spec_version: 1\nname: worker\nprompt: [\n"
    )
    async with connector() as (agents, _client):
        with pytest.raises(AgentError, match="could not install the worker agent: 400"):
            await agents.install("worker", "claude-native")
