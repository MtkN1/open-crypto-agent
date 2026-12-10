"""The schedule rules that the API, the MCP tools, and Agents share."""

import pytest
from open_crypto_agent.errors import AgentError
from open_crypto_agent.schedules import (
    Schedule,
    resolve_schedule,
    schedule_from_labels,
    schedule_labels,
)


def test_new_agents_get_the_default_of_their_role() -> None:
    assert resolve_schedule("worker") == Schedule(enabled=True, every=30)
    assert resolve_schedule("research") == Schedule(enabled=True, every=30)
    assert resolve_schedule("coordinator") == Schedule(enabled=False, every=30)
    assert resolve_schedule("coordinator", every=45) == Schedule(every=45)
    assert resolve_schedule("worker", enabled=False) == Schedule(enabled=False)


@pytest.mark.parametrize("every", [0, -1, 1441])
def test_minutes_out_of_range(every: int) -> None:
    with pytest.raises(AgentError, match="1 to 1440"):
        resolve_schedule("worker", every=every)
    with pytest.raises(AgentError, match="1 to 1440"):
        Schedule().with_changes(every=every)


def test_a_change_keeps_the_other_field() -> None:
    schedule = Schedule(enabled=True, every=10)
    assert schedule.with_changes(enabled=False) == Schedule(enabled=False, every=10)
    assert schedule.with_changes(every=5) == Schedule(enabled=True, every=5)
    assert schedule.with_changes() == schedule


def test_labels() -> None:
    schedule = Schedule(enabled=True, every=10)
    assert schedule_from_labels(schedule_labels(schedule)) == schedule
    labels = {"oca.schedule": "on", "oca.schedule.every": "soon"}
    assert schedule_from_labels(labels) == Schedule(enabled=True, every=30)
    assert schedule_from_labels({"oca.schedule.every": "99999"}) == Schedule()
