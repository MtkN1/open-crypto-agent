import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from open_crypto_agent import bots as bots_module
from open_crypto_agent.bot_runner import redact
from open_crypto_agent.bots import BotError, Bots, NoBotError

if TYPE_CHECKING:
    from pathlib import Path


class FakePitchfork:
    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.status = "running"

    def __call__(self, *args: str) -> subprocess.CompletedProcess[str]:
        self.calls.append(args)
        out = f'{{"status": "{self.status}"}}' if args[0] == "status" else ""
        return subprocess.CompletedProcess(args, 0, out, "")


@pytest.fixture
def pitchfork(monkeypatch: pytest.MonkeyPatch) -> FakePitchfork:
    fake = FakePitchfork()
    monkeypatch.setattr(bots_module.Bots, "_run", fake)
    return fake


def make_bots(tmp_path: Path) -> Bots:
    workspace = tmp_path / "ws"
    (workspace / "strategies" / "carry").mkdir(parents=True)
    return Bots(workspace, tmp_path / "state")


def test_start_list_stop_delete(tmp_path: Path, pitchfork: FakePitchfork) -> None:
    bots = make_bots(tmp_path)
    info = bots.start("carry", "strategies/carry", ["uv", "run", "bot.py"])
    assert info.status == "running"
    run = next(c for c in pitchfork.calls if c[0] == "run")
    assert run[1:3] == ("bot-carry", "--force")
    assert run[-3:] == ("uv", "run", "bot.py")
    assert str((tmp_path / "ws" / "strategies" / "carry").resolve()) in run
    assert [b.name for b in bots.all()] == ["carry"]
    pitchfork.status = "stopped"
    assert bots.stop("carry").status == "stopped"
    bots.delete("carry")
    assert bots.all() == []
    with pytest.raises(NoBotError):
        bots.get("carry")


@pytest.mark.usefixtures("pitchfork")
def test_folder_must_be_in_the_workspace(tmp_path: Path) -> None:
    bots = make_bots(tmp_path)
    with pytest.raises(BotError, match="in the workspace"):
        bots.start("x", "../state", ["true"])
    with pytest.raises(BotError, match="does not exist"):
        bots.start("x", "strategies/none", ["true"])
    with pytest.raises(BotError, match="bad bot name"):
        bots.start("Bad Name", "strategies/carry", ["true"])


def test_restart_uses_the_saved_command(
    tmp_path: Path, pitchfork: FakePitchfork
) -> None:
    bots = make_bots(tmp_path)
    bots.start("carry", "strategies/carry", ["uv", "run", "bot.py"])
    pitchfork.status = "stopped"
    bots.stop("carry")
    pitchfork.calls.clear()
    pitchfork.status = "running"
    assert bots.restart("carry").status == "running"
    run = next(c for c in pitchfork.calls if c[0] == "run")
    assert run[-3:] == ("uv", "run", "bot.py")
    with pytest.raises(NoBotError):
        bots.restart("none")


@pytest.mark.usefixtures("pitchfork")
def test_logs(tmp_path: Path) -> None:
    bots = make_bots(tmp_path)
    bots.start("carry", "strategies/carry", ["true"])
    assert bots.logs("carry") == []
    path = bots.log_path("carry")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"line {i}\n" for i in range(10)))
    assert bots.logs("carry", 3) == ["line 7", "line 8", "line 9"]


def test_redact() -> None:
    values = sorted(["abc", "abcdef"], key=len, reverse=True)
    assert redact("key=abcdef other=abc", values) == "key=*** other=***"


def test_runner_hides_secrets_in_the_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from open_crypto_agent.bot_runner import cli  # noqa: PLC0415
    from open_crypto_agent.secrets_store import SecretStore  # noqa: PLC0415
    from typer.testing import CliRunner  # noqa: PLC0415

    monkeypatch.setenv("OPEN_CRYPTO_AGENT_CONFIG_DIR", str(tmp_path / "config"))
    SecretStore(tmp_path / "config" / "secrets.json").set(
        "key", "exchange", {"api_key": "public-ish", "api_secret": "s3cret"}
    )
    log = tmp_path / "bot.log"
    script = "print('using s3cret now')"
    result = CliRunner().invoke(
        cli,
        ["--log", str(log), "--cwd", str(tmp_path), "--", sys.executable, "-c", script],
    )
    assert result.exit_code == 0, result.output
    assert log.read_text() == "using *** now\n"
    assert "s3cret" not in result.output
