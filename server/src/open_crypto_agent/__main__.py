"""Run the app: ``python -m open_crypto_agent --workspace <folder>``."""

from typing import Annotated

import typer
import uvicorn

from open_crypto_agent.app import CLIENT_DIST, AppConfig, create_app
from open_crypto_agent.mcp_tools import DEFAULT_MAX_WORKERS
from open_crypto_agent.settings import DEFAULT_HOST, DEFAULT_PORT
from open_crypto_agent.workspace import WorkspaceError, resolve_workspace

cli = typer.Typer(add_completion=False)


@cli.command()
def main(
    workspace: Annotated[
        str,
        typer.Option(help="The folder where all agents work. It must already exist."),
    ],
    host: Annotated[
        str,
        typer.Option(
            help="The address to listen on. Use 0.0.0.0 to open the app to "
            "other machines. The app has no login, so do this only on a "
            "network you trust."
        ),
    ] = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    max_workers: Annotated[
        int,
        typer.Option(
            help="The most workers agents can create. A person can still "
            "create more in the app."
        ),
    ] = DEFAULT_MAX_WORKERS,
) -> None:
    """Run the Open Crypto Agent app.

    If the web client is built (``pnpm build``), the app serves it too.
    """
    try:
        folder = resolve_workspace(workspace)
    except WorkspaceError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    built = (CLIENT_DIST / "index.html").is_file()
    if not built:
        typer.echo(
            "The web client is not built, so only the API runs. "
            "Run `pnpm build` to build it.",
            err=True,
        )
    config = AppConfig(
        workspace=folder,
        port=port,
        max_workers=max_workers,
        client_dist=CLIENT_DIST if built else None,
    )
    uvicorn.run(create_app(config), host=host, port=port)


if __name__ == "__main__":
    cli(prog_name="python -m open_crypto_agent")
