from __future__ import annotations

import dataclasses

import pytest
from open_crypto_agent.agents import AgentError, AgentInfo, Schedule
from open_crypto_agent.scheduler import Scheduler, wake_message

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def agent(agent_id: str, **changes: object) -> AgentInfo:
    base = AgentInfo(
        id=agent_id,
        role="worker",
        name=agent_id,
        harness="claude-native",
        model=None,
        status="idle",
        created_at=1,
        schedule=Schedule(enabled=True, every=30),
    )
    return dataclasses.replace(base, **changes)  # type: ignore[arg-type]


class Agents:
    def __init__(self, *agents: AgentInfo) -> None:
        self.agents = {a.id: a for a in agents}
        self.sent: list[tuple[str, str]] = []
        self.fail = False

    async def list_all(self, role: str | None = None) -> list[AgentInfo]:
        assert role is None
        return list(self.agents.values())

    async def send(self, agent_id: str, text: str) -> str:
        if self.fail:
            msg = "Omnigent said no"
            raise AgentError(msg)
        self.sent.append((agent_id, text))
        return "i1"

    def update(self, agent_id: str, **changes: object) -> None:
        self.agents[agent_id] = dataclasses.replace(self.agents[agent_id], **changes)  # type: ignore[arg-type]


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now

    def minutes(self, count: float) -> None:
        self.now += count * 60


def make(*agents: AgentInfo) -> tuple[Scheduler, Agents, Clock]:
    fake = Agents(*agents)
    clock = Clock()
    return Scheduler(lambda: fake, clock=clock), fake, clock


async def test_wakes_an_agent_every_interval() -> None:
    scheduler, fake, clock = make(agent("w1"))
    # The first run comes one interval after the schedule is first seen.
    assert await scheduler.tick() == []
    clock.minutes(29)
    assert await scheduler.tick() == []
    clock.minutes(1)
    assert await scheduler.tick() == ["w1"]
    assert await scheduler.tick() == []
    clock.minutes(30)
    assert await scheduler.tick() == ["w1"]
    assert [agent_id for agent_id, _ in fake.sent] == ["w1", "w1"]
    assert "[Scheduled run]" in fake.sent[0][1]
    assert "Your agent id is w1." in fake.sent[0][1]


async def test_skips_a_busy_agent() -> None:
    scheduler, fake, clock = make(agent("w1", status="running"))
    await scheduler.tick()
    clock.minutes(30)
    assert await scheduler.tick() == []
    # The skipped run counts: the next one is a full interval later.
    fake.update("w1", status="idle")
    clock.minutes(29)
    assert await scheduler.tick() == []
    clock.minutes(1)
    assert await scheduler.tick() == ["w1"]


@pytest.mark.parametrize("status", ["running", "waiting", "starting"])
async def test_busy_statuses(status: str) -> None:
    scheduler, fake, clock = make(agent("w1", status=status))
    await scheduler.tick()
    clock.minutes(30)
    assert await scheduler.tick() == []
    assert fake.sent == []


async def test_wakes_a_failed_agent() -> None:
    scheduler, _fake, clock = make(agent("w1", status="failed"))
    await scheduler.tick()
    clock.minutes(30)
    assert await scheduler.tick() == ["w1"]


async def test_off_and_on_again() -> None:
    scheduler, fake, clock = make(agent("w1"), agent("w2", schedule=Schedule()))
    await scheduler.tick()
    clock.minutes(20)
    fake.update("w1", schedule=Schedule(enabled=False))
    await scheduler.tick()
    fake.update("w1", schedule=Schedule(enabled=True, every=30))
    clock.minutes(10)
    # Turned on again: it waits a full interval from now.
    assert await scheduler.tick() == []
    clock.minutes(30)
    assert await scheduler.tick() == ["w1"]
    assert all(agent_id == "w1" for agent_id, _ in fake.sent)


async def test_a_new_interval_counts_from_the_last_run() -> None:
    scheduler, fake, clock = make(agent("w1"))
    await scheduler.tick()
    clock.minutes(10)
    fake.update("w1", schedule=Schedule(enabled=True, every=10))
    assert await scheduler.tick() == ["w1"]
    assert scheduler.next_run("w1", 10) == clock.now + 600


async def test_a_failed_send_does_not_stop_the_others() -> None:
    scheduler, fake, clock = make(agent("w1"))
    await scheduler.tick()
    clock.minutes(30)
    fake.fail = True
    assert await scheduler.tick() == []


def test_wake_message_says_the_interval() -> None:
    text = wake_message(agent("w1", schedule=Schedule(enabled=True, every=1)), 0)
    assert "every 1 minute," in text
    assert '"Scheduled runs"' in text
