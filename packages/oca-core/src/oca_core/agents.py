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

import re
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


# Names are used as file names, so we keep them simple.
NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def to_text(agent: AgentDefinition) -> str:
    """Write one agent file. parse() reads it back."""
    header = [f"agent: {agent.runtime}"]
    if agent.model:
        header.append(f"model: {agent.model}")
    return "---\n" + "\n".join(header) + "\n---\n" + agent.prompt.strip() + "\n"


def save_agent(workspace: Path, agent: AgentDefinition) -> None:
    if not NAME_PATTERN.match(agent.name):
        raise ValueError("Use only small letters, numbers, - and _ in the name.")
    folder = workspace / AGENTS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{agent.name}.md").write_text(to_text(agent))


def delete_agent(workspace: Path, name: str) -> bool:
    """Delete the agent file. Return False if there is no such agent."""
    path = workspace / AGENTS_DIR / f"{name}.md"
    if not NAME_PATTERN.match(name) or not path.is_file():
        return False
    path.unlink()
    return True
