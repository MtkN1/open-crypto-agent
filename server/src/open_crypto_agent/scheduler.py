"""Scheduled runs: wake agents on their own, every few minutes.

Each agent has a :class:`~open_crypto_agent.agents.Schedule`, kept in its
Omnigent session labels. While the app runs, :class:`Scheduler` looks at
all agents every :data:`TICK` seconds. When an agent's time has come, it
sends the agent a short message (:func:`wake_message`), like a person
would. The agent then goes on with its work in the same chat, so it keeps
its context and the prompt cache.

If the agent is still busy at that time, the run is skipped. The next run
comes one interval later.

The app does not save when it last woke an agent. After the app starts,
the first run of each agent comes one interval later.
"""

import asyncio
import logging
import time
from datetime import datetime
from typing import TYPE_CHECKING, Protocol

from open_crypto_agent.agents import AgentError

if TYPE_CHECKING:
    from collections.abc import Callable

    from open_crypto_agent.agents import AgentInfo

log = logging.getLogger(__name__)

TICK = 15
"""Seconds between two looks at the schedules."""

WAKE_STATUSES = ("idle", "failed")
"""Statuses in which an agent gets its scheduled message.

``running`` (a turn is going on) and ``waiting`` (it waits for an answer)
are busy, so the run is skipped. So is any other status.
"""


class ScheduledAgents(Protocol):
    """What the scheduler needs from the agents."""

    async def list_all(self, role: str | None = None) -> list[AgentInfo]: ...
    async def send(self, agent_id: str, text: str) -> str: ...


def wake_message(agent: AgentInfo, now: float) -> str:
    """Return the message a scheduled run sends to ``agent``."""
    when = datetime.fromtimestamp(now).astimezone().strftime("%Y-%m-%d %H:%M %Z")
    every = agent.schedule.every
    unit = "minute" if every == 1 else "minutes"
    return (
        f"[Scheduled run] {when}. This message comes every {every} {unit}, "
        "while no person is watching. Go on with your work, as your "
        'instructions say under "Scheduled runs". '
        f"Your agent id is {agent.id}."
    )


class Scheduler:
    """Wake agents on their schedule.

    ``get_agents`` returns the agents when the scheduler runs, so the
    scheduler can be made before the app connects to Omnigent. ``clock``
    returns the time in seconds.
    """

    def __init__(
        self,
        get_agents: Callable[[], ScheduledAgents],
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._get_agents = get_agents
        self._clock = clock
        # Agent id -> when the last run was (or when the schedule was first
        # seen). The next run is one interval after this.
        self._last: dict[str, float] = {}

    def next_run(self, agent_id: str, every: int) -> float | None:
        """Return when ``agent_id`` runs next, if the scheduler knows it."""
        last = self._last.get(agent_id)
        return None if last is None else last + every * 60

    async def tick(self) -> list[str]:
        """Look at all schedules once. Return the ids of the agents woken."""
        now = self._clock()
        agents = self._get_agents()
        scheduled = [a for a in await agents.list_all() if a.schedule.enabled]
        # Forget agents that were deleted or turned off. When they are
        # turned on again, they wait one full interval.
        keep = {a.id for a in scheduled}
        self._last = {k: v for k, v in self._last.items() if k in keep}
        woken = []
        for agent in scheduled:
            last = self._last.setdefault(agent.id, now)
            if now < last + agent.schedule.every * 60:
                continue
            self._last[agent.id] = now
            if agent.status not in WAKE_STATUSES:
                log.info(
                    "scheduled run skipped: %s (%s) is %s",
                    agent.name,
                    agent.id,
                    agent.status,
                )
                continue
            try:
                await agents.send(agent.id, wake_message(agent, now))
            except AgentError as error:
                log.warning("scheduled run of %s failed: %s", agent.id, error)
                continue
            log.info("scheduled run: woke %s (%s)", agent.name, agent.id)
            woken.append(agent.id)
        return woken

    async def run(self) -> None:
        """Call :meth:`tick` every :data:`TICK` seconds, for ever."""
        while True:
            try:
                await self.tick()
            except Exception:
                # Omnigent may be down for a moment. Try again next tick.
                log.exception("scheduled runs: could not check the agents")
            await asyncio.sleep(TICK)
