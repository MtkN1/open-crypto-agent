"""Run the app: ``python -m open_crypto_agent --workspace <folder>``."""

import argparse
import sys

import uvicorn

from open_crypto_agent.app import app
from open_crypto_agent.workspace import WorkspaceError, resolve_workspace

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m open_crypto_agent",
        description="Run the Open Crypto Agent app.",
    )
    parser.add_argument(
        "--workspace",
        required=True,
        help="The folder where all agents work. It must already exist.",
    )
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        workspace = resolve_workspace(args.workspace)
    except WorkspaceError as error:
        print(f"error: {error}", file=sys.stderr)  # noqa: T201
        return 1
    app.state.workspace = workspace
    uvicorn.run(app, host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
