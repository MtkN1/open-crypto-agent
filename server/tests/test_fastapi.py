import fastapi
import fastapi_cli
import uvicorn


def test_fastapi_standard_import() -> None:
    assert fastapi.FastAPI.__name__ == "FastAPI"
    assert fastapi_cli.__name__ == "fastapi_cli"
    assert uvicorn.run.__name__ == "run"
