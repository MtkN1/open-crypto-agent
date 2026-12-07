"""Agent definitions in the user's repository.

Each agent is one Markdown file: app/agents/<name>.md.
The text of the file is the agent's role (its system prompt).
At the top, the file can say which ACP agent runs it:

    ---
    agent: codex
    model: gpt-5.5
    ---
    You look for trading ideas in ...

Without "agent", the agent runs on "claude". Without "model", it uses the
default model of that agent.
"""

from dataclasses import dataclass
from pathlib import Path

AGENTS_DIR = Path("app") / "agents"
DEFAULT_RUNTIME = "claude"


@dataclass(frozen=True)
class AgentDefinition:
    name: str
    runtime: str
    prompt: str
    model: str | None = None


def parse(name: str, text: str) -> AgentDefinition:
    """Read one agent file."""
    header: dict[str, str] = {}
    lines = text.splitlines()
    if lines and lines[0].strip() == "---" and "---" in (line.strip() for line in lines[1:]):
        end = next(i for i, line in enumerate(lines[1:], 1) if line.strip() == "---")
        for line in lines[1:end]:
            key, _, value = line.partition(":")
            if value.strip():
                header[key.strip()] = value.strip()
        lines = lines[end + 1 :]
    return AgentDefinition(
        name=name,
        runtime=header.get("agent", DEFAULT_RUNTIME),
        prompt="\n".join(lines).strip(),
        model=header.get("model"),
    )


def load_agents(workspace: Path) -> dict[str, AgentDefinition]:
    """Read all agent files in the repository."""
    folder = workspace / AGENTS_DIR
    if not folder.is_dir():
        return {}
    return {path.stem: parse(path.stem, path.read_text()) for path in sorted(folder.glob("*.md"))}
