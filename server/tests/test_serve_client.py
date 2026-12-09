from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING

from fastapi import FastAPI
from fastapi.testclient import TestClient
from open_crypto_agent.app import serve_client

if TYPE_CHECKING:
    from pathlib import Path


def make_client(tmp_path: Path) -> TestClient:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>index</html>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("secret")
    app = FastAPI()

    @app.get("/api/ping")
    async def ping() -> dict[str, str]:
        return {"ok": "yes"}

    serve_client(app, dist)
    return TestClient(app)


def test_serves_index_at_root(tmp_path: Path) -> None:
    response = make_client(tmp_path).get("/")
    assert response.status_code == HTTPStatus.OK
    assert "index" in response.text


def test_serves_files(tmp_path: Path) -> None:
    response = make_client(tmp_path).get("/assets/app.js")
    assert response.text == "console.log(1)"


def test_client_routes_get_index(tmp_path: Path) -> None:
    response = make_client(tmp_path).get("/c/abc123")
    assert "index" in response.text


def test_api_routes_still_work(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    assert client.get("/api/ping").json() == {"ok": "yes"}
    assert client.get("/api/missing").status_code == HTTPStatus.NOT_FOUND


def test_does_not_serve_files_outside_dist(tmp_path: Path) -> None:
    response = make_client(tmp_path).get("/..%2Fsecret.txt")
    assert "secret" not in response.text
