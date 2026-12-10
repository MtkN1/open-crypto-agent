"""Routes for secrets, the environment, backups, and bots."""

from __future__ import annotations

import subprocess
from http import HTTPStatus
from typing import TYPE_CHECKING

import pytest
from fastapi.testclient import TestClient
from open_crypto_agent.app import app
from open_crypto_agent.bots import Bots
from open_crypto_agent.secrets_store import SecretStore

if TYPE_CHECKING:
    from pathlib import Path

LOCAL = ("127.0.0.1", 50000)
REMOTE = ("192.0.2.10", 50000)


class FakeAgents:
    """The routes here do not use the agents."""


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    folder = tmp_path / "ws"
    (folder / "strategies" / "carry").mkdir(parents=True)
    app.state.agents = FakeAgents()
    app.state.workspace = folder
    app.state.secrets = SecretStore(tmp_path / "config" / "secrets.json")
    app.state.bots = Bots(folder, tmp_path / "config" / "bots")
    app.state.last_backup = None
    return folder


BINANCE = {
    "kind": "exchange",
    "venue": "binance",
    "note": "Binance",
    "values": {"api_key": "k3y", "api_secret": "s3cret"},
}


@pytest.mark.usefixtures("workspace")
def test_secrets() -> None:
    client = TestClient(app, client=LOCAL)
    response = client.put("/api/secrets/binance-main", json=BINANCE)
    assert response.status_code == HTTPStatus.OK
    assert response.json()["fields"] == ["api_key", "api_secret"]
    assert "s3cret" not in response.text
    listed = client.get("/api/secrets")
    assert [(s["name"], s["kind"], s["venue"]) for s in listed.json()] == [
        ("binance-main", "exchange", "binance")
    ]
    assert "s3cret" not in listed.text
    values = client.get("/api/secrets/binance-main/values").json()
    assert values == {
        "name": "binance-main",
        "kind": "exchange",
        "venue": "binance",
        "values": {"api_key": "k3y", "api_secret": "s3cret"},
    }
    assert client.delete("/api/secrets/binance-main").status_code == (
        HTTPStatus.NO_CONTENT
    )
    missing = client.get("/api/secrets/binance-main/values")
    assert missing.status_code == HTTPStatus.NOT_FOUND


@pytest.mark.usefixtures("workspace")
def test_secret_kinds() -> None:
    kinds = TestClient(app, client=LOCAL).get("/api/secret-kinds").json()
    assert [k["id"] for k in kinds] == ["exchange", "exchange-passphrase", "wallet"]
    wallet = kinds[2]["fields"]
    assert wallet[1] == {"name": "address", "required": False, "secret": False}


@pytest.mark.usefixtures("workspace")
@pytest.mark.parametrize(
    "body",
    [
        {**BINANCE, "kind": "exchange-passphrase"},
        {**BINANCE, "kind": "nope"},
    ],
)
def test_bad_secret(body: dict[str, object]) -> None:
    client = TestClient(app, client=LOCAL)
    response = client.put("/api/secrets/binance-main", json=body)
    assert response.status_code == HTTPStatus.BAD_REQUEST


@pytest.mark.usefixtures("workspace")
def test_bad_secret_name() -> None:
    client = TestClient(app, client=LOCAL)
    response = client.put("/api/secrets/Bad_Name", json=BINANCE)
    assert response.status_code == HTTPStatus.BAD_REQUEST


@pytest.mark.usefixtures("workspace")
def test_secret_values_only_from_this_machine() -> None:
    TestClient(app, client=LOCAL).put("/api/secrets/a", json=BINANCE)
    remote = TestClient(app, client=REMOTE)
    assert remote.get("/api/secrets").status_code == HTTPStatus.OK
    response = remote.get("/api/secrets/a/values")
    assert response.status_code == HTTPStatus.FORBIDDEN


@pytest.mark.usefixtures("workspace")
@pytest.mark.parametrize("method", ["GET", "PUT", "POST", "DELETE"])
def test_unknown_api_route_is_not_found(method: str) -> None:
    response = TestClient(app, client=LOCAL).request(method, "/api/nope/x")
    assert response.status_code == HTTPStatus.NOT_FOUND
    assert "restart" in response.json()["detail"]


def test_environment(workspace: Path) -> None:
    body = TestClient(app, client=LOCAL).get("/api/environment").json()
    assert body["workspace"] == str(workspace)
    assert {t["name"] for t in body["tools"]} >= {"git", "gh", "aws", "gcloud"}
    assert body["git_remote"] is None
    assert body["last_backup"] is None


def test_backup_now(workspace: Path) -> None:
    subprocess.run(["git", "init", "-q", str(workspace)], check=True)  # noqa: S603, S607
    (workspace / "a.md").write_text("hi\n")
    client = TestClient(app, client=LOCAL)
    body = client.post("/api/backup").json()
    assert body["committed"] is True
    assert body["pushed"] is False
    last = client.get("/api/environment").json()["last_backup"]
    assert last == body


@pytest.mark.usefixtures("workspace")
def test_start_bot_only_from_this_machine() -> None:
    body = {"folder": "strategies/carry", "command": ["true"]}
    response = TestClient(app, client=REMOTE).put("/api/bots/carry", json=body)
    assert response.status_code == HTTPStatus.FORBIDDEN


@pytest.mark.usefixtures("workspace")
def test_unknown_bot() -> None:
    client = TestClient(app, client=LOCAL)
    assert client.get("/api/bots").json() == []
    response = client.get("/api/bots/none/logs")
    assert response.status_code == HTTPStatus.NOT_FOUND
    response = client.post("/api/bots/none/start")
    assert response.status_code == HTTPStatus.NOT_FOUND
