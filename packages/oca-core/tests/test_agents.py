from pathlib import Path

import pytest
from oca_core.agents import AgentDefinition, delete_agent, load_agents, parse, save_agent


def test_parse_with_header() -> None:
    agent = parse("scout", "---\nagent: codex\nmodel: gpt-5.5\n---\nLook for ideas.\n")
    assert agent.runtime == "codex"
    assert agent.model == "gpt-5.5"
    assert agent.prompt == "Look for ideas."


def test_parse_without_header() -> None:
    agent = parse("scout", "Look for ideas.")
    assert agent.runtime == "claude"
    assert agent.model is None
    assert agent.prompt == "Look for ideas."


def test_load_agents(tmp_path: Path) -> None:
    assert load_agents(tmp_path) == {}
    folder = tmp_path / "app" / "agents"
    folder.mkdir(parents=True)
    (folder / "scout.md").write_text("Look for ideas.")
    (folder / "notes.txt").write_text("not an agent")
    assert list(load_agents(tmp_path)) == ["scout"]


def test_save_and_delete(tmp_path: Path) -> None:
    agent = AgentDefinition(name="scout", runtime="codex", prompt="Look for ideas.", model="big")
    save_agent(tmp_path, agent)
    assert load_agents(tmp_path) == {"scout": agent}
    assert delete_agent(tmp_path, "scout")
    assert not delete_agent(tmp_path, "scout")
    assert load_agents(tmp_path) == {}


def test_bad_names(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        save_agent(tmp_path, AgentDefinition(name="../x", runtime="claude", prompt=""))
    assert not delete_agent(tmp_path, "../x")
