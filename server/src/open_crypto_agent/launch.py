"""Start and stop everything with pitchfork.

``mise run start <folder>`` and ``mise run stop`` call this module. It works
the same on Windows, macOS, and Linux.

``pitchfork.toml`` has the daemons that do not need the workspace: the
Omnigent server, the Omnigent host, and the web client. The app needs the
workspace, so this module starts it as a separate pitchfork daemon with the
folder on its command line.
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from open_crypto_agent.workspace import WorkspaceError, resolve_workspace

REPO_ROOT = Path(__file__).resolve().parents[3]

# The order matters: each one needs the one before it.
CONFIG_DAEMONS = ["omnigent", "omnigent-host", "web"]
APP_DAEMON = "app"
APP_READY_URL = "http://127.0.0.1:8000/openapi.json"


class LaunchError(Exception):
    """Something we cannot start or stop."""


def pitchfork() -> str:
    path = shutil.which("pitchfork")
    if path is None:
        msg = "pitchfork is not installed. Run `mise install` first"
        raise LaunchError(msg)
    return path


def start_commands(pitchfork_bin: str, workspace: Path) -> list[list[str]]:
    """Return the pitchfork commands that start everything, in order."""
    app_command = [
        sys.executable,
        "-m",
        "open_crypto_agent",
        "--workspace",
        str(workspace),
    ]
    return [
        [pitchfork_bin, "start", *CONFIG_DAEMONS],
        [
            pitchfork_bin,
            "run",
            APP_DAEMON,
            "--force",
            "--http",
            APP_READY_URL,
            "--",
            *app_command,
        ],
    ]


def stop_commands(pitchfork_bin: str) -> list[list[str]]:
    """Return the pitchfork command that stops everything."""
    return [[pitchfork_bin, "stop", APP_DAEMON, *reversed(CONFIG_DAEMONS)]]


def run(commands: list[list[str]]) -> None:
    for command in commands:
        result = subprocess.run(command, cwd=REPO_ROOT, check=False)  # noqa: S603
        if result.returncode != 0:
            msg = f"command failed: {' '.join(command)}"
            raise LaunchError(msg)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m open_crypto_agent.launch")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("start", help="Start everything.")
    start.add_argument("workspace", help="The folder where all agents work.")
    commands.add_parser("stop", help="Stop everything.")
    args = parser.parse_args(argv)
    try:
        if args.command == "start":
            workspace = resolve_workspace(args.workspace)
            run(start_commands(pitchfork(), workspace))
            print(f"Workspace: {workspace}")  # noqa: T201
            print("Open http://localhost:5173")  # noqa: T201
        else:
            run(stop_commands(pitchfork()))
    except (WorkspaceError, LaunchError) as error:
        print(f"error: {error}", file=sys.stderr)  # noqa: T201
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
