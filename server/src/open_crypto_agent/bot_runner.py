"""Run one bot and keep its log, with secret values hidden.

The app starts this with pitchfork::

    python -m open_crypto_agent.bot_runner --log <file> --cwd <folder> -- <command>...

It runs ``command`` in ``folder``. Each line the bot prints goes to the
pitchfork log and to ``file``. Any saved secret value in a line is replaced
with ``***`` first, so the log is safe for agents to read.
"""

import subprocess
import sys
from pathlib import Path  # noqa: TC003 - Typer reads the annotations.
from typing import Annotated

import typer

from open_crypto_agent.secrets_store import SecretStore
from open_crypto_agent.settings import config_dir

MASK = "***"

cli = typer.Typer(add_completion=False)


def redact(line: str, values: list[str]) -> str:
    """Replace each secret value in ``line`` with ``***``."""
    for value in values:
        line = line.replace(value, MASK)
    return line


@cli.command()
def main(
    log: Annotated[Path, typer.Option(help="The log file to append to.")],
    cwd: Annotated[Path, typer.Option(help="The folder to run the bot in.")],
    command: Annotated[list[str], typer.Argument(help="The bot command.")],
) -> None:
    """Run a bot command and log its output with secrets hidden."""
    store = SecretStore(config_dir() / "secrets.json")
    # The longest first, so a value that holds another is hidden whole.
    values = sorted(store.hidden_values(), key=len, reverse=True)
    log.parent.mkdir(parents=True, exist_ok=True)
    process = subprocess.Popen(  # noqa: S603 - The command comes from the app.
        command,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    assert process.stdout is not None  # noqa: S101 - stdout is a pipe.
    with log.open("a", encoding="utf-8") as file:
        for line in process.stdout:
            safe = redact(line, values)
            sys.stdout.write(safe)
            sys.stdout.flush()
            file.write(safe)
            file.flush()
    raise typer.Exit(process.wait())


if __name__ == "__main__":
    cli(prog_name="python -m open_crypto_agent.bot_runner")
