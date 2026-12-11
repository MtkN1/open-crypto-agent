# client

The web client for Open Crypto Agent. It talks to the FastAPI app in
`server/` through `/api`.

## Stack

It follows the Omnigent web UI, but much smaller:

- [Vite](https://vite.dev/) and [React](https://react.dev/) with TypeScript
- [Tailwind CSS](https://tailwindcss.com/) v4
- [shadcn/ui](https://ui.shadcn.com/) (Radix) and its chat components:
  Message Scroller, Message, Bubble, Input Group, Dialog, Alert Dialog, Sheet, and Dropdown Menu
- [Streamdown](https://streamdown.ai/) to show Markdown answers while they stream
- [i18next](https://www.i18next.com/) and react-i18next for the app's text in several languages
- [LobeHub icons](https://github.com/lobehub/lobe-icons) (MIT) for harness logos

shadcn/ui copies component code into `client/src/components/ui/`. You own that code.
Add more components with `pnpm dlx shadcn@latest add <name>`.

## Develop

Run every `pnpm` command from the repository root, not from `client/`.
`package.json` and the config files (`vite.config.ts`, `tsconfig*.json`,
`eslint.config.js`, `components.json`) live in the root, like
`pyproject.toml` for `server/`. Vite uses `client/` as its root.

You need Node.js 22 or newer and pnpm (see `packageManager` in
`package.json`; `corepack enable` installs it).

Start Omnigent and the FastAPI app first (see the root `README.md`). Then:

```sh
pnpm install
pnpm dev        # http://localhost:5173
```

The Vite dev server sends `/api` to the FastAPI app on
`http://127.0.0.1:8000`, so start the app on that port.

Checks:

```sh
pnpm lint
pnpm format:check   # pnpm format fixes it
pnpm build          # type check and build into client/dist/
```

## Layout

```
client/src/
  App.tsx                                The layout, the agent list, /c/<id> URLs, shortcuts, tab title
  lib/api.ts                             Calls to the FastAPI app
  lib/harnesses.ts                       Harness names, logos, and order
  lib/hotkeys.ts                         Keyboard shortcuts (one list for the keys and the dialog)
  lib/i18n.ts                            The app's languages, and which one to use
  locales/                               The app's text, one file per language (see locales/README.md)
  lib/scheduled.ts                       Tells scheduled-run messages from a person's messages
  lib/status.ts                          Agent status words (working, waiting, failed)
  components/app-sidebar.tsx             The left pane: agents by role, rename, delete, language, theme. A sheet on phones
  components/chat-screen.tsx             Chat with an agent. Turned off until one exists
  components/chat-activity.tsx           Thinking and tool calls in the chat
  components/copy-button.tsx             A button that copies text
  components/create-agent-dialog.tsx     Pick a role, harness, model, and name, create an agent
  components/agent-dialogs.tsx           Rename and delete dialogs
  components/agent-status-icon.tsx       Spinner while an agent works (like the Omnigent web UI)
  components/shortcuts-dialog.tsx        The list of keyboard shortcuts (Ctrl+/)
  components/ui/                         shadcn/ui components
```
