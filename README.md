# open-crypto-agent
Crypto agent system — trading ideas in, live strategies out.

## Layout

This repository is a monorepo for apps.

```
pyproject.toml    The only Python project (uv, package `open_crypto_agent`)
uv.lock
apps/
  api/
    src/open_crypto_agent/    Python backend code
    tests/
```

A web app will live in `apps/web/` later.
The root `pyproject.toml` points to `apps/api/src`, so you run all uv
commands from the repository root.

## Develop the API

You need [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run ruff check
uv run ruff format
uv run ty check
uv run pytest
```

