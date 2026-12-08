# open-crypto-agent
Crypto agent system — trading ideas in, live strategies out.

## Layout

```
pyproject.toml    The only Python project (uv, package `open_crypto_agent`)
uv.lock
agents/main/      The main agent definition (Omnigent agent bundle)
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

The app is a chat bot. You talk with one **main agent** in one long
conversation.

1. Start Omnigent on this machine. This starts the Omnigent server and
   a host that runs agents:

   ```sh
   uv run omnigent start
   ```

2. Start the app:

   ```sh
   uv run fastapi dev server/src/open_crypto_agent/app.py
   ```

When the app starts, it:

- installs the agent in `agents/main/` on the Omnigent server as `main`.
  It does this on every start, so a change to `config.yaml` or
  `AGENTS.md` reaches the agent on its next turn.
- finds the session labeled `oca.role=main`, or creates it on an online
  host. The app always uses this one session.

You can change these with environment variables:

- `OCA_OMNIGENT_URL`: the Omnigent server. Default `http://127.0.0.1:6767`.
- `OCA_MAIN_AGENT_DIR`: the agent directory. Default `agents/main`.
- `OCA_WORKSPACE`: the working directory for the agent. Default: the
  repository root.

### API

| Method | Path | What it does |
| --- | --- | --- |
| `GET` | `/api/main/messages` | The chat history, oldest first |
| `POST` | `/api/main/messages` | Send `{"text": "..."}`. Returns `202` |
| `GET` | `/api/main/stream` | Live events (server-sent events) |

A message looks like
`{"id": "...", "role": "user", "text": "...", "created_at": 1796746784}`.
`role` is `user`, `assistant`, or `error`.

The stream sends these events:

- `text_delta`: `{"delta": "..."}`, a new piece of the answer.
- `message`: a saved message, in the same shape as above.
- `status`: `{"status": "running", "error": null}`. The status is
  `running`, `idle`, `failed`, and so on.

The stream does not replay old events. On reconnect, read
`/api/main/messages` again.
