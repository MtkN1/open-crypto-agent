# open-crypto-agent
Crypto agent system — trading ideas in, live strategies out.

## Layout

```
pyproject.toml    The only Python project (uv, package `open_crypto_agent`)
uv.lock
server/           Python backend
  src/open_crypto_agent/
  tests/
```

A web client will live in `client/` later.
The root `pyproject.toml` points to `server/src`, so you run all uv
commands from the repository root.

## Develop the server

You need [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run ruff check
uv run ruff format
uv run ty check
uv run pytest
```

## Omnigent

The app talks to an [Omnigent](https://github.com/omnigent-ai/omnigent)
server through `omnigent-client`. Both `omnigent` and `omnigent-client`
are pinned to the same version, because Omnigent is still alpha.

The app does not start the Omnigent server. Start it on its own before you
run the app. For a quick local check:

```sh
uv run omnigent server   # listens on http://127.0.0.1:6767
```

## Run the app

The app has one endpoint, `POST /agent`. It speaks the
[AG-UI](https://docs.ag-ui.com/) protocol, so a chat UI such as
assistant-ui can talk to it. It sends the newest user message to an
Omnigent agent and streams the answer back as server-sent events.
For now it only streams text.

Set these environment variables:

- `OCA_AGENT` (required): the name of the Omnigent agent to use.
- `OCA_OMNIGENT_URL` (optional): the Omnigent server URL.
  The default is `http://127.0.0.1:6767`.

```sh
OCA_AGENT=<agent-name> uv run fastapi dev server/src/open_crypto_agent/app.py
```

The app keeps one Omnigent session for each AG-UI thread in memory, so a
restart forgets old conversations.
