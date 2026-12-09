"""Where the app keeps its own files, outside the workspace."""

import os
from pathlib import Path

CONFIG_DIR_ENV = "OPEN_CRYPTO_AGENT_CONFIG_DIR"


def config_dir() -> Path:
    """Return the folder for the app's own files, like the secrets.

    It is ``$OPEN_CRYPTO_AGENT_CONFIG_DIR`` if set. Otherwise it is
    ``open-crypto-agent`` in ``$XDG_CONFIG_HOME`` (``~/.config`` by default).
    It is never in the workspace, so it never goes into the workspace Git.
    """
    if custom := os.environ.get(CONFIG_DIR_ENV):
        return Path(custom).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base).expanduser() / "open-crypto-agent"
