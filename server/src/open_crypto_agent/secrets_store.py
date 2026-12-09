"""Secrets, like exchange API keys and wallet keys.

The person saves them in the app. Agents and bots read them from the app's
HTTP API by name. The values live in one JSON file outside the workspace, so
they never go into the workspace files or its Git.

This is not strong security. The file is only readable by its owner (mode
``0600``), and that is all. It fits an app that runs on your own machine or
your own private network.
"""

import json
import os
import re
import time
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
"""Short, lowercase names with dashes, like ``binance-main``."""

FILE_MODE = 0o600


class SecretError(Exception):
    """A secret name or file that is not usable."""


class NoSecretError(SecretError):
    """There is no secret with this name."""

    def __init__(self, name: str) -> None:
        super().__init__(f"no secret named {name!r}")


@dataclass(frozen=True)
class SecretInfo:
    """A secret without its value."""

    name: str
    note: str
    updated_at: int


@dataclass(frozen=True)
class _Secret:
    value: str
    note: str
    updated_at: int


def check_name(name: str) -> None:
    if not NAME_PATTERN.fullmatch(name):
        msg = (
            f"bad secret name {name!r}: use lowercase letters, digits, and "
            "dashes, like binance-main"
        )
        raise SecretError(msg)


class SecretStore:
    """The secrets in one JSON file: ``{name: {value, note, updated_at}}``."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def _load(self) -> dict[str, _Secret]:
        if not self.path.is_file():
            return {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except ValueError as error:
            msg = f"{self.path} is not valid JSON"
            raise SecretError(msg) from error
        if not isinstance(raw, dict):
            msg = f"{self.path} must hold a JSON object"
            raise SecretError(msg)
        return {
            str(name): _Secret(
                value=str(item.get("value", "")),
                note=str(item.get("note", "")),
                updated_at=int(item.get("updated_at", 0)),
            )
            for name, item in raw.items()
            if isinstance(item, dict)
        }

    def _save(self, secrets: dict[str, _Secret]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {name: asdict(s) for name, s in sorted(secrets.items())}
        tmp = self.path.with_name(self.path.name + ".tmp")
        # Create the file with mode 0600 from the start, so the value is
        # never readable by others, not even for a moment.
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, FILE_MODE)
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=2, ensure_ascii=False)
            file.write("\n")
        tmp.chmod(FILE_MODE)
        tmp.replace(self.path)

    def all(self) -> list[SecretInfo]:
        """Return all secrets without values, sorted by name."""
        return [
            SecretInfo(name=name, note=s.note, updated_at=s.updated_at)
            for name, s in sorted(self._load().items())
        ]

    def get(self, name: str) -> str:
        """Return the value of a secret."""
        secret = self._load().get(name)
        if secret is None:
            raise NoSecretError(name)
        return secret.value

    def values(self) -> list[str]:
        """Return all values. Used to check that none leaks into Git."""
        return [s.value for s in self._load().values() if s.value]

    def set(self, name: str, value: str, note: str = "") -> SecretInfo:
        """Add a secret, or change its value and note."""
        check_name(name)
        secrets = self._load()
        secrets[name] = _Secret(value=value, note=note, updated_at=int(time.time()))
        self._save(secrets)
        return SecretInfo(name=name, note=note, updated_at=secrets[name].updated_at)

    def delete(self, name: str) -> None:
        """Delete a secret for good."""
        secrets = self._load()
        if secrets.pop(name, None) is None:
            raise NoSecretError(name)
        self._save(secrets)
