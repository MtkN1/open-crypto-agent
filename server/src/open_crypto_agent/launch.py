"""Start and stop everything with pitchfork.

``mise run up``, ``mise run start``, ``mise run dev``, and ``mise run stop``
call this module. ``up`` updates and starts everything (see ``up.py``).
It works the same on Windows, macOS, and Linux.

``pitchfork.toml`` has the daemons that do not need the workspace: the
Omnigent server, the Omnigent host, and the Vite dev server (``web``, only
for ``dev``). The app needs the workspace, so this module starts it as a
separate pitchfork daemon with the folder on its command line.
"""

import asyncio
import importlib.metadata
import json
import re
import shutil
import subprocess
import sys
import time
from typing import TYPE_CHECKING, Annotated

import typer
from omnigent_client import OmnigentClient

from open_crypto_agent import up as updates
from open_crypto_agent.settings import (
    DEFAULT_HOST,
    DEFAULT_PORT,
    REPO_ROOT,
    config_dir,
)
from open_crypto_agent.workspace import WorkspaceError, resolve_workspace

if TYPE_CHECKING:
    from pathlib import Path

# The order matters: each one needs the one before it.
OMNIGENT_DAEMONS = ["omnigent", "omnigent-host"]
WEB_DAEMON = "web"
APP_DAEMON = "app"
VITE_URL = re.compile(r"Local:\s+(https?://\S+)")
ANSI = re.compile(r"\x1b\[[0-9;]*m")


class LaunchError(Exception):
    """Something we cannot start or stop."""


def pitchfork() -> str:
    path = shutil.which("pitchfork")
    if path is None:
        msg = "pitchfork is not installed. Run `mise install` first"
        raise LaunchError(msg)
    return path


def ready_url(host: str) -> str:
    """Return the URL that answers once the app listens on ``host``."""
    if host in {"0.0.0.0", "::"}:  # noqa: S104
        host = "127.0.0.1"
    if ":" in host:
        host = f"[{host}]"
    return f"http://{host}:{DEFAULT_PORT}/openapi.json"


def app_run_command(pitchfork_bin: str, workspace: Path, *, host: str) -> list[str]:
    """Return the pitchfork command that starts (or restarts) the app."""
    return [
        pitchfork_bin,
        "run",
        APP_DAEMON,
        "--force",
        "--http",
        ready_url(host),
        "--",
        sys.executable,
        "-m",
        "open_crypto_agent",
        "--workspace",
        str(workspace),
        "--host",
        host,
        "--port",
        str(DEFAULT_PORT),
    ]


def start_commands(
    pitchfork_bin: str, workspace: Path, *, host: str, dev: bool
) -> list[list[str]]:
    """Return the pitchfork commands that start everything, in order."""
    daemons = [*OMNIGENT_DAEMONS, WEB_DAEMON] if dev else OMNIGENT_DAEMONS
    return [
        [pitchfork_bin, "start", *daemons],
        app_run_command(pitchfork_bin, workspace, host=host),
    ]


ALL_DAEMONS = [APP_DAEMON, WEB_DAEMON, *reversed(OMNIGENT_DAEMONS)]


def stop_commands(pitchfork_bin: str, running: list[str]) -> list[list[str]]:
    """Return the pitchfork commands that stop the ``running`` daemons."""
    return [
        [pitchfork_bin, "stop", daemon] for daemon in ALL_DAEMONS if daemon in running
    ]


def run(commands: list[list[str]]) -> None:
    for command in commands:
        result = subprocess.run(command, cwd=REPO_ROOT, check=False)  # noqa: S603
        if result.returncode != 0:
            msg = (
                f"command failed: {' '.join(command)}\n"
                "To see why, run `pitchfork list` and "
                "`pitchfork logs <daemon>` (for example `pitchfork logs web`)."
            )
            raise LaunchError(msg)


def started_daemons(*, dev: bool) -> list[str]:
    """Return the daemons that ``start`` (or ``dev``) starts."""
    daemons = [*OMNIGENT_DAEMONS, APP_DAEMON]
    return [*daemons, WEB_DAEMON] if dev else daemons


def daemon_info(pitchfork_bin: str, daemon: str) -> dict[str, object]:
    """Return ``pitchfork status --json`` for ``daemon``, or ``{}``."""
    result = subprocess.run(  # noqa: S603
        [pitchfork_bin, "status", "--json", daemon],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        info = json.loads(result.stdout)
    except ValueError:
        return {}
    return info if isinstance(info, dict) else {}


def daemon_status(pitchfork_bin: str, daemon: str) -> str:
    """Return the pitchfork status of ``daemon``, like ``running``."""
    return str(daemon_info(pitchfork_bin, daemon).get("status", "unknown"))


def has_process(pitchfork_bin: str, daemon: str) -> bool:
    """Return whether ``daemon`` has a process that ``stop`` must end."""
    return daemon_info(pitchfork_bin, daemon).get("pid") is not None


def check_running(pitchfork_bin: str, daemons: list[str]) -> None:
    """Raise ``LaunchError`` with the logs if a daemon is not running.

    ``pitchfork start`` can succeed even when a daemon exits at once (for
    example when Vite finds its port in use), so check each one.
    """
    for daemon in daemons:
        status = daemon_status(pitchfork_bin, daemon)
        if status != "running":
            subprocess.run(  # noqa: S603
                [pitchfork_bin, "logs", "-n", "20", daemon],
                cwd=REPO_ROOT,
                check=False,
            )
            msg = (
                f"daemon {daemon!r} is {status}. See the logs above, or run "
                f"`pitchfork logs {daemon}`."
            )
            raise LaunchError(msg)


def find_vite_url(logs: str) -> str | None:
    """Return the ``Local:`` URL that Vite printed in ``logs``.

    Only look after the last ``ready in`` line, so an old run's URL is never
    used.
    """
    text = ANSI.sub("", logs)
    text = text[text.rfind("ready in") :] if "ready in" in text else text
    urls = VITE_URL.findall(text)
    return urls[-1].rstrip("/") if urls else None


def web_url(pitchfork_bin: str, tries: int = 10) -> str | None:
    """Read the URL of the Vite dev server from its pitchfork logs.

    Vite moves to the next free port (like 5174) when 5173 is in use, so the
    URL is not always the same.
    """
    for _ in range(tries):
        result = subprocess.run(  # noqa: S603
            [pitchfork_bin, "logs", "-n", "20", WEB_DAEMON],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        url = find_vite_url(result.stdout)
        if url:
            return url
        time.sleep(0.5)
    return None


CLIENT_DIST = REPO_ROOT / "client" / "dist"
WAIT_FOR_IDLE = 600
"""Seconds ``up --restart-omnigent`` waits for running agents to finish."""


def state_path() -> Path:
    """Return the file where ``up`` keeps the workspace, host, and commit."""
    return config_dir() / updates.STATE_FILE


def say(text: str) -> None:
    typer.echo(f"up: {text}")


def rerun_after_pull(args: list[str]) -> int:
    """Run ``up`` again in a new process, so it uses the code just pulled.

    The new process reads the new ``mise.toml`` and ``launch.py``, and
    ``uv run`` installs the new Python packages first.
    """
    uv = shutil.which("uv")
    if uv is None:
        msg = "uv is not installed. Run `mise install` first"
        raise LaunchError(msg)
    command = [uv, "run", "python", "-m", "open_crypto_agent.launch", "up", *args]
    mise = shutil.which("mise")
    if mise is not None:
        # New tool versions (Node.js, pnpm, ...) from the new mise.toml.
        subprocess.run([mise, "install"], cwd=REPO_ROOT, check=False)  # noqa: S603
        command = [mise, "exec", "--", *command]
    return subprocess.run(command, cwd=REPO_ROOT, check=False).returncode  # noqa: S603


def build_web() -> None:
    """Install the Node.js packages, and build the web client if it changed."""
    pnpm = shutil.which("pnpm")
    if pnpm is None:
        msg = "pnpm is not installed. Run `mise install` first"
        raise LaunchError(msg)
    run([[pnpm, "install", "--frozen-lockfile"]])
    stamp = updates.build_stamp(REPO_ROOT)
    if updates.build_is_current(CLIENT_DIST, stamp):
        say("web client: no change, not built again")
        return
    run([[pnpm, "build"]])
    updates.write_build_stamp(CLIENT_DIST, stamp)
    say("web client: built")


async def _busy_sessions(url: str) -> int:
    async with OmnigentClient(base_url=url) as client:
        sessions = await client.sessions.list(limit=1000)
    return sum(
        1 for s in sessions if not s.archived and s.status in updates.BUSY_STATUSES
    )


def wait_until_idle(timeout: int, url: str = updates.OMNIGENT_URL) -> None:
    """Wait until no agent is in the middle of a turn, up to ``timeout``.

    Stopping the Omnigent host ends the turns that run, so wait for them.
    """
    deadline = time.monotonic() + timeout
    while True:
        try:
            busy = asyncio.run(_busy_sessions(url))
        except Exception as error:  # noqa: BLE001 - Any error: do not wait.
            say(f"could not read the agents ({error}), so not waiting")
            return
        if busy == 0:
            return
        if time.monotonic() >= deadline:
            msg = (
                f"{busy} agent(s) still run after {timeout} seconds. Try again "
                "later, or add --force to restart Omnigent now"
            )
            raise LaunchError(msg)
        say(f"waiting for {busy} agent(s) to finish their turn...")
        time.sleep(5)


def ensure_omnigent(
    pitchfork_bin: str, *, restart: bool, force: bool
) -> tuple[str, bool]:
    """Start Omnigent if nothing runs. Return who runs it, and if it restarted.

    Who runs it is ``"pitchfork"`` (we started it) or ``"other"`` (it was
    already on port 6767, for example from ``omnigent start``). Omnigent is
    never stopped, unless ``restart`` asks for it.
    """
    ours = daemon_status(pitchfork_bin, OMNIGENT_DAEMONS[0]) == "running"
    if not ours and updates.omnigent_is_up():
        if restart:
            msg = (
                "Omnigent on port 6767 was not started by this app, so it "
                "cannot restart it. Restart it yourself"
            )
            raise LaunchError(msg)
        return "other", False
    restarted = False
    if restart and ours:
        if has_process(pitchfork_bin, APP_DAEMON):
            # No new scheduled runs or MCP calls while we wait.
            run([[pitchfork_bin, "stop", APP_DAEMON]])
        if not force:
            wait_until_idle(WAIT_FOR_IDLE)
        run(stop_commands(pitchfork_bin, list(reversed(OMNIGENT_DAEMONS))))
        restarted = True
    run([[pitchfork_bin, "start", *OMNIGENT_DAEMONS]])
    check_running(pitchfork_bin, OMNIGENT_DAEMONS)
    return "pitchfork", restarted


def check_omnigent_version(owner: str) -> None:
    """Warn when the Omnigent that runs is not the version this app needs."""
    running = updates.omnigent_version()
    wanted = importlib.metadata.version("omnigent")
    if running is None or running == wanted:
        return
    if owner == "pitchfork":
        hint = "Run `mise run up --restart-omnigent` to restart it."
    else:
        hint = "Update the Omnigent you run yourself to this version."
    say(f"warning: Omnigent {running} runs, but this app needs {wanted}. {hint}")


cli = typer.Typer(
    help="Start and stop Open Crypto Agent.",
    add_completion=False,
    no_args_is_help=True,
)

WorkspaceArg = Annotated[str, typer.Argument(help="The folder where all agents work.")]
HostOption = Annotated[
    str,
    typer.Option(
        help="The address the app listens on. Use 0.0.0.0 to open it to other "
        "machines. The app has no login, so do this only on a network you trust."
    ),
]


def _start(workspace: str, *, host: str, dev: bool) -> None:
    try:
        folder = resolve_workspace(workspace)
        pitchfork_bin = pitchfork()
        run(start_commands(pitchfork_bin, folder, host=host, dev=dev))
        check_running(pitchfork_bin, started_daemons(dev=dev))
        # Remember the folder and the host for `mise run up`. No commit, so
        # the next `up` restarts the app once.
        updates.save_state(state_path(), updates.State(str(folder), host))
        url = web_url(pitchfork_bin) if dev else None
    except (WorkspaceError, LaunchError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    typer.echo("")
    typer.echo(f"Workspace:  {folder}")
    if dev:
        shown = url or "unknown, run `pitchfork logs web`"
        typer.echo(f"Web client: {shown} (Vite dev server)")
        typer.echo(f"API:        http://127.0.0.1:{DEFAULT_PORT}")
    else:
        shown = "localhost" if host in {DEFAULT_HOST, "0.0.0.0", "::"} else host  # noqa: S104
        typer.echo(f"Open:       http://{shown}:{DEFAULT_PORT}")
    others = "omnigent, omnigent-host, web" if dev else "omnigent, omnigent-host"
    typer.echo(f"Logs:       pitchfork logs app (or {others})")
    typer.echo("Stop:       mise run stop")


@cli.command()
def start(workspace: WorkspaceArg, host: HostOption = DEFAULT_HOST) -> None:
    """Start everything. The app serves the built web client."""
    _start(workspace, host=host, dev=False)


@cli.command()
def dev(workspace: WorkspaceArg, host: HostOption = DEFAULT_HOST) -> None:
    """Start everything, with the Vite dev server for the web client."""
    _start(workspace, host=host, dev=True)


@cli.command()
def up(
    workspace: Annotated[
        str | None,
        typer.Argument(
            help="The folder where all agents work. Needed only the first "
            "time; after that, up uses the last one."
        ),
    ] = None,
    host: Annotated[
        str | None,
        typer.Option(
            help="The address the app listens on, like 0.0.0.0. Without it, "
            "up uses the last one (127.0.0.1 the first time)."
        ),
    ] = None,
    *,
    pull: Annotated[
        bool, typer.Option(help="Get the new code with `git pull --ff-only`.")
    ] = True,
    restart_omnigent: Annotated[
        bool,
        typer.Option(
            help="Restart Omnigent too. It waits until no agent is in the "
            "middle of a turn."
        ),
    ] = False,
    force: Annotated[
        bool,
        typer.Option(help="With --restart-omnigent: do not wait for agents."),
    ] = False,
) -> None:
    """Update and start everything. Run it again at any time.

    It pulls the new code, installs packages, builds the web client if it
    changed, starts Omnigent if it does not run, and restarts the app only
    if something changed. It never stops Omnigent on its own.
    """
    try:
        if pull:
            reason = updates.pull_skip_reason(REPO_ROOT)
            if reason is not None:
                say(f"not pulling: {reason}")
            else:
                moved, message = updates.pull(REPO_ROOT)
                say(message)
                if moved:
                    args = [*([workspace] if workspace else [])]
                    if host is not None:
                        args += ["--host", host]
                    if restart_omnigent:
                        args.append("--restart-omnigent")
                    if force:
                        args.append("--force")
                    raise typer.Exit(rerun_after_pull([*args, "--no-pull"]))
        _up(workspace, host, restart_omnigent=restart_omnigent, force=force)
    except (WorkspaceError, LaunchError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error


def _up(
    workspace: str | None, host: str | None, *, restart_omnigent: bool, force: bool
) -> None:
    path = state_path()
    state = updates.load_state(path)
    if workspace is None and state is None:
        msg = (
            "give the workspace the first time, like "
            "`mise run up ~/crypto-agent`. After that, up remembers it"
        )
        raise LaunchError(msg)
    folder = resolve_workspace(workspace or (state.workspace if state else ""))
    host = host or (state.host if state else DEFAULT_HOST)
    pitchfork_bin = pitchfork()

    build_web()
    owner, restarted = ensure_omnigent(
        pitchfork_bin, restart=restart_omnigent, force=force
    )
    say(
        "Omnigent: restarted"
        if restarted
        else "Omnigent: running, not restarted"
        if owner == "pitchfork"
        else "Omnigent: using the one already on port 6767, not started by this app"
    )
    check_omnigent_version(owner)

    commit = None if updates.has_changes(REPO_ROOT) else updates.head(REPO_ROOT)
    reason = updates.restart_reason(
        state,
        running=daemon_status(pitchfork_bin, APP_DAEMON) == "running",
        workspace=str(folder),
        host=host,
        commit=commit,
    )
    if reason is None and not restarted:
        say("app: up to date, not restarted")
    else:
        run([app_run_command(pitchfork_bin, folder, host=host)])
        check_running(pitchfork_bin, [APP_DAEMON])
        say(f"app: started ({reason or 'Omnigent restarted'})")
    updates.save_state(path, updates.State(str(folder), host, commit))

    shown = "localhost" if host in {DEFAULT_HOST, "0.0.0.0", "::"} else host  # noqa: S104
    typer.echo("")
    typer.echo(f"Workspace:  {folder}")
    typer.echo(f"Open:       http://{shown}:{DEFAULT_PORT}")
    typer.echo("Logs:       pitchfork logs app (or omnigent, omnigent-host)")
    typer.echo("Update:     mise run up")


@cli.command()
def stop() -> None:
    """Stop everything.

    Only daemons with a process are stopped. ``start`` has no ``web``
    daemon, so this skips it without a warning.
    """
    try:
        bin_path = pitchfork()
    except LaunchError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    running = [d for d in ALL_DAEMONS if has_process(bin_path, d)]
    if not running:
        typer.echo("Nothing is running.")
    for command in stop_commands(bin_path, running):
        subprocess.run(command, cwd=REPO_ROOT, check=False)  # noqa: S603


if __name__ == "__main__":
    cli()
