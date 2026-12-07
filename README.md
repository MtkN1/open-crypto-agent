# open-crypto-agent
Crypto agent system — trading ideas in, live strategies out.

## Run

Install [mise](https://mise.jdx.dev/) first. It installs Node.js, pnpm, and uv for this repository.

```sh
mise install
uv sync
pnpm install
pnpm build
uv run oca-server --agent claude --cwd <your-folder>
```

Then open http://127.0.0.1:8000.

To work on the web page, keep `oca-server` running and run `pnpm dev` in another terminal.
