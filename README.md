# open-crypto-agent
Crypto agent system — trading ideas in, live strategies out.

## Layout

This repository is a monorepo for apps.

```
apps/
  api/    Python backend (uv project, package `open_crypto_agent`)
```

A web app will live in `apps/web/` later.

## Develop the API

You need [uv](https://docs.astral.sh/uv/).

```sh
cd apps/api
uv sync
uv run ruff check
uv run ruff format
uv run ty check
uv run pytest
```

