"""Start and stop everything with pitchfork.

``mise run start``, ``mise run dev``, and ``mise run stop`` call this
module. It works the same on Windows, macOS, and Linux.

``pitchfork.toml`` has the Omnigent server and the Omnigent host. This
module starts two more daemons with ``pitchfork run``, because their command
lines depend on the options: the app (``app``, with the workspace) and, for
``dev``, the Vite dev server (``web``, with the host).
"""

import shutil
import subprocess
import sys
from pathlib import Path
from typing import Annotated

import typer

from open_crypto_agent.workspace import WorkspaceError, resolve_workspace

REPO_ROOT = Path(__file__).resolve().parents[3]

# The order matters: each one needs the one before it.
OMNIGENT_DAEMONS = ["omnigent", "omnigent-host"]
WEB_DAEMON = "web"
APP_DAEMON = "app"
APP_PORT = 8000
DEFAULT_HOST = "127.0.0.1"
WEB_PORT = 5173


class LaunchError(Exception):
    """Something we cannot start or stop."""


def pitchfork() -> str:
    return tool("pitchfork")


def ready_url(host: str, port: int, path: str = "/") -> str:
    """Return the URL that answers once a server listens on ``host``."""
    if host in {"0.0.0.0", "::"}:  # noqa: S104
        host = "127.0.0.1"
    if ":" in host:
        host = f"[{host}]"
    return f"http://{host}:{port}{path}"


def tool(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        msg = f"{name} is not installed. Run `mise install` first"
        raise LaunchError(msg)
    return path


def start_commands(
    pitchfork_bin: str,
    workspace: Path,
    *,
    host: str,
    node_bin: str | None = None,
) -> list[list[str]]:
    """Return the pitchfork commands that start everything, in order.

    Without ``node_bin``, the app serves the built web client and listens on
    ``host``. With ``node_bin`` (dev), the Vite dev server listens on
    ``host`` and the app stays on 127.0.0.1, because only Vite talks to it.
    """
    app_host = DEFAULT_HOST if node_bin else host
    app_command = [
        sys.executable,
        "-m",
        "open_crypto_agent",
        "--workspace",
        str(workspace),
        "--host",
        app_host,
        "--port",
        str(APP_PORT),
    ]
    commands = [
        [pitchfork_bin, "start", *OMNIGENT_DAEMONS],
        [
            pitchfork_bin,
            "run",
            APP_DAEMON,
            "--force",
            "--http",
            ready_url(app_host, APP_PORT, "/openapi.json"),
            "--",
            *app_command,
        ],
    ]
    if node_bin:
        # Run Vite with node directly, not through pnpm, so the daemon does
        # not depend on the PATH of the pitchfork supervisor.
        vite = REPO_ROOT / "node_modules" / "vite" / "bin" / "vite.js"
        web_command = [
            node_bin,
            str(vite),
            "--host",
            host,
            "--port",
            str(WEB_PORT),
            "--strictPort",
        ]
        commands.append(
            [
                pitchfork_bin,
                "run",
                WEB_DAEMON,
                "--force",
                "--http",
                ready_url(host, WEB_PORT),
                "--",
                *web_command,
            ]
        )
    return commands


def stop_commands(pitchfork_bin: str) -> list[list[str]]:
    """Return the pitchfork commands that stop everything, one daemon each."""
    daemons = [APP_DAEMON, WEB_DAEMON, *reversed(OMNIGENT_DAEMONS)]
    return [[pitchfork_bin, "stop", daemon] for daemon in daemons]


def run(commands: list[list[str]]) -> None:
    for command in commands:
        result = subprocess.run(command, cwd=REPO_ROOT, check=False)  # noqa: S603
        if result.returncode != 0:
            msg = f"command failed: {' '.join(command)}"
            raise LaunchError(msg)


cli = typer.Typer(
    help="Start and stop Open Crypto Agent.",
    add_completion=False,
    no_args_is_help=True,
)

WorkspaceArg = Annotated[str, typer.Argument(help="The folder where all agents work.")]
HostOption = Annotated[
    str,
    typer.Option(
        help="The address to listen on. Use 0.0.0.0 to open it to other "
        "machines. The app has no login, so do this only on a network you trust."
    ),
]


def _start(workspace: str, *, host: str, dev: bool) -> None:
    try:
        folder = resolve_workspace(workspace)
        node_bin = tool("node") if dev else None
        run(start_commands(pitchfork(), folder, host=host, node_bin=node_bin))
    except (WorkspaceError, LaunchError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    typer.echo(f"Workspace: {folder}")
    url = f"http://localhost:{WEB_PORT if dev else APP_PORT}"
    typer.echo(f"Open {url}")


@cli.command()
def start(workspace: WorkspaceArg, host: HostOption = DEFAULT_HOST) -> None:
    """Start everything. The app serves the built web client."""
    _start(workspace, host=host, dev=False)


@cli.command()
def dev(workspace: WorkspaceArg, host: HostOption = DEFAULT_HOST) -> None:
    """Start everything, with the Vite dev server for the web client."""
    _start(workspace, host=host, dev=True)


@cli.command()
def stop() -> None:
    """Stop everything.

    Daemons that are not running are skipped, so this works after both
    ``start`` and ``dev``.
    """
    try:
        bin_path = pitchfork()
    except LaunchError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    for command in stop_commands(bin_path):
        subprocess.run(command, cwd=REPO_ROOT, check=False)  # noqa: S603


if __name__ == "__main__":
    cli()
