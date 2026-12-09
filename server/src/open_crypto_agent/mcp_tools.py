"""MCP tools that let agents list, create, and talk to other agents.

The app serves these tools at ``/mcp/``. The app adds this server to the
coordinator and research agents when it installs them (see
:data:`MCP_ROLES`), so they can do what a person does with "New agent".
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

from mcp.server.fastmcp import FastMCP

from open_crypto_agent.agents import MCP_ROLES, AgentError, check_role

if TYPE_CHECKING:
    from collections.abc import Callable

    from open_crypto_agent.agents import AgentInfo, ChatMessage, Harness

__all__ = ["MCP_ROLES", "Limits", "build_mcp", "mcp_url"]

SERVER_NAME = "open-crypto-agent"
DEFAULT_MAX_WORKERS = 5
READ_LIMIT = 50

# The order to pick a harness in when the caller does not name one.
PREFERRED_HARNESSES = ("claude-native", "codex-native")


class AgentTools(Protocol):
    """What the tools need from the agents."""

    async def harnesses(self) -> list[Harness]: ...
    async def list_all(self, role: str | None = None) -> list[AgentInfo]: ...
    async def get(self, agent_id: str) -> AgentInfo: ...
    async def create(
        self,
        role: str,
        harness: str,
        model: str | None,
        name: str,
        effort: str | None = None,
    ) -> AgentInfo: ...
    async def messages(self, agent_id: str) -> list[ChatMessage]: ...
    async def send(self, agent_id: str, text: str) -> str: ...


@dataclass(frozen=True)
class Limits:
    """Limits on what agents can do through the tools.

    ``max_workers`` is the most workers there can be. It counts every
    worker, also the ones a person created. A person can still create more
    in the app.
    """

    max_workers: int = DEFAULT_MAX_WORKERS


def mcp_url(port: int) -> str:
    """Return the URL agents use to reach the tools of the app on ``port``.

    Agents run on this machine, so the URL is always ``127.0.0.1``, even
    when the app listens on ``0.0.0.0``.
    """
    return f"http://127.0.0.1:{port}/mcp/"


def _agent_row(agent: AgentInfo) -> dict[str, Any]:
    return {
        "id": agent.id,
        "role": agent.role,
        "name": agent.name,
        "harness": agent.harness,
        "status": agent.status,
    }


async def pick_harness(agents: AgentTools) -> str:
    """Pick a ready harness for a new agent when the caller names none."""
    ready = [h.id for h in await agents.harnesses() if h.status == "ready"]
    for harness in PREFERRED_HARNESSES:
        if harness in ready:
            return harness
    if not ready:
        msg = "no harness is ready on this machine"
        raise AgentError(msg)
    return ready[0]


async def check_can_create(agents: AgentTools, role: str, limits: Limits) -> None:
    """Raise :class:`AgentError` if an agent may not create an agent of ``role``.

    Only a person creates coordinators, and the number of workers has a limit.
    """
    check_role(role)
    if role == "coordinator":
        msg = "agents cannot create coordinators; only a person can"
        raise AgentError(msg)
    if role == "worker":
        workers = await agents.list_all("worker")
        if len(workers) >= limits.max_workers:
            msg = (
                f"there are already {len(workers)} workers, the limit is "
                f"{limits.max_workers}. Leave the idea as a seed for now."
            )
            raise AgentError(msg)


def build_mcp(get_agents: Callable[[], AgentTools], limits: Limits) -> FastMCP:
    """Build the MCP server.

    ``get_agents`` returns the agents when a tool runs, so the server can be
    built before the app connects to Omnigent.
    """
    mcp = FastMCP(
        SERVER_NAME,
        # One request, one answer. Agents do not need a long-lived session.
        stateless_http=True,
        json_response=True,
        # The app mounts this at /mcp, so the full path is /mcp/.
        streamable_http_path="/",
    )

    @mcp.tool()
    async def list_agents(role: str | None = None) -> list[dict[str, Any]]:
        """List the agents of Open Crypto Agent, newest first.

        role: "coordinator", "research", or "worker". Leave it out for all.
        Each agent has an id, role, name, harness, and status ("running",
        "idle", "failed", ...).
        """
        if role is not None:
            check_role(role)
        return [_agent_row(a) for a in await get_agents().list_all(role)]

    @mcp.tool()
    async def list_harnesses() -> list[dict[str, Any]]:
        """List the harnesses an agent can run on, and if each one is ready."""
        return [
            {"id": h.id, "label": h.label, "status": h.status}
            for h in await get_agents().harnesses()
        ]

    @mcp.tool()
    async def create_agent(  # noqa: PLR0913 - optional choices.
        *,
        role: str,
        name: str,
        message: str | None = None,
        harness: str | None = None,
        model: str | None = None,
        effort: str | None = None,
    ) -> dict[str, Any]:
        """Create a research agent or a worker, and maybe give it a first task.

        role: "research" or "worker".
        name: A short name. For a worker, use the name of the idea it owns,
          like "funding-rate-carry".
        message: The first message to the new agent. Put everything it
          needs in it, because it starts with an empty chat. For a worker,
          name the idea file it owns, like knowledge/ideas/<name>.md.
        harness: Leave it out to use a ready harness. See list_harnesses.
        model, effort: Leave them out for the harness default.

        There is a limit on the number of workers. When it is reached, this
        fails: leave the idea as a seed and try again later.
        """
        agents = get_agents()
        await check_can_create(agents, role, limits)
        chosen = harness or await pick_harness(agents)
        created = await agents.create(role, chosen, model, name, effort)
        if message:
            await agents.send(created.id, message)
        return _agent_row(created)

    @mcp.tool()
    async def send_to_agent(agent_id: str, text: str) -> str:
        """Send a message to an agent, like a person does in its chat.

        The agent answers in its own chat. Use read_agent to see the answer
        later. Do not wait for it.
        """
        await get_agents().send(agent_id, text)
        return "sent"

    @mcp.tool()
    async def read_agent(agent_id: str, last: int = 10) -> dict[str, Any]:
        """Read the status and the last messages of an agent's chat.

        last: How many messages, newest last. At most 50.
        """
        agents = get_agents()
        agent = await agents.get(agent_id)
        count = max(1, min(last, READ_LIMIT))
        messages = (await agents.messages(agent_id))[-count:]
        return _agent_row(agent) | {
            "messages": [{"role": m.role, "text": m.text} for m in messages],
        }

    return mcp
