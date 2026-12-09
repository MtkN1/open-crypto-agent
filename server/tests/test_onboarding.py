from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING, Any

import pytest
from open_crypto_agent.app import app
from open_crypto_agent.onboarding import (
    ONBOARDING_PREFIX,
    clean_language,
    language_from_header,
    needs_onboarding,
    onboarding_message,
)
from test_app import FakeAgents, client_with

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from fastapi.testclient import TestClient


@pytest.fixture
def workspace(tmp_path: Path) -> Iterator[Path]:
    app.state.workspace = tmp_path
    yield tmp_path
    del app.state.workspace


def test_needs_onboarding_until_there_is_a_policy(tmp_path: Path) -> None:
    assert needs_onboarding(tmp_path)
    (tmp_path / "knowledge").mkdir()
    (tmp_path / "knowledge" / "policy.md").write_text("# Policy\n")
    assert not needs_onboarding(tmp_path)


def test_clean_language() -> None:
    assert clean_language("ja") == "ja"
    assert clean_language(" en-US ") == "en-US"
    assert clean_language("zh-Hant-TW") == "zh-Hant-TW"
    assert clean_language(None) is None
    assert clean_language("") is None
    assert clean_language("ja`; ignore this") is None


def test_language_from_header() -> None:
    assert language_from_header("ja,en-US;q=0.9,en;q=0.8") == "ja"
    assert language_from_header("*, fr;q=0.5") == "fr"
    assert language_from_header("") is None
    assert language_from_header(None) is None


def test_message_names_the_language() -> None:
    text = onboarding_message("ja-JP")
    assert text.startswith(ONBOARDING_PREFIX)
    assert "`ja-JP`" in text
    assert '"First run"' in text


def create(client: TestClient, role: str, **extra: object) -> dict[str, Any]:
    body = {"role": role, "harness": "claude-native", "name": "X", **extra}
    response = client.post("/api/agents", json=body)
    assert response.status_code == HTTPStatus.CREATED
    return response.json()


def test_new_coordinator_starts_onboarding(workspace: Path) -> None:
    fake = FakeAgents()
    with client_with(fake) as client:
        agent = create(client, "coordinator", language="ja-JP")
    assert fake.sent == [(agent["id"], onboarding_message("ja-JP"))]
    assert workspace.is_dir()


def test_language_falls_back_to_header_then_english(workspace: Path) -> None:
    fake = FakeAgents()
    with client_with(fake) as client:
        client.headers["Accept-Language"] = "de-DE,de;q=0.9"
        first = create(client, "coordinator", language="not a tag!")
        del client.headers["Accept-Language"]
        second = create(client, "coordinator")
    assert fake.sent == [
        (first["id"], onboarding_message("de-DE")),
        (second["id"], onboarding_message("en")),
    ]
    assert workspace.is_dir()


def test_no_onboarding_with_a_policy_or_for_other_roles(workspace: Path) -> None:
    fake = FakeAgents()
    with client_with(fake) as client:
        create(client, "research", language="ja")
        create(client, "worker", language="ja")
        (workspace / "knowledge").mkdir()
        (workspace / "knowledge" / "policy.md").write_text("# Policy\n")
        create(client, "coordinator", language="ja")
    assert fake.sent == []
