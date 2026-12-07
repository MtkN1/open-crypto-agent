"""Command line: start the server with the agent you choose."""

import argparse
import shlex
from pathlib import Path

import uvicorn

from oca_server.acp_agent import RUNTIMES
from oca_server.app import create_app


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="oca-server", description="Start Open Crypto Agent and talk to the coordinator."
    )
    parser.add_argument("--agent", choices=sorted(RUNTIMES), default="claude")
    parser.add_argument(
        "--agent-command", help="Command that starts any ACP agent. This wins over --agent."
    )
    parser.add_argument(
        "--cwd", type=Path, default=Path.cwd(), help="Folder where the agent works."
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    command = shlex.split(args.agent_command) if args.agent_command else RUNTIMES[args.agent]
    # The agents reach the tools on this server. 0.0.0.0 is not an address to connect to.
    host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    app = create_app(command, args.cwd, mcp_url=f"http://{host}:{args.port}/mcp/")
    print(f"Open Crypto Agent: open http://{args.host}:{args.port} in your browser.")
    uvicorn.run(app, host=args.host, port=args.port)
