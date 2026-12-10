"""Errors about agents that the API and the MCP tools show to the caller."""


class AgentError(Exception):
    """Something the web client should show to the person."""


class NoAgentError(AgentError):
    """There is no agent with this id."""

    def __init__(self, agent_id: str) -> None:
        super().__init__(f"no agent with id {agent_id!r}")


class OmnigentUnavailableError(AgentError):
    """Omnigent did not answer, or failed on its side.

    The API answers ``502`` for this, not ``400``: the person did nothing
    wrong, but Omnigent may not be running.
    """

    def __init__(self, what: str, reason: str) -> None:
        super().__init__(
            f"Omnigent did not answer when the app tried to {what}: {reason}. "
            "Check that it runs (pitchfork logs omnigent)."
        )
