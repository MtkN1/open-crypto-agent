"""Fixtures for all tests."""

from typing import TYPE_CHECKING

import pytest
from open_crypto_agent.agents import ROLES
from support.omnigent import OmnigentEmulator

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def omnigent() -> OmnigentEmulator:
    """Return an Omnigent server in memory, with an online host."""
    return OmnigentEmulator()


@pytest.fixture
def agents_dir(tmp_path: Path) -> Path:
    """Return a small ``agents/`` folder with the three roles."""
    folder = tmp_path / "agents"
    for role in ROLES:
        (folder / role).mkdir(parents=True)
        (folder / role / "config.yaml").write_text(f"spec_version: 1\nname: {role}\n")
        (folder / role / "AGENTS.md").write_text(f"You are the {role}.\n")
    (folder / "WORKSPACE.md").write_text("# The workspace\n")
    (folder / "OPERATIONS.md").write_text("# Operations\n")
    return folder
