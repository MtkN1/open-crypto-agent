"""Schedules: when the app wakes an agent on its own.

All the rules about schedules are here: the default of each role, the
range of minutes, how a schedule is kept in session labels, and how a
change of only some fields keeps the rest. The REST API, the MCP tools,
and :class:`~open_crypto_agent.agents.Agents` all use these.
"""

from dataclasses import dataclass

from open_crypto_agent.errors import AgentError

SCHEDULE_LABEL_KEY = "oca.schedule"
"""``on`` or ``off``: whether the app wakes the agent on a schedule."""
EVERY_LABEL_KEY = "oca.schedule.every"
"""Minutes between two scheduled runs, like ``30``."""

DEFAULT_EVERY = 30
"""Minutes between two scheduled runs, when nobody picks a number."""
MIN_EVERY = 1
MAX_EVERY = 24 * 60

SCHEDULED_ROLES = ("research", "worker")
"""The roles whose new agents have the schedule on by default.

The coordinator talks with the person, so its schedule starts off.
"""

SCHEDULED_FILE = "SCHEDULED.md"
"""The steps of a scheduled run, in a role's folder, like ``agents/worker/``.

The scheduler adds them to each scheduled run message, not to the prompt,
so they do not count against the prompt size limit.
"""

SCHEDULED_PREFIX = "[Scheduled run]"
"""How a scheduled run message starts. The chat shows only its first part."""


def check_every(every: int) -> None:
    """Raise :class:`AgentError` if ``every`` minutes is out of range."""
    if not MIN_EVERY <= every <= MAX_EVERY:
        msg = f"every must be {MIN_EVERY} to {MAX_EVERY} minutes, not {every}"
        raise AgentError(msg)


@dataclass(frozen=True)
class Schedule:
    """When the app wakes an agent on its own.

    When ``enabled``, the app sends the agent a message every ``every``
    minutes, unless the agent is still busy. The app keeps the schedule in
    the agent's Omnigent session labels, so it stays when the app restarts.
    """

    enabled: bool = False
    every: int = DEFAULT_EVERY

    def with_changes(
        self, *, enabled: bool | None = None, every: int | None = None
    ) -> Schedule:
        """Return this schedule with the fields that are not ``None`` changed.

        Raise :class:`AgentError` if the minutes are out of range.
        """
        changed = Schedule(
            enabled=self.enabled if enabled is None else enabled,
            every=self.every if every is None else every,
        )
        check_every(changed.every)
        return changed


def default_schedule(role: str) -> Schedule:
    """Return the schedule a new agent of ``role`` gets."""
    return Schedule(enabled=role in SCHEDULED_ROLES)


def resolve_schedule(
    role: str, *, enabled: bool | None = None, every: int | None = None
) -> Schedule:
    """Return the schedule of a new agent of ``role``.

    ``None`` takes the default of the role. Raise :class:`AgentError` if
    the minutes are out of range, also for ``0``.
    """
    return default_schedule(role).with_changes(enabled=enabled, every=every)


def schedule_from_labels(labels: dict[str, str]) -> Schedule:
    """Read a schedule from session labels. No labels means off."""
    try:
        every = int(labels.get(EVERY_LABEL_KEY, DEFAULT_EVERY))
    except ValueError:
        every = DEFAULT_EVERY
    if not MIN_EVERY <= every <= MAX_EVERY:
        every = DEFAULT_EVERY
    return Schedule(enabled=labels.get(SCHEDULE_LABEL_KEY) == "on", every=every)


def schedule_labels(schedule: Schedule) -> dict[str, str]:
    """Return the session labels for ``schedule``."""
    return {
        SCHEDULE_LABEL_KEY: "on" if schedule.enabled else "off",
        EVERY_LABEL_KEY: str(schedule.every),
    }
