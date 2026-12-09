"""Run the app: ``python -m open_crypto_agent --workspace <folder>``."""

from typing import Annotated

import typer
import uvicorn

from open_crypto_agent.app import app
from open_crypto_agent.workspace import WorkspaceError, resolve_workspace

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000

cli = typer.Typer(add_completion=False)


@cli.command()
def main(
    workspace: Annotated[
        str,
        typer.Option(help="The folder where all agents work. It must already exist."),
    ],
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
) -> None:
    """Run the Open Crypto Agent app."""
    try:
        folder = resolve_workspace(workspace)
    except WorkspaceError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    app.state.workspace = folder
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    cli(prog_name="python -m open_crypto_agent")
