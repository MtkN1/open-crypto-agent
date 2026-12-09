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

## Run the app

### The workspace

The **workspace** is the folder where all agents do their work. Keep it
apart from this repository, for example `~/crypto-agent`. You give the
workspace each time you start the app. The app never creates it: if the
folder does not exist, the app stops with an error.

### What you need

- [Git](https://git-scm.com/downloads)
- [mise](https://mise.jdx.dev/getting-started.html). It installs the other
  tools (uv, Node.js, pnpm, and [pitchfork](https://pitchfork.jdx.dev/)).
- On Linux only: [bubblewrap](https://github.com/containers/bubblewrap)
  (`bwrap`). The Claude Code harness (`claude-native`) needs it for the
  Omnigent sandbox. Without it, the harness fails before Claude starts.
  Install it with your package manager, for example
  `sudo apt install bubblewrap` or `sudo dnf install bubblewrap`.

### Start and stop with mise

```sh
git clone https://github.com/MtkN1/open-crypto-agent
cd open-crypto-agent
mise trust
mise install
mkdir ~/crypto-agent            # once; skip if the folder already exists
mise run start ~/crypto-agent   # start everything
```

Then open http://localhost:5173.

```sh
mise run stop                   # stop everything
pitchfork status app            # is the app running?
pitchfork logs app              # app logs (also: omnigent, omnigent-host, web)
```

`mise run start` installs the Python and Node.js packages, then starts four
pitchfork daemons:

| Daemon | What it runs |
| --- | --- |
| `omnigent` | The Omnigent server on http://127.0.0.1:6767 |
| `omnigent-host` | The Omnigent host that runs the agents |
| `web` | The web client on http://localhost:5173 (Vite) |
| `app` | The app on http://127.0.0.1:8000, with your workspace |

The first three are in `pitchfork.toml`. The app needs the workspace, so
`mise run start` starts it with `pitchfork run`
(see `server/src/open_crypto_agent/launch.py`).

If you already started Omnigent with `omnigent start`, run
`uv run omnigent stop` first. Otherwise port 6767 is already in use.

### Start by hand (without mise)

Install [uv](https://docs.astral.sh/uv/), [Node.js](https://nodejs.org/) 22,
and [pnpm](https://pnpm.io/installation). Then, in the repository root:

```sh
uv sync
pnpm install
```

Start each part in its own terminal:

```sh
uv run omnigent start                                    # Omnigent server and host
uv run python -m open_crypto_agent --workspace ~/crypto-agent   # the app
pnpm dev                                                 # the web client
```

### Notes for each platform

- **Windows:** pitchfork runs daemons with `cmd`. Some Omnigent harnesses
  do not work on Windows.
- **macOS:** Nothing extra.
- **Linux:** Install bubblewrap (see above).

### How the app works

The app does not create anything when it starts. The web client:

1. lists the coordinators (`GET /api/coordinators`). With none, the chat
   screen still shows, but the input is turned off and a "New coordinator"
   button is shown.
2. on "New coordinator", shows the harnesses (`GET /api/harnesses`) and
   their models (`GET /api/harnesses/{harness}/models`), and lets the
   person pick a harness, a model, and a name.
3. creates the coordinator with `POST /api/coordinators`.
4. then chats with it. The URL has the coordinator id (`/c/<id>`).

When you create a coordinator, the app installs `agents/coordinator/` on
the Omnigent server as `coordinator-<harness>` (for example
`coordinator-claude-native`), with the harness added to `config.yaml`.
Each harness needs its own agent, because a session follows the latest
version of its agent. Then the app creates a session labeled
`oca.role=coordinator` and `oca.harness=<harness>` on an online host. You
can rename it and change the model later. You cannot change the harness
of a session. Deleting a coordinator deletes its Omnigent session for good.

Each coordinator session gets the workspace as its working directory. The
session keeps the folder it got when you created it.

### API

| Method | Path | What it does |
| --- | --- | --- |
| `GET` | `/api/harnesses` | Harnesses you can pick, with their status on the host |
| `GET` | `/api/harnesses/{harness}/models` | Models for a harness. Empty if the harness cannot list them |
| `GET` | `/api/coordinators` | All coordinators, newest first. `model` is always `null` here |
| `POST` | `/api/coordinators` | Create one: `{"harness": "...", "name": "...", "model": "..."}`. `model` is optional |
| `GET` | `/api/coordinators/{id}` | One coordinator, with its model |
| `PATCH` | `/api/coordinators/{id}` | Rename or change the model: `{"name": "..."}`, `{"model": "..."}`, or both. `"model": null` uses the harness default |
| `DELETE` | `/api/coordinators/{id}` | Delete it and its chat for good. Returns `204` |
| `GET` | `/api/coordinators/{id}/messages` | The chat history, oldest first |
| `POST` | `/api/coordinators/{id}/messages` | Send `{"text": "..."}`. Returns `202` |
| `GET` | `/api/coordinators/{id}/stream` | Live events (server-sent events) |

An unknown `id` returns `404`.

The harness list is the harnesses of the Omnigent server's built-in
agents, the same list the Omnigent web UI shows. `status` is `ready`,
`needs-auth`, `binary-missing`, or `unavailable`. `label` is the name
Omnigent gives the harness, or `null`.

The coordinator looks like
`{"id": "...", "name": "Claude Code coordinator", "harness": "claude-native", "model": "claude-opus-5-5", "status": "idle", "created_at": 1796746784}`.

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
`/api/coordinators/{id}/messages` again.
