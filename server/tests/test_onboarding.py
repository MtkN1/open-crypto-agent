from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING, Any

from open_crypto_agent.agents import ROLES
from open_crypto_agent.app import AGENTS_DIR
from open_crypto_agent.bundle import MAX_PROMPT_BYTES, bundle_agent
from open_crypto_agent.onboarding import (
    GUIDE_FILE,
    ONBOARDING_PREFIX,
    clean_language,
    language_from_header,
    needs_onboarding,
    onboarding_message,
)
from support.omnigent import OmnigentEmulator, read_bundle

GUIDE = (AGENTS_DIR / "coordinator" / GUIDE_FILE).read_text()

if TYPE_CHECKING:
    from pathlib import Path

    from fastapi.testclient import TestClient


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


def test_message_has_the_language_and_the_steps() -> None:
    text = onboarding_message("ja-JP", GUIDE)
    assert text.startswith(ONBOARDING_PREFIX)
    assert "`ja-JP`" in text
    assert GUIDE.strip() in text
    assert "Secrets" in text


def test_prompts_fit_on_the_claude_command_line() -> None:
    # claude-native puts the prompt on the command line in tmux, which
    # refuses a command over about 16 KB. See MAX_PROMPT_BYTES.
    rules = [AGENTS_DIR / "WORKSPACE.md", AGENTS_DIR / "OPERATIONS.md"]
    for role in ROLES:
        bundle = bundle_agent(AGENTS_DIR / role, role, "claude-native", rules=rules)
        prompt = read_bundle(bundle)["AGENTS.md"]
        assert len(prompt.encode()) <= MAX_PROMPT_BYTES, role


def create(client: TestClient, role: str, **extra: object) -> dict[str, Any]:
    body = {"role": role, "harness": "claude-native", "name": "X", **extra}
    response = client.post("/api/agents", json=body)
    assert response.status_code == HTTPStatus.CREATED
    return response.json()


def test_new_coordinator_starts_onboarding(
    client: TestClient, omnigent: OmnigentEmulator
) -> None:
    agent = create(client, "coordinator", language="ja-JP")
    messages = client.get(f"/api/agents/{agent['id']}/messages").json()
    assert omnigent.sent_texts(agent["id"]) == [onboarding_message("ja-JP", GUIDE)]
    # The chat waits for the answer, and does not show the app's message.
    assert agent["status"] == "running"
    assert messages == []


def test_language_falls_back_to_header_then_english(
    client: TestClient, omnigent: OmnigentEmulator
) -> None:
    client.headers["Accept-Language"] = "de-DE,de;q=0.9"
    first = create(client, "coordinator", language="not a tag!")
    del client.headers["Accept-Language"]
    second = create(client, "coordinator")
    assert omnigent.sent_texts(first["id"]) == [onboarding_message("de-DE", GUIDE)]
    assert omnigent.sent_texts(second["id"]) == [onboarding_message("en", GUIDE)]


def test_no_onboarding_with_a_policy_or_for_other_roles(
    client: TestClient, omnigent: OmnigentEmulator, workspace: Path
) -> None:
    create(client, "research", language="ja")
    create(client, "worker", language="ja")
    (workspace / "knowledge").mkdir()
    (workspace / "knowledge" / "policy.md").write_text("# Policy\n")
    create(client, "coordinator", language="ja")
    assert omnigent.posted == []
