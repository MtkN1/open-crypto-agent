from pathlib import Path

from oca_core.agents import load_agents, parse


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
