# open-crypto-agent
Crypto agent system — trading ideas in, live strategies out.

## Layout

```
pyproject.toml    The only Python project (uv, package `open_crypto_agent`)
uv.lock
package.json      The only Node.js project (pnpm, code in `client/`)
pnpm-lock.yaml
agents/coordinator/  The coordinator agent definition (Omnigent agent bundle)
client/           Web client (Vite, React, shadcn/ui, pnpm). See client/README.md
server/           Python backend
  src/open_crypto_agent/
  tests/
```

The root `pyproject.toml` points to `server/src`, so you run all uv
commands from the repository root. In the same way, the root `package.json`
and `vite.config.ts` point to `client/`, so you run all pnpm commands from
the repository root too.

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

The app is a chat bot. You create one **coordinator** agent, then talk with
it in one long conversation.

1. Start Omnigent on this machine. This starts the Omnigent server and
   a host that runs agents:

   ```sh
   uv run omnigent start
   ```

   On Linux, the Claude Code harness (`claude-native`) also needs
   [bubblewrap](https://github.com/containers/bubblewrap) (`bwrap`) for
   the Omnigent sandbox. Without it, the harness fails before Claude
   starts. Install it with your package manager, for example
   `sudo apt install bubblewrap`.

2. Start the app:

   ```sh
   uv run fastapi dev server/src/open_crypto_agent/app.py
   ```

3. Start the web client and open http://localhost:5173:

   ```sh
   pnpm install
   pnpm dev
   ```

The app does not create anything when it starts. The web client:

1. asks `GET /api/coordinator`. A `404` means there is no coordinator yet.
   The chat screen still shows, but the input is turned off and a
   "Create coordinator" button is shown.
2. on that button, shows the harnesses (`GET /api/harnesses`) and their models
   (`GET /api/harnesses/{harness}/models`), and lets the person pick.
3. creates the coordinator with `POST /api/coordinator`.
4. then chats with it.

When you create the coordinator, the app installs `agents/coordinator/`
on the Omnigent server as `coordinator`, with the harness you picked
added to `config.yaml`. Then it creates one session labeled
`oca.role=coordinator` on an online host. You can change the model later.
You cannot change the harness of a session.

You can change these with environment variables:

- `OCA_OMNIGENT_URL`: the Omnigent server. Default `http://127.0.0.1:6767`.
- `OCA_COORDINATOR_AGENT_DIR`: the agent directory. Default
  `agents/coordinator`.
- `OCA_WORKSPACE`: the working directory for the agent. Default: the
  repository root.

### API

| Method | Path | What it does |
| --- | --- | --- |
| `GET` | `/api/harnesses` | Harnesses you can pick, with their status on the host |
| `GET` | `/api/harnesses/{harness}/models` | Models for a harness. Empty if the harness cannot list them |
| `GET` | `/api/coordinator` | The coordinator. `404` if it does not exist yet |
| `POST` | `/api/coordinator` | Create it: `{"harness": "...", "model": "..."}`. `model` is optional. `409` if it exists |
| `PATCH` | `/api/coordinator` | Change the model: `{"model": "..."}`. `null` uses the harness default |
| `GET` | `/api/coordinator/messages` | The chat history, oldest first |
| `POST` | `/api/coordinator/messages` | Send `{"text": "..."}`. Returns `202` |
| `GET` | `/api/coordinator/stream` | Live events (server-sent events) |

The harness list is the harnesses of the Omnigent server's built-in
agents, the same list the Omnigent web UI shows. `status` is `ready`,
`needs-auth`, `binary-missing`, or `unavailable`.

The coordinator looks like
`{"session_id": "...", "harness": "claude-native", "model": "claude-opus-5-5", "status": "idle"}`.

A message looks like
`{"id": "...", "role": "user", "text": "...", "created_at": 1796746784}`.
`role` is `user`, `assistant`, or `error`.

The stream sends these events:

- `text_delta`: `{"delta": "..."}`, a new piece of the answer.
- `message`: a saved message, in the same shape as above.
- `status`: `{"status": "running", "error": null}`. The status is
  `running`, `idle`, `failed`, and so on.

Lines that start with `:` are comments. The app sends one when the stream
opens and then keepalive comments, so proxies do not hold or close it.

The stream does not replay old events. On reconnect, read
`/api/coordinator/messages` again.
