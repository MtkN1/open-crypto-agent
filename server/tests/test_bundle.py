"""Agent bundles: what the app sends to Omnigent for each role and harness."""

from pathlib import Path

import pytest
from omnigent.spec import parse
from open_crypto_agent.agents import ROLES
from open_crypto_agent.bundle import bundle_agent
from open_crypto_agent.errors import AgentError
from support.omnigent import read_bundle

REPO_AGENTS_DIR = Path(__file__).resolve().parents[2] / "agents"


def test_bundle_sets_the_harness_and_name(agents_dir: Path) -> None:
    files = read_bundle(bundle_agent(agents_dir / "worker", "worker", "claude-native"))
    assert sorted(files) == ["AGENTS.md", "config.yaml"]
    assert files["config.yaml"] == (
        "spec_version: 1\nname: worker-claude-native\n\n"
        "executor:\n  type: omnigent\n  config:\n    harness: claude-native\n"
        "\nos_env:\n  type: caller_process\n  sandbox:\n    type: none\n"
    )
    assert files["AGENTS.md"] == "You are the worker.\n"


def test_bundle_adds_the_workspace_rules(agents_dir: Path) -> None:
    bundle = bundle_agent(
        agents_dir / "research",
        "research",
        "codex",
        rules=[agents_dir / "WORKSPACE.md"],
    )
    files = read_bundle(bundle)
    assert files["AGENTS.md"] == "You are the research.\n\n# The workspace\n"


def test_bundle_adds_the_mcp_server(agents_dir: Path) -> None:
    url = "http://127.0.0.1:8000/mcp/"
    files = read_bundle(
        bundle_agent(agents_dir / "research", "research", "codex", mcp_url=url)
    )
    assert files["config.yaml"].endswith(
        "    harness: codex\n"
        "\nos_env:\n  type: caller_process\n  sandbox:\n    type: none\n\n"
        "tools:\n  open_crypto_agent:\n    type: mcp\n"
        "    url: http://127.0.0.1:8000/mcp/\n"
    )
    (agents_dir / "research" / "config.yaml").write_text(
        "name: research\ntools:\n  x: {}\n"
    )
    with pytest.raises(AgentError, match="must not set tools"):
        bundle_agent(agents_dir / "research", "research", "codex", mcp_url=url)


def test_bundle_adds_the_operations_rules_after_the_workspace_rules(
    agents_dir: Path,
) -> None:
    bundle = bundle_agent(
        agents_dir / "worker",
        "worker",
        "codex",
        rules=[agents_dir / "WORKSPACE.md", agents_dir / "OPERATIONS.md"],
    )
    files = read_bundle(bundle)
    assert files["AGENTS.md"] == (
        "You are the worker.\n\n# The workspace\n\n# Operations\n"
    )


def test_bundle_puts_the_mcp_version_in_the_url(agents_dir: Path) -> None:
    url = "http://127.0.0.1:8000/mcp/"
    files = read_bundle(
        bundle_agent(
            agents_dir / "research",
            "research",
            "codex",
            mcp_url=url,
            mcp_version="abc123",
        )
    )
    assert files["config.yaml"].endswith(
        "    url: http://127.0.0.1:8000/mcp/?v=abc123\n"
    )


def test_bundle_rejects_an_os_env_in_config(tmp_path: Path) -> None:
    (tmp_path / "config.yaml").write_text(
        "name: coordinator\nos_env:\n  type: caller_process\n"
    )
    with pytest.raises(AgentError, match="os_env"):
        bundle_agent(tmp_path, "coordinator", "claude-sdk")


def test_bundle_parses_as_an_omnigent_spec_without_sandbox(
    tmp_path: Path, agents_dir: Path
) -> None:
    out = tmp_path / "bundle"
    out.mkdir()
    bundle = bundle_agent(
        agents_dir / "coordinator",
        "coordinator",
        "claude-native",
        mcp_url="http://127.0.0.1:8000/mcp/",
    )
    for name, text in read_bundle(bundle).items():
        (out / name).write_text(text)
    spec = parse(out)
    assert spec.os_env is not None
    assert spec.os_env.sandbox is not None
    assert spec.os_env.sandbox.type == "none"


def test_bundle_needs_the_role_name(tmp_path: Path) -> None:
    (tmp_path / "config.yaml").write_text("spec_version: 1\nname: other\n")
    with pytest.raises(AgentError, match="name: research"):
        bundle_agent(tmp_path, "research", "claude-sdk")


def test_bundle_needs_config(tmp_path: Path) -> None:
    with pytest.raises(AgentError):
        bundle_agent(tmp_path, "coordinator", "claude-sdk")


def test_bundle_rejects_an_executor_in_config(tmp_path: Path) -> None:
    (tmp_path / "config.yaml").write_text(
        "name: coordinator\nexecutor:\n  type: omnigent\n"
    )
    with pytest.raises(AgentError, match="executor"):
        bundle_agent(tmp_path, "coordinator", "claude-sdk")


@pytest.mark.parametrize("role", ROLES)
def test_repo_agents_have_no_harness(role: str) -> None:
    config = (REPO_AGENTS_DIR / role / "config.yaml").read_text()
    assert f"\nname: {role}\n" in config
    assert "\nexecutor:" not in config
    assert (REPO_AGENTS_DIR / role / "AGENTS.md").is_file()
