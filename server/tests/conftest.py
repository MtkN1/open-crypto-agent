"""Fixtures for all tests."""

from typing import TYPE_CHECKING

import pytest
from fastapi.testclient import TestClient
from open_crypto_agent.agents import ROLES
from open_crypto_agent.app import AppConfig, create_app
from support.omnigent import OmnigentEmulator

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from fastapi import FastAPI

LOCAL = ("127.0.0.1", 50000)
"""A client address on this machine."""
REMOTE = ("192.0.2.10", 50000)
"""A client address on another machine."""
APP_URL = "http://127.0.0.1:8000"
"""The app's URL. The MCP server takes only requests for 127.0.0.1."""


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


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """Return an empty workspace folder."""
    folder = tmp_path / "workspace"
    folder.mkdir()
    return folder


@pytest.fixture
def make_app(
    tmp_path: Path, workspace: Path, omnigent: OmnigentEmulator
) -> Callable[..., FastAPI]:
    """Return a function that makes a new app on the emulator.

    The app keeps its secrets and bots in a temporary folder, never in the
    real config folder. Keyword arguments change the ``AppConfig``.
    """

    def make(**changes: object) -> FastAPI:
        options: dict[str, object] = {
            "workspace": workspace,
            "config_dir": tmp_path / "config",
            "omnigent": omnigent.transports(),
        }
        return create_app(AppConfig(**options | changes))  # ty: ignore[invalid-argument-type]

    return make


@pytest.fixture
def client(make_app: Callable[..., FastAPI]) -> Iterator[TestClient]:
    """Return a started app, called from this machine."""
    with TestClient(make_app(), base_url=APP_URL, client=LOCAL) as test_client:
        yield test_client
